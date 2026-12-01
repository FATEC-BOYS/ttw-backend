"""Leitura de CSV e conversão de datas e valores, guiadas pelo layout configurado."""
from __future__ import annotations

import csv
import re
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from conciliacao.config import FormatoNumero


class ErroLeitura(ValueError):
    """Arquivo de entrada malformado. Sempre informa arquivo e linha."""

    def __init__(self, arquivo: Path | str, linha: int | None, mensagem: str) -> None:
        local = f"{arquivo}" + (f", linha {linha}" if linha is not None else "")
        super().__init__(f"{local}: {mensagem}")
        self.arquivo = str(arquivo)
        self.linha = linha


def _padrao_numero(formato: FormatoNumero) -> re.Pattern[str]:
    decimal = re.escape(formato.separador_decimal)
    if formato.separador_milhar:
        milhar = re.escape(formato.separador_milhar)
        inteiro = rf"(?:\d{{1,3}}(?:{milhar}\d{{3}})+|\d+)"
    else:
        inteiro = r"\d+"
    return re.compile(rf"^-?{inteiro}(?:{decimal}\d+)?$")


def converter_valor(texto: str, formato: FormatoNumero) -> Decimal | None:
    """Converte '12.500,00' / '25,000.00' / '-89,90' em Decimal. Vazio vira None.

    Valida a posição dos separadores antes de removê-los: '12,5,0' é rejeitado em vez de
    virar 1250 silenciosamente.
    """
    bruto = (texto or "").strip()
    if not bruto:
        return None
    if not _padrao_numero(formato).match(bruto):
        raise ValueError(f"valor numérico inválido: '{texto}'")
    if formato.separador_milhar:
        bruto = bruto.replace(formato.separador_milhar, "")
    if formato.separador_decimal != ".":
        bruto = bruto.replace(formato.separador_decimal, ".")
    try:
        return Decimal(bruto)
    except InvalidOperation:
        raise ValueError(f"valor numérico inválido: '{texto}'") from None


def converter_data(texto: str, formato: str) -> date:
    try:
        return datetime.strptime((texto or "").strip(), formato).date()
    except ValueError:
        raise ValueError(f"data inválida '{texto}' para o formato '{formato}'") from None


def ler_linhas(
    caminho: Path | str, delimitador: str, encoding: str, colunas_obrigatorias: list[str]
) -> Iterator[tuple[int, dict[str, str]]]:
    """Devolve (número da linha no arquivo, dicionário da linha), ignorando linhas vazias."""
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ErroLeitura(caminho, None, "arquivo não encontrado")
    try:
        with caminho.open(encoding=encoding, newline="") as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=delimitador)
            cabecalho = [c.strip() for c in (leitor.fieldnames or [])]
            ausentes = [c for c in colunas_obrigatorias if c not in cabecalho]
            if ausentes:
                raise ErroLeitura(
                    caminho, 1,
                    f"colunas ausentes: {', '.join(ausentes)} (encontradas: {', '.join(cabecalho)})",
                )
            leitor.fieldnames = cabecalho
            for linha in leitor:
                if not any((v or "").strip() for v in linha.values() if isinstance(v, str)):
                    continue
                yield leitor.line_num, {k: (v or "").strip() for k, v in linha.items() if k}
    except UnicodeDecodeError as erro:
        raise ErroLeitura(caminho, None, f"encoding diferente de {encoding}: {erro}") from None
