"""Carrega e valida a configuração (arquivo TOML).

Nenhuma regra de negócio ou layout de arquivo fica fixo no código: tudo vem daqui.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


class ErroConfiguracao(ValueError):
    """Configuração ausente ou inválida."""


@dataclass(frozen=True)
class FormatoNumero:
    separador_decimal: str
    separador_milhar: str


@dataclass(frozen=True)
class LayoutConta:
    chave: str
    origem: str
    banco_no_crm: str
    moeda: str
    delimitador: str
    encoding: str
    formato_data: str
    numero: FormatoNumero
    coluna_data: str
    coluna_descricao: str
    coluna_valor: str
    coluna_saldo: str | None
    coluna_tipo: str | None
    tipo_credito: str | None
    tipo_debito: str | None


@dataclass(frozen=True)
class LayoutCRM:
    delimitador: str
    encoding: str
    formato_data: str
    numero: FormatoNumero
    coluna_id: str
    coluna_nome: str
    coluna_oportunidade: str
    coluna_pagador: str
    coluna_data: str
    coluna_valor: str
    coluna_moeda: str
    coluna_tipo_pagamento: str
    coluna_banco: str


@dataclass(frozen=True)
class Regras:
    tolerancia_percentual: Decimal
    palavras_descarte_crm: tuple[str, ...]
    prefixos_estorno: tuple[str, ...]
    prefixos_oportunidade: tuple[str, ...]
    palavras_ignoradas_nome: tuple[str, ...]

    @property
    def tolerancia(self) -> Decimal:
        """Tolerância como fração (ex.: 1% -> 0.01)."""
        return self.tolerancia_percentual / Decimal(100)


@dataclass(frozen=True)
class FormatoSaida:
    delimitador: str
    encoding: str
    formato_data: str
    numero: FormatoNumero


@dataclass(frozen=True)
class ConfiguracaoApi:
    tamanho_maximo_bytes: int


@dataclass(frozen=True)
class Exemplo:
    """Arquivos de demonstração, já resolvidos em caminhos absolutos."""

    crm: Path
    extratos: dict[str, Path]


@dataclass(frozen=True)
class Configuracao:
    regras: Regras
    saida: FormatoSaida
    crm: LayoutCRM
    contas: dict[str, LayoutConta]
    api: ConfiguracaoApi | None = None
    exemplo: Exemplo | None = None

    def conta(self, chave: str) -> LayoutConta:
        try:
            return self.contas[chave]
        except KeyError:
            disponiveis = ", ".join(sorted(self.contas)) or "nenhuma"
            raise ErroConfiguracao(
                f"Conta '{chave}' não configurada. Contas disponíveis: {disponiveis}."
            ) from None


def _exigir(secao: dict[str, Any], campo: str, contexto: str) -> Any:
    if campo not in secao or secao[campo] in (None, ""):
        raise ErroConfiguracao(f"Campo obrigatório '{campo}' ausente em [{contexto}].")
    return secao[campo]


def _numero(secao: dict[str, Any], contexto: str) -> FormatoNumero:
    return FormatoNumero(
        separador_decimal=_exigir(secao, "separador_decimal", contexto),
        separador_milhar=secao.get("separador_milhar", ""),
    )


def _lista(secao: dict[str, Any], campo: str, contexto: str) -> tuple[str, ...]:
    valor = _exigir(secao, campo, contexto)
    if not isinstance(valor, list) or not all(isinstance(v, str) and v for v in valor):
        raise ErroConfiguracao(f"'{campo}' em [{contexto}] deve ser uma lista de textos.")
    return tuple(valor)


def _regras(secao: dict[str, Any]) -> Regras:
    bruto = str(_exigir(secao, "tolerancia_percentual", "regras"))
    try:
        tolerancia = Decimal(bruto)
    except InvalidOperation:
        raise ErroConfiguracao(f"tolerancia_percentual inválida: '{bruto}'.") from None
    if tolerancia < 0:
        raise ErroConfiguracao("tolerancia_percentual não pode ser negativa.")
    return Regras(
        tolerancia_percentual=tolerancia,
        palavras_descarte_crm=_lista(secao, "palavras_descarte_crm", "regras"),
        prefixos_estorno=_lista(secao, "prefixos_estorno", "regras"),
        prefixos_oportunidade=_lista(secao, "prefixos_oportunidade", "regras"),
        palavras_ignoradas_nome=tuple(secao.get("palavras_ignoradas_nome", [])),
    )


def _conta(chave: str, secao: dict[str, Any]) -> LayoutConta:
    ctx = f"contas.{chave}"
    coluna_tipo = secao.get("coluna_tipo")
    if coluna_tipo and not (secao.get("tipo_credito") and secao.get("tipo_debito")):
        raise ErroConfiguracao(f"[{ctx}] com coluna_tipo exige tipo_credito e tipo_debito.")
    return LayoutConta(
        chave=chave,
        origem=_exigir(secao, "origem", ctx),
        banco_no_crm=_exigir(secao, "banco_no_crm", ctx),
        moeda=_exigir(secao, "moeda", ctx),
        delimitador=_exigir(secao, "delimitador", ctx),
        encoding=secao.get("encoding", "utf-8-sig"),
        formato_data=_exigir(secao, "formato_data", ctx),
        numero=_numero(secao, ctx),
        coluna_data=_exigir(secao, "coluna_data", ctx),
        coluna_descricao=_exigir(secao, "coluna_descricao", ctx),
        coluna_valor=_exigir(secao, "coluna_valor", ctx),
        coluna_saldo=secao.get("coluna_saldo"),
        coluna_tipo=coluna_tipo,
        tipo_credito=secao.get("tipo_credito"),
        tipo_debito=secao.get("tipo_debito"),
    )


def _crm(secao: dict[str, Any]) -> LayoutCRM:
    ctx = "crm"
    campos = (
        "coluna_id", "coluna_nome", "coluna_oportunidade", "coluna_pagador", "coluna_data",
        "coluna_valor", "coluna_moeda", "coluna_tipo_pagamento", "coluna_banco",
    )
    return LayoutCRM(
        delimitador=_exigir(secao, "delimitador", ctx),
        encoding=secao.get("encoding", "utf-8-sig"),
        formato_data=_exigir(secao, "formato_data", ctx),
        numero=_numero(secao, ctx),
        **{c: _exigir(secao, c, ctx) for c in campos},
    )


def _saida(secao: dict[str, Any]) -> FormatoSaida:
    return FormatoSaida(
        delimitador=_exigir(secao, "delimitador", "saida"),
        encoding=secao.get("encoding", "utf-8-sig"),
        formato_data=_exigir(secao, "formato_data", "saida"),
        numero=_numero(secao, "saida"),
    )


def _api(secao: dict[str, Any] | None) -> ConfiguracaoApi | None:
    if secao is None:
        return None
    tamanho = _exigir(secao, "tamanho_maximo_kb", "api")
    if not isinstance(tamanho, int) or tamanho <= 0:
        raise ErroConfiguracao("tamanho_maximo_kb em [api] deve ser um inteiro positivo.")
    return ConfiguracaoApi(tamanho_maximo_bytes=tamanho * 1024)


def _exemplo(secao: dict[str, Any] | None, base: Path, contas: dict[str, Any]) -> Exemplo | None:
    if secao is None:
        return None
    extratos = _exigir(secao, "extratos", "exemplo")
    desconhecidas = sorted(set(extratos) - set(contas))
    if desconhecidas:
        raise ErroConfiguracao(f"[exemplo.extratos] cita contas não configuradas: {', '.join(desconhecidas)}.")
    return Exemplo(
        crm=(base / _exigir(secao, "crm", "exemplo")).resolve(),
        extratos={chave: (base / caminho).resolve() for chave, caminho in extratos.items()},
    )


def de_dicionario(dados: dict[str, Any], base: Path | None = None) -> Configuracao:
    """`base` é a pasta do arquivo de configuração, usada para resolver caminhos relativos."""
    contas = dados.get("contas") or {}
    if not contas:
        raise ErroConfiguracao("Nenhuma conta bancária configurada em [contas].")
    return Configuracao(
        regras=_regras(_exigir(dados, "regras", "raiz")),
        saida=_saida(_exigir(dados, "saida", "raiz")),
        crm=_crm(_exigir(dados, "crm", "raiz")),
        contas={chave: _conta(chave, secao) for chave, secao in contas.items()},
        api=_api(dados.get("api")),
        exemplo=_exemplo(dados.get("exemplo"), base or Path.cwd(), contas),
    )


def carregar(caminho: str | Path) -> Configuracao:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ErroConfiguracao(f"Arquivo de configuração não encontrado: {caminho}")
    with caminho.open("rb") as arquivo:
        return de_dicionario(tomllib.load(arquivo), caminho.resolve().parent)
