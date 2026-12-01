"""Fase 7: grava os resultados (CSV para o financeiro, JSON para integrações) e monta o resumo."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from conciliacao.config import FormatoSaida
from conciliacao.formatacao import Formatador
from conciliacao.modelo import Classificacao, ResultadoConciliacao

ARQUIVO_CONCILIACAO = "conciliacao.csv"
ARQUIVO_CRM_PENDENTES = "crm_sem_recebimento.csv"
ARQUIVO_ALERTAS = "alertas.csv"
ARQUIVO_JSON = "resultado.json"

COLUNAS_CONCILIACAO = [
    "origem", "data", "descricao", "valor", "moeda", "classificacao", "id_crm", "motivo",
    "tipo_associacao", "linha_origem",
]
COLUNAS_CRM = [
    "id_crm", "nome_financeiro", "oportunidade", "pagador", "data", "valor", "moeda", "banco",
    "situacao", "observacao",
]
COLUNAS_ALERTAS = ["severidade", "tipo", "referencias", "mensagem"]


def linhas_conciliacao(resultado: ResultadoConciliacao, fmt: Formatador) -> list[dict[str, str]]:
    return [
        {
            "origem": r.credito.origem,
            "data": fmt.data(r.credito.data),
            "descricao": r.credito.descricao,
            "valor": fmt.valor(r.credito.valor),
            "moeda": r.credito.moeda,
            "classificacao": r.classificacao.value,
            "id_crm": "+".join(r.ids_crm),
            "motivo": r.motivo,
            "tipo_associacao": r.tipo.value,
            "linha_origem": str(r.credito.linha),
        }
        for r in resultado.creditos
    ]


def linhas_crm(resultado: ResultadoConciliacao, fmt: Formatador) -> list[dict[str, str]]:
    return [
        {
            "id_crm": p.registro.id,
            "nome_financeiro": p.registro.nome,
            "oportunidade": p.registro.oportunidade,
            "pagador": p.registro.pagador,
            "data": fmt.data(p.registro.data),
            "valor": fmt.valor(p.registro.valor),
            "moeda": p.registro.moeda,
            "banco": p.registro.banco,
            "situacao": p.situacao,
            "observacao": p.observacao,
        }
        for p in resultado.crm_pendentes
    ]


def linhas_alertas(resultado: ResultadoConciliacao) -> list[dict[str, str]]:
    return [
        {
            "severidade": a.severidade.value,
            "tipo": a.tipo,
            "referencias": ", ".join(a.referencias),
            "mensagem": a.mensagem,
        }
        for a in resultado.alertas
    ]


def resumo(resultado: ResultadoConciliacao) -> dict:
    """Quantidade e valor por classificação, separados por moeda (nunca somar moedas diferentes)."""
    quantidade: dict[str, int] = {c.value: 0 for c in Classificacao}
    valores: dict[str, dict[str, Decimal]] = defaultdict(lambda: {c.value: Decimal(0) for c in Classificacao})
    for r in resultado.creditos:
        quantidade[r.classificacao.value] += 1
        valores[r.credito.moeda][r.classificacao.value] += r.credito.valor
    return {
        "creditos": len(resultado.creditos),
        "por_classificacao": quantidade,
        "valores_por_moeda": {m: {k: str(v) for k, v in d.items()} for m, d in sorted(valores.items())},
        "crm_sem_recebimento": sum(1 for p in resultado.crm_pendentes if p.situacao == "sem recebimento"),
        "alertas": len(resultado.alertas),
    }


def para_json(resultado: ResultadoConciliacao) -> dict:
    """Formato neutro (valores como texto decimal, datas ISO) para a API e o front."""
    return {
        "resumo": resumo(resultado),
        "creditos": [
            {
                "origem": r.credito.origem,
                "conta": r.credito.conta,
                "linha_origem": r.credito.linha,
                "data": r.credito.data.isoformat(),
                "descricao": r.credito.descricao,
                "valor": str(r.credito.valor),
                "moeda": r.credito.moeda,
                "classificacao": r.classificacao.value,
                "tipo_associacao": r.tipo.value,
                "ids_crm": list(r.ids_crm),
                "motivo": r.motivo,
            }
            for r in resultado.creditos
        ],
        "crm_sem_recebimento": [
            {
                "id_crm": p.registro.id,
                "nome_financeiro": p.registro.nome,
                "oportunidade": p.registro.oportunidade,
                "pagador": p.registro.pagador,
                "data": p.registro.data.isoformat(),
                "valor": str(p.registro.valor),
                "moeda": p.registro.moeda,
                "banco": p.registro.banco,
                "situacao": p.situacao,
                "observacao": p.observacao,
            }
            for p in resultado.crm_pendentes
        ],
        "alertas": [
            {
                "severidade": a.severidade.value,
                "tipo": a.tipo,
                "referencias": list(a.referencias),
                "mensagem": a.mensagem,
            }
            for a in resultado.alertas
        ],
    }


def _gravar_csv(caminho: Path, colunas: list[str], linhas: list[dict[str, str]], saida: FormatoSaida) -> None:
    with caminho.open("w", encoding=saida.encoding, newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas, delimiter=saida.delimitador)
        escritor.writeheader()
        escritor.writerows(linhas)


def gravar(resultado: ResultadoConciliacao, pasta: Path | str, saida: FormatoSaida) -> list[Path]:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    fmt = Formatador(saida)
    arquivos = [
        (ARQUIVO_CONCILIACAO, COLUNAS_CONCILIACAO, linhas_conciliacao(resultado, fmt)),
        (ARQUIVO_CRM_PENDENTES, COLUNAS_CRM, linhas_crm(resultado, fmt)),
        (ARQUIVO_ALERTAS, COLUNAS_ALERTAS, linhas_alertas(resultado)),
    ]
    gerados = []
    for nome, colunas, linhas in arquivos:
        _gravar_csv(pasta / nome, colunas, linhas, saida)
        gerados.append(pasta / nome)
    caminho_json = pasta / ARQUIVO_JSON
    caminho_json.write_text(json.dumps(para_json(resultado), ensure_ascii=False, indent=2), encoding="utf-8")
    gerados.append(caminho_json)
    return gerados
