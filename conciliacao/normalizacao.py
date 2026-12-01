"""Normalização de texto, extração de oportunidade e comparação de nomes.

As regras de nome são deliberadamente legíveis (sem score difuso), para que o motivo
de cada decisão possa ser explicado ao financeiro em uma frase.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from conciliacao.modelo import ForcaEvidencia


def normalizar(texto: str) -> str:
    """Maiúsculas, sem acento, só letras/dígitos separados por um espaço."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c)
    )
    return re.sub(r"[^A-Za-z0-9]+", " ", sem_acento).upper().strip()


def tokens(texto: str, ignorar: Iterable[str] = ()) -> list[str]:
    ignoradas = {normalizar(p) for p in ignorar}
    return [t for t in normalizar(texto).split() if t not in ignoradas]


class ExtratorOportunidade:
    """Extrai números de oportunidade: OP10245, OP-10288, REF 10252, REF OP10301.

    Exige um prefixo configurado antes do número, para não confundir com código de
    banco ("TED 341") ou agência ("AG 0912").
    """

    def __init__(self, prefixos: Iterable[str]) -> None:
        alternativas = "|".join(re.escape(normalizar(p)) for p in prefixos)
        if not alternativas:
            raise ValueError("ao menos um prefixo de oportunidade é necessário")
        self._regex = re.compile(rf"\b(?:(?:{alternativas})\s*)+(\d+)\b")

    def extrair(self, texto: str) -> frozenset[str]:
        return frozenset(_sem_zeros(n) for n in self._regex.findall(normalizar(texto)))


def numeros(texto: str) -> frozenset[str]:
    """Todos os números de um campo que já é, por definição, a oportunidade (coluna do CRM)."""
    return frozenset(_sem_zeros(n) for n in re.findall(r"\d+", normalizar(texto)))


def _sem_zeros(numero: str) -> str:
    return numero.lstrip("0") or "0"


def comparar_nome(pagador: list[str], descricao: list[str]) -> ForcaEvidencia:
    """Procura o nome do pagador do CRM dentro da descrição do extrato.

    - NOME_EXATO: todos os tokens do pagador aparecem em sequência.
    - NOME_ABREVIADO: aparecem em sequência com nomes do meio/primeiro nome abreviados
      por iniciais (MARIANA C FERREIRA) ou com o sobrenome antes (SILVA J P).
      O sobrenome (último token) precisa estar sempre completo.
    """
    n = len(pagador)
    if n == 0 or n > len(descricao):
        return ForcaEvidencia.NENHUMA
    sobrenome = pagador[-1]
    ordens = [(pagador, False)]
    if n > 1:
        ordens.append(([sobrenome, *pagador[:-1]], True))

    melhor = ForcaEvidencia.NENHUMA
    for ordem, invertida in ordens:
        for inicio in range(len(descricao) - n + 1):
            janela = descricao[inicio:inicio + n]
            abreviado = invertida
            casou = True
            for esperado, encontrado in zip(ordem, janela):
                if esperado == encontrado:
                    continue
                if esperado != sobrenome and len(encontrado) == 1 and esperado.startswith(encontrado):
                    abreviado = True
                    continue
                casou = False
                break
            if casou:
                forca = ForcaEvidencia.NOME_ABREVIADO if abreviado else ForcaEvidencia.NOME_EXATO
                melhor = max(melhor, forca)
    return melhor
