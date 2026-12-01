from datetime import date
from decimal import Decimal

import pytest

from conciliacao.config import FormatoNumero
from conciliacao.formatacao import Formatador
from conciliacao.integridade import verificar_saldos, verificar_tipos
from conciliacao.parsers import ErroLeitura, ler_extrato
from conciliacao.parsers.comum import converter_data, converter_valor

BR = FormatoNumero(separador_decimal=",", separador_milhar=".")
US = FormatoNumero(separador_decimal=".", separador_milhar=",")


@pytest.mark.parametrize(
    "texto, formato, esperado",
    [
        ("12.500,00", BR, Decimal("12500.00")),
        ("-89,90", BR, Decimal("-89.90")),
        ("25,000.00", US, Decimal("25000.00")),
        ("-15.00", US, Decimal("-15.00")),
        ("", BR, None),
    ],
)
def test_converte_valores_nos_dois_padroes(texto, formato, esperado):
    assert converter_valor(texto, formato) == esperado


def test_valor_invalido_gera_erro():
    with pytest.raises(ValueError):
        converter_valor("12,5,0", US)


def test_data_americana_nao_vira_marco():
    # 10/03 no Chase é 3 de outubro, não 10 de março.
    assert converter_data("10/03/2026", "%m/%d/%Y") == date(2026, 10, 3)
    assert converter_data("10/03/2026", "%d/%m/%Y") == date(2026, 3, 10)


def test_le_extratos_reais(lancamentos_reais):
    itau = [l for l in lancamentos_reais if l.conta == "itau"]
    chase = [l for l in lancamentos_reais if l.conta == "chase"]
    assert len(itau) == 18 and len(chase) == 5
    assert all(l.moeda == "BRL" for l in itau) and all(l.moeda == "USD" for l in chase)


def test_saldos_reais_fecham(cfg, lancamentos_reais):
    fmt = Formatador(cfg.saida)
    for conta in ("itau", "chase"):
        itens = [l for l in lancamentos_reais if l.conta == conta]
        assert verificar_saldos(itens, fmt.valor) == []
        assert verificar_tipos(itens, cfg.conta(conta)) == []


def test_saldo_detecta_valor_lido_errado(cfg, tmp_path):
    arquivo = tmp_path / "itau.csv"
    arquivo.write_text(
        "Data;Lançamento;Valor (R$);Saldo (R$)\n"
        "30/09/2026;SALDO ANTERIOR;;1.000,00\n"
        "05/10/2026;PIX RECEBIDO FULANO;500,00;1.600,00\n",
        encoding="utf-8",
    )
    itens = ler_extrato(arquivo, cfg.conta("itau"))
    alertas = verificar_saldos(itens, Formatador(cfg.saida).valor)
    assert [a.tipo for a in alertas] == ["SALDO_INCONSISTENTE"]


def test_coluna_ausente_falha_com_arquivo_e_linha(cfg, tmp_path):
    arquivo = tmp_path / "itau.csv"
    arquivo.write_text("Data;Descricao;Valor\n05/10/2026;X;1,00\n", encoding="utf-8")
    with pytest.raises(ErroLeitura, match="colunas ausentes"):
        ler_extrato(arquivo, cfg.conta("itau"))


def test_data_invalida_informa_linha(cfg, tmp_path):
    arquivo = tmp_path / "itau.csv"
    arquivo.write_text(
        "Data;Lançamento;Valor (R$);Saldo (R$)\n2026-10-05;PIX;1,00;1,00\n", encoding="utf-8"
    )
    with pytest.raises(ErroLeitura, match="linha 2"):
        ler_extrato(arquivo, cfg.conta("itau"))
