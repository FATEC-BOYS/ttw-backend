"""API HTTP fina sobre o motor de conciliação.

Não guarda estado: recebe os arquivos, concilia e devolve o resultado. Toda a regra de
negócio continua no pacote `conciliacao`, testado de forma independente da API.

Variáveis de ambiente:
  CONCILIACAO_CONFIG  caminho do TOML de configuração (padrão: config/padrao.toml)
  CORS_ORIGENS        origens liberadas para o front, separadas por vírgula
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from starlette.datastructures import UploadFile

from conciliacao import config as configuracao
from conciliacao import relatorios
from conciliacao.modelo import ResultadoConciliacao
from conciliacao.motor import conciliar
from conciliacao.parsers import ErroLeitura, ler_crm, ler_extrato
from conciliacao.parsers.comum import Fonte

RAIZ = Path(__file__).resolve().parent.parent
CAMPO_CRM = "crm"
NOME_ZIP = "conciliacao.zip"

cfg = configuracao.carregar(os.environ.get("CONCILIACAO_CONFIG", RAIZ / "config" / "padrao.toml"))

app = FastAPI(
    title="Pré-conciliação de recebimentos",
    description=(
        "Concilia extratos bancários com o relatório de recebimentos do CRM. "
        f"Envie o CRM no campo '{CAMPO_CRM}' e cada extrato num campo com a chave da conta."
    ),
    version="0.1.0",
)

_origens = [o.strip() for o in os.environ.get("CORS_ORIGENS", "").split(",") if o.strip()]
if _origens:
    app.add_middleware(
        CORSMiddleware, allow_origins=_origens, allow_methods=["GET", "POST"], allow_headers=["*"]
    )


def _conciliar(crm: Fonte, extratos: dict[str, Fonte], nomes: dict[str, str]) -> ResultadoConciliacao:
    try:
        lancamentos = []
        for chave, fonte in extratos.items():
            lancamentos += ler_extrato(fonte, cfg.conta(chave), nomes.get(chave))
        registros = ler_crm(crm, cfg.crm, nomes.get(CAMPO_CRM))
    except ErroLeitura as erro:
        raise HTTPException(status_code=422, detail=str(erro)) from None
    return conciliar(lancamentos, registros, cfg)


async def _conteudo(campo: str, arquivo: UploadFile) -> bytes:
    limite = cfg.api.tamanho_maximo_bytes if cfg.api else None
    conteudo = await arquivo.read(limite + 1 if limite else -1)
    if limite and len(conteudo) > limite:
        raise HTTPException(status_code=413, detail=f"'{campo}' excede {limite // 1024} KB.")
    if not conteudo:
        raise HTTPException(status_code=422, detail=f"'{campo}' está vazio.")
    return conteudo


async def _ler_formulario(request: Request) -> tuple[bytes, dict[str, bytes], dict[str, str]]:
    formulario = await request.form()
    crm: bytes | None = None
    extratos: dict[str, bytes] = {}
    nomes: dict[str, str] = {}
    for campo, valor in formulario.multi_items():
        if not isinstance(valor, UploadFile):
            raise HTTPException(status_code=422, detail=f"O campo '{campo}' deve ser um arquivo.")
        if campo != CAMPO_CRM and campo not in cfg.contas:
            disponiveis = ", ".join([CAMPO_CRM, *cfg.contas])
            raise HTTPException(
                status_code=422, detail=f"Campo '{campo}' desconhecido. Campos aceitos: {disponiveis}."
            )
        if (campo == CAMPO_CRM and crm is not None) or campo in extratos:
            raise HTTPException(status_code=422, detail=f"O campo '{campo}' foi enviado mais de uma vez.")
        conteudo = await _conteudo(campo, valor)
        nomes[campo] = valor.filename or campo
        if campo == CAMPO_CRM:
            crm = conteudo
        else:
            extratos[campo] = conteudo
    if crm is None:
        raise HTTPException(status_code=422, detail=f"Envie o relatório do CRM no campo '{CAMPO_CRM}'.")
    if not extratos:
        raise HTTPException(
            status_code=422, detail=f"Envie ao menos um extrato ({', '.join(cfg.contas)})."
        )
    return crm, extratos, nomes


def _resultado_exemplo() -> ResultadoConciliacao:
    if cfg.exemplo is None:
        raise HTTPException(status_code=404, detail="Nenhum exemplo configurado.")
    return _conciliar(cfg.exemplo.crm, dict(cfg.exemplo.extratos), {})


def _zip(resultado: ResultadoConciliacao) -> Response:
    return Response(
        content=relatorios.gerar_zip(resultado, cfg.saida),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{NOME_ZIP}"'},
    )


@app.get("/api/saude", tags=["infra"])
def saude() -> dict:
    return {"status": "ok"}


@app.get("/api/contas", tags=["conciliação"])
def contas() -> dict:
    """Campos de upload aceitos: o CRM e um extrato por conta configurada."""
    return {
        "campo_crm": CAMPO_CRM,
        "contas": [
            {"chave": c.chave, "origem": c.origem, "moeda": c.moeda} for c in cfg.contas.values()
        ],
        "tolerancia_percentual": str(cfg.regras.tolerancia_percentual),
        "exemplo_disponivel": cfg.exemplo is not None,
    }


@app.post("/api/conciliar", tags=["conciliação"])
async def conciliar_arquivos(request: Request) -> dict:
    crm, extratos, nomes = await _ler_formulario(request)
    return relatorios.para_json(_conciliar(crm, extratos, nomes))


@app.post("/api/conciliar/zip", tags=["conciliação"])
async def conciliar_arquivos_zip(request: Request) -> Response:
    crm, extratos, nomes = await _ler_formulario(request)
    return _zip(_conciliar(crm, extratos, nomes))


@app.get("/api/exemplo", tags=["exemplo"])
def exemplo() -> dict:
    """Resultado sobre os três arquivos do desafio (outubro/2026)."""
    return relatorios.para_json(_resultado_exemplo())


@app.get("/api/exemplo/zip", tags=["exemplo"])
def exemplo_zip() -> Response:
    return _zip(_resultado_exemplo())
