# Pré-conciliação de recebimentos

Ferramenta que lê os extratos do Itaú e do Chase e o relatório de recebimentos do CRM, e diz para cada crédito se encontrou o registro correspondente, com que segurança e por quê.

## Vídeo da solução

[![Vídeo de 87 segundos explicando a solução (clique para assistir)](docs/video-capa.jpg)](docs/ttw-pre-conciliacao.mp4)

Em 87 segundos e sem áudio: os três formatos de arquivo, as regras de compatibilidade, como a solução decide, o tratamento de estornos, split e parcelamento, os motivos dos "Não" e o resultado de outubro.

## Em produção

| | Link |
|---|---|
| Tela (front) | https://ttw-frontend-eight.vercel.app |
| API | https://ttw-backend-sigma.vercel.app |
| Documentação interativa da API | https://ttw-backend-sigma.vercel.app/docs |
| Resultado sobre os arquivos do desafio | https://ttw-backend-sigma.vercel.app/api/exemplo |
| Planilhas de entrega (.zip) | https://ttw-backend-sigma.vercel.app/api/exemplo/zip |

Código da tela: [ttw-frontend](https://github.com/FATEC-BOYS/ttw-frontend). Os dados do desafio são fictícios.

A entrega oficial continua sendo a execução local abaixo; os links são uma forma rápida de ver o resultado.

## Como rodar

Requer Python 3.12+. O motor e a CLI não têm dependências externas.

```bash
make conciliar
```

Sem `make`, o comando equivalente é:

```bash
python3 -m conciliacao --config config/padrao.toml --crm dados/crm_financeiros_zoho.csv \
  --extrato itau=dados/extrato_itau_out2026.csv --extrato chase=dados/extrato_chase_oct2026.csv \
  --saida saida
```

Testes (incluem a API):

```bash
pip install -e ".[dev]" && make testes
```

## API

Uma camada HTTP fina (FastAPI, pacote `servidor/`) expõe o mesmo motor para o front. Ela não guarda estado: recebe os arquivos, concilia e devolve o resultado.

```bash
pip install -e ".[dev]" && make api   # documentação interativa em http://localhost:8000/docs
```

| Método | Rota | O que faz |
|---|---|---|
| GET | `/api/saude` | Verificação de disponibilidade |
| GET | `/api/contas` | Campos de upload aceitos (CRM e uma chave por conta configurada) |
| POST | `/api/conciliar` | `multipart/form-data` com `crm`, `itau` e/ou `chase`; devolve o JSON do resultado |
| POST | `/api/conciliar/zip` | Mesmo envio; devolve um `.zip` com os CSVs de entrega e o JSON |
| GET | `/api/exemplo` | Resultado sobre os três arquivos do desafio |
| GET | `/api/exemplo/zip` | Mesmo resultado, em `.zip` |

Erros de arquivo (coluna ausente, data ou valor inválido, encoding) voltam como `422`, com o nome do arquivo e a linha.

Exemplo:

```bash
curl -F crm=@dados/crm_financeiros_zoho.csv -F itau=@dados/extrato_itau_out2026.csv \
     -F chase=@dados/extrato_chase_oct2026.csv http://localhost:8000/api/conciliar
```

### Deploy na Vercel

O `pyproject.toml` já aponta a aplicação (`[tool.vercel] entrypoint = "servidor.app:app"`) e a versão do Python fica em `.python-version`. Para publicar, basta importar o repositório na Vercel, sem nenhuma configuração extra. Variáveis de ambiente opcionais:

| Variável | Uso |
|---|---|
| `CORS_ORIGENS` | Domínio(s) do front, separados por vírgula (ex.: `https://ttw-frontend.vercel.app`) |
| `CONCILIACAO_CONFIG` | Outro arquivo de configuração, se necessário |

## Saídas (pasta `saida/`)

| Arquivo | Conteúdo |
|---|---|
| `conciliacao.csv` | Uma linha por crédito: origem, data, descrição, valor, moeda, classificação, ID do CRM, motivo (+ tipo de associação e linha no arquivo de origem) |
| `crm_sem_recebimento.csv` | Registros do CRM não usados, com observação do que chegou perto; inclui os REPASSE descartados |
| `alertas.csv` | Duplicidades, empates, estornos, divergências de moeda/valor/mês, créditos não identificados |
| `resultado.json` | Mesmo conteúdo em formato neutro, para integração |

Os CSV saem com `;` e BOM UTF-8 para abrir direto no Excel em português.

**Resultado de outubro/2026:** 18 créditos, sendo 7 Sim, 5 Parcial e 6 Não. Há 6 registros do CRM sem recebimento e 1 REPASSE descartado.

## Como funciona

```
leitura + conferência de saldo
  → pré-processamento (só créditos, REPASSE fora, estornos pareados com o crédito original)
  → candidatos compatíveis (moeda, mês, tolerância) com nível de evidência
  → associação um-para-um global
  → somas (split e parcelamento) só sobre o que sobrou
  → classificação + motivo
  → diagnóstico dos "Não" e alertas
```

- **Associação global, não sequencial.** Todas as combinações crédito × registro possíveis são ordenadas pelo critério de desempate e atribuídas da mais forte para a mais fraca. A ordem das linhas nos arquivos não muda o resultado (há teste que embaralha a entrada).
- **Motivo dos "Não" por quase-acerto.** Quando não há registro compatível, a ferramenta procura um que seria compatível se uma única regra fosse relaxada: outro mês, outra moeda, valor fora da tolerância ou registro de REPASSE. É isso que gera motivos como "mesmo valor no CRM, mas em outro mês".
- **Conferência de saldo.** Saldo anterior + lançamento precisa bater com o saldo de cada linha. Se um valor for lido com o separador errado, aparece como alerta.
- **Configuração em vez de valores no código.** Tolerância, palavras de descarte, prefixos de oportunidade, moeda e layout de cada banco ficam em `config/padrao.toml`. Uma conta nova é só um bloco novo de configuração.
- **Dinheiro em `Decimal`**, nunca `float`.

## Decisões tomadas

| Tema | Decisão | Por quê |
|---|---|---|
| Base da tolerância de 1% | Calculada sobre o valor do CRM, com limite inclusivo | O CRM é a fonte da verdade |
| Moeda dos extratos | Vem da configuração da conta (Itaú = BRL, Chase = USD) | Não está nas linhas do extrato |
| Evidência forte | Oportunidade citada **ou** nome do pagador, inclusive abreviado (`MARIANA C FERREIRA`, `SILVA J P`) desde que o sobrenome esteja completo e as iniciais batam | Abreviação é o padrão dos bancos; exigir o sobrenome evita falso positivo |
| Oportunidade divergente | Se o extrato cita uma oportunidade diferente da do registro, o nome não conta como evidência | O extrato está apontando para outro negócio |
| Desempate (regra 3) | Evidência > menor diferença de valor > menor distância de data > menor ID | Critério explícito e determinístico; o último nível só garante reprodutibilidade |
| Empate real | Fica com o registro de menor ID, classificado como **Parcial**, com o concorrente citado no motivo e um alerta. O concorrente vai para "sem recebimento" com essa observação | O financeiro precisa ver o candidato escolhido e o alternativo |
| "Nenhum outro registro concorre" | Concorrente é um registro compatível que não foi usado por nenhum outro crédito | Um registro já conciliado com outro crédito não está mais disponível |
| Estorno | O estorno é pareado, **antes** da associação, com o crédito mais recente anterior a ele, da mesma conta e valor, cuja descrição contenha a do estorno. Esse crédito vira **Não (estornado)**, e o reenvio é o que concilia | O dinheiro que ficou na conta é o do reenvio. Tratar depois deixaria o crédito estornado com o registro |
| Split | 2 registros do mesmo pagador, mesmo mês e moeda, soma dentro da tolerância | Limitado a pares: com 3 ou mais, coincidências de soma viram falsos positivos |
| Parcelamento | 2 créditos do mesmo mês e moeda, ambos com evidência forte para o registro. O registro é usado pelos dois créditos (única exceção ao um-para-um) | Sem exigir evidência, dois depósitos quaisquer poderiam somar o valor de um registro |
| Prioridade | Associação direta antes de soma | Uma soma coincidente não deve tirar um registro que bate sozinho |
| REPASSE | Descartado antes de conciliar, mas se um crédito corresponder a ele, gera alerta | O caso de Beatriz Rocha sugere recebimento lançado com o nome errado |
| Campo "Banco" do CRM | Usado só para alertar inconsistência (F014: Itaú em EUR), não como filtro | Não faz parte da regra de compatibilidade |
| Duplicidade no CRM | Mesmo nome do financeiro, pagador, oportunidade, data, valor e moeda | F005/F006 (Hotel e Aéreo) não são duplicata; F017/F018 são |

## Com mais tempo / em produção

- **Ingestão por integração**: API do Zoho e do banco (OFX/CNAB) em vez de CSV exportado à mão.
- **Memória de decisões**: gravar as confirmações do financeiro para não reapresentar casos já resolvidos no mês seguinte.
- **Pendências entre meses**: carregar registros e créditos não conciliados para o mês seguinte (o caso F004, registrado em setembro e pago em outubro).
- **Rastreabilidade**: gravar hash dos arquivos de entrada e versão da configuração junto com o resultado.
- **Interface de revisão**: o `resultado.json` já está pronto para alimentar uma tela de conferência.
- **Segurança e LGPD**: os arquivos têm nomes de pessoas; controle de acesso e retenção.
- Planilha `.xlsx` com cores por classificação e filtros.
