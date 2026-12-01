"""Fixtures compartilhadas. Os testes usam a configuração real e objetos de domínio reais."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from conciliacao import config as configuracao
from conciliacao.modelo import Lancamento, RegistroCRM
from conciliacao.parsers import ler_crm, ler_extrato

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
CONFIG = RAIZ / "config" / "padrao.toml"


@pytest.fixture(scope="session")
def cfg():
    return configuracao.carregar(CONFIG)


@pytest.fixture(scope="session")
def lancamentos_reais(cfg):
    return (
        ler_extrato(DADOS / "extrato_itau_out2026.csv", cfg.conta("itau"))
        + ler_extrato(DADOS / "extrato_chase_oct2026.csv", cfg.conta("chase"))
    )


@pytest.fixture(scope="session")
def registros_reais(cfg):
    return ler_crm(DADOS / "crm_financeiros_zoho.csv", cfg.crm)


class Fabrica:
    """Monta lançamentos e registros para cenários pequenos e explícitos."""

    def __init__(self, cfg) -> None:
        self._cfg = cfg
        self._linha = 1

    def lanc(self, data: str, descricao: str, valor: str | None, conta: str = "itau", saldo: str | None = None):
        self._linha += 1
        layout = self._cfg.conta(conta)
        return Lancamento(
            conta=conta,
            origem=layout.origem,
            linha=self._linha,
            data=date.fromisoformat(data),
            descricao=descricao,
            valor=Decimal(valor) if valor is not None else None,
            saldo=Decimal(saldo) if saldo is not None else None,
            moeda=layout.moeda,
        )

    @staticmethod
    def reg(
        id: str, pagador: str, data: str, valor: str, moeda: str = "BRL", oportunidade: str = "",
        nome: str | None = None, banco: str = "Itaú",
    ) -> RegistroCRM:
        return RegistroCRM(
            id=id,
            nome=nome or f"Recebimento - {pagador}",
            oportunidade=oportunidade,
            pagador=pagador,
            data=date.fromisoformat(data),
            valor=Decimal(valor),
            moeda=moeda,
            tipo_pagamento="PIX",
            banco=banco,
            linha=int(id.lstrip("F") or 0) + 1,
        )


@pytest.fixture
def fab(cfg):
    return Fabrica(cfg)
