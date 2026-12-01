"""Formatação de valores e datas para motivos e relatórios, conforme a configuração de saída."""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from conciliacao.config import FormatoSaida


class Formatador:
    def __init__(self, saida: FormatoSaida) -> None:
        self._saida = saida

    def valor(self, valor: Decimal) -> str:
        sinal = "-" if valor < 0 else ""
        inteiro, _, centavos = f"{abs(valor).quantize(Decimal('0.01'), ROUND_HALF_UP):f}".partition(".")
        grupos = []
        while len(inteiro) > 3:
            grupos.insert(0, inteiro[-3:])
            inteiro = inteiro[:-3]
        grupos.insert(0, inteiro)
        return f"{sinal}{self._saida.numero.separador_milhar.join(grupos)}{self._saida.numero.separador_decimal}{centavos}"

    def percentual(self, fracao: Decimal) -> str:
        texto = f"{(fracao * 100).quantize(Decimal('0.01'), ROUND_HALF_UP):f}"
        return texto.replace(".", self._saida.numero.separador_decimal) + "%"

    def data(self, valor: date) -> str:
        return valor.strftime(self._saida.formato_data)

    def mes(self, valor: date) -> str:
        return f"{valor.month:02d}/{valor.year}"
