"""Fase 7: grava os resultados (CSV para o financeiro, JSON para integrações) e monta o resumo."""
from __future__ import annotations

import csv
import io
import json
import zipfile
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


def _csv(colunas: list[str], linhas: list[dict[str, str]], saida: FormatoSaida) -> bytes:
    buffer = io.StringIO(newline="")
    escritor = csv.DictWriter(buffer, fieldnames=colunas, delimiter=saida.delimitador, lineterminator="\r\n")
    escritor.writeheader()
    escritor.writerows(linhas)
    return buffer.getvalue().encode(saida.encoding)


def gerar_arquivos(resultado: ResultadoConciliacao, saida: FormatoSaida) -> dict[str, bytes]:
    """Conteúdo de cada arquivo de entrega, sem tocar no disco (usado pela CLI e pela API)."""
    fmt = Formatador(saida)
    return {
        ARQUIVO_CONCILIACAO: _csv(COLUNAS_CONCILIACAO, linhas_conciliacao(resultado, fmt), saida),
        ARQUIVO_CRM_PENDENTES: _csv(COLUNAS_CRM, linhas_crm(resultado, fmt), saida),
        ARQUIVO_ALERTAS: _csv(COLUNAS_ALERTAS, linhas_alertas(resultado), saida),
        ARQUIVO_JSON: json.dumps(para_json(resultado), ensure_ascii=False, indent=2).encode("utf-8"),
    }


def gerar_zip(resultado: ResultadoConciliacao, saida: FormatoSaida) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, conteudo in gerar_arquivos(resultado, saida).items():
            # Data fixa: o mesmo resultado gera exatamente o mesmo zip.
            info = zipfile.ZipInfo(nome, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            pacote.writestr(info, conteudo)
    return buffer.getvalue()


def gravar(resultado: ResultadoConciliacao, pasta: Path | str, saida: FormatoSaida) -> list[Path]:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    gerados = []
    for nome, conteudo in gerar_arquivos(resultado, saida).items():
        (pasta / nome).write_bytes(conteudo)
        gerados.append(pasta / nome)
    return gerados
