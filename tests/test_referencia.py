"""Resultado sobre os três arquivos reais, conferido contra a análise manual crédito a crédito.

A tabela abaixo foi escrita à mão a partir das regras do enunciado, não copiada da saída.
"""
import random
from collections import Counter

import pytest

from conciliacao import relatorios
from conciliacao.modelo import TipoAssociacao
from conciliacao.motor import conciliar

# (origem, linha no arquivo, classificação, IDs do CRM)
ESPERADO = [
    ("Itaú", 3, "Sim", "F001"),           # nome exato, valor exato
    ("Itaú", 5, "Sim", "F002"),           # OP10245
    ("Itaú", 6, "Sim", "F003"),           # REF 10252, -0,83%
    ("Itaú", 7, "Não", ""),               # F004 em setembro
    ("Itaú", 8, "Parcial", "F005+F006"),  # split
    ("Itaú", 9, "Parcial", "F007"),       # parcelamento 1/2
    ("Itaú", 10, "Não", ""),              # só F008, REPASSE
    ("Itaú", 11, "Parcial", "F009"),      # depósito sem identificação, empate com F010
    ("Itaú", 12, "Não", ""),              # estornado
    ("Itaú", 13, "Parcial", "F007"),      # parcelamento 2/2
    ("Itaú", 15, "Sim", "F011"),          # reenvio após estorno
    ("Itaú", 16, "Não", ""),              # F012 com 4,44% de diferença
    ("Itaú", 17, "Sim", "F013"),          # SILVA J P
    ("Itaú", 18, "Não", ""),              # F014 em EUR
    ("Chase", 2, "Sim", "F015"),          # OP10301
    ("Chase", 3, "Sim", "F016"),          # -0,29%
    ("Chase", 4, "Parcial", "F017"),      # empate com F018
    ("Chase", 5, "Não", ""),              # Kim Nakamura sem registro
]


@pytest.fixture(scope="module")
def resultado(cfg, lancamentos_reais, registros_reais):
    return conciliar(lancamentos_reais, registros_reais, cfg)


def test_cada_credito_bate_com_a_analise_manual(resultado):
    obtido = [
        (r.credito.origem, r.credito.linha, r.classificacao.value, "+".join(r.ids_crm))
        for r in resultado.creditos
    ]
    assert obtido == ESPERADO


def test_toda_linha_tem_motivo(resultado):
    assert all(r.motivo.strip() for r in resultado.creditos)


def test_registros_sem_recebimento(resultado):
    situacao = {p.registro.id: p.situacao for p in resultado.crm_pendentes}
    assert situacao == {
        "F004": "sem recebimento",
        "F008": "descartado (REPASSE)",
        "F010": "sem recebimento",
        "F012": "sem recebimento",
        "F014": "sem recebimento",
        "F018": "sem recebimento",
        "F019": "sem recebimento",
    }


def test_alertas_principais(resultado):
    tipos = Counter(a.tipo for a in resultado.alertas)
    assert tipos["DUPLICIDADE_CRM"] == 1  # só F017/F018 (F005/F006 são Hotel e Aéreo)
    assert tipos["EMPATE"] == 2
    assert tipos["ESTORNO"] == 1
    assert tipos["REPASSE_COM_CREDITO"] == 1
    assert tipos["CREDITO_NAO_IDENTIFICADO"] == 1
    assert tipos["SALDO_INCONSISTENTE"] == 0


def test_um_para_um_exceto_parcelamento(resultado):
    usos = Counter(
        id_crm
        for r in resultado.creditos
        if r.tipo is not TipoAssociacao.PARCELAMENTO
        for id_crm in r.ids_crm
    )
    assert all(n == 1 for n in usos.values())


@pytest.mark.parametrize("semente", range(5))
def test_determinismo_com_entrada_embaralhada(cfg, lancamentos_reais, registros_reais, resultado, semente):
    rnd = random.Random(semente)
    lancamentos = list(lancamentos_reais)
    registros = list(registros_reais)
    rnd.shuffle(lancamentos)
    rnd.shuffle(registros)
    assert conciliar(lancamentos, registros, cfg) == resultado


def test_idempotencia_dos_arquivos_gerados(cfg, resultado, tmp_path):
    relatorios.gravar(resultado, tmp_path / "a", cfg.saida)
    relatorios.gravar(resultado, tmp_path / "b", cfg.saida)
    relatorios.gravar(resultado, tmp_path / "b", cfg.saida)  # regravar não acumula nada
    for nome in (relatorios.ARQUIVO_CONCILIACAO, relatorios.ARQUIVO_CRM_PENDENTES,
                 relatorios.ARQUIVO_ALERTAS, relatorios.ARQUIVO_JSON):
        assert (tmp_path / "a" / nome).read_bytes() == (tmp_path / "b" / nome).read_bytes()
