"""Confere se o extrato foi lido corretamente: saldo corrente e coluna de tipo.

Se um valor for lido com separador errado, o saldo deixa de fechar. É a forma mais
barata de provar ao financeiro que nenhum lançamento foi perdido ou distorcido.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from conciliacao.config import LayoutConta
from conciliacao.modelo import Alerta, Lancamento, Severidade


def verificar_saldos(
    lancamentos: list[Lancamento], formatar: Callable[[Decimal], str]
) -> list[Alerta]:
    """Percorre o extrato na ordem do arquivo: saldo_anterior + valor deve dar o saldo da linha."""
    alertas: list[Alerta] = []
    saldo_corrente: Decimal | None = None
    for lanc in sorted(lancamentos, key=lambda l: l.linha):
        if lanc.saldo is None:
            if lanc.valor is not None and saldo_corrente is not None:
                saldo_corrente += lanc.valor
            continue
        if lanc.valor is None:
            # Linha só de saldo (ex.: SALDO ANTERIOR / SALDO DO DIA)
            if saldo_corrente is not None and saldo_corrente != lanc.saldo:
                alertas.append(_divergencia(lanc, saldo_corrente, formatar))
            saldo_corrente = lanc.saldo
            continue
        if saldo_corrente is not None:
            esperado = saldo_corrente + lanc.valor
            if esperado != lanc.saldo:
                alertas.append(_divergencia(lanc, esperado, formatar))
        saldo_corrente = lanc.saldo
    return alertas


def _divergencia(lanc: Lancamento, esperado: Decimal, formatar: Callable[[Decimal], str]) -> Alerta:
    return Alerta(
        severidade=Severidade.ALTA,
        tipo="SALDO_INCONSISTENTE",
        referencias=(lanc.referencia,),
        mensagem=(
            f"Saldo informado {formatar(lanc.saldo)} difere do calculado {formatar(esperado)}. "
            "Possível lançamento ausente ou valor lido incorretamente."
        ),
    )


def verificar_tipos(lancamentos: list[Lancamento], layout: LayoutConta) -> list[Alerta]:
    """Quando o banco informa CREDIT/DEBIT, o sinal do valor tem de concordar."""
    if not layout.coluna_tipo:
        return []
    alertas: list[Alerta] = []
    for lanc in lancamentos:
        if lanc.valor is None or lanc.tipo_informado is None:
            continue
        tipo = lanc.tipo_informado.upper()
        if (tipo == layout.tipo_credito and lanc.valor <= 0) or (
            tipo == layout.tipo_debito and lanc.valor >= 0
        ):
            alertas.append(
                Alerta(
                    severidade=Severidade.ALTA,
                    tipo="TIPO_INCONSISTENTE",
                    referencias=(lanc.referencia,),
                    mensagem=f"Tipo '{lanc.tipo_informado}' não confere com o sinal do valor.",
                )
            )
    return alertas
