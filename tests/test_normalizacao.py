import pytest

from conciliacao.modelo import ForcaEvidencia
from conciliacao.normalizacao import ExtratorOportunidade, comparar_nome, normalizar, tokens


@pytest.fixture
def extrator(cfg):
    return ExtratorOportunidade(cfg.regras.prefixos_oportunidade)


@pytest.mark.parametrize(
    "descricao, esperado",
    [
        ("TED 341 MARIANA C FERREIRA OP10245", {"10245"}),
        ("TED GUSTAVO R PEREIRA OP-10288", {"10288"}),
        ("TED AGENCIA VIAJAR BEM LTDA REF 10252", {"10252"}),
        ("WIRE INCOMING ORG: SMITH FAMILY TRUST REF OP10301", {"10301"}),
    ],
)
def test_extrai_oportunidade_nas_varias_grafias(extrator, descricao, esperado):
    assert extrator.extrair(descricao) == esperado


@pytest.mark.parametrize("descricao", ["TED 341 MARIANA C FERREIRA", "DEP DINHEIRO AG 0912", "SHOP 12345"])
def test_nao_confunde_codigo_de_banco_ou_agencia_com_oportunidade(extrator, descricao):
    assert extrator.extrair(descricao) == frozenset()


def test_normaliza_acentos_e_pontuacao():
    assert normalizar("Agência Viajar-Bem: Ltda.") == "AGENCIA VIAJAR BEM LTDA"


@pytest.mark.parametrize(
    "pagador, descricao, esperado",
    [
        ("João Pedro Silva", "PIX RECEBIDO JOAO PEDRO SILVA", ForcaEvidencia.NOME_EXATO),
        ("Mariana Costa Ferreira", "TED 341 MARIANA C FERREIRA OP10245", ForcaEvidencia.NOME_ABREVIADO),
        ("João Pedro Silva", "PIX RECEBIDO SILVA J P", ForcaEvidencia.NOME_ABREVIADO),
        ("Andes Travel LLC", "FEDWIRE CREDIT VIA BANK OF AMERICA ORG: ANDES TRAVEL LLC", ForcaEvidencia.NOME_EXATO),
        # sobrenome nunca pode ser abreviado
        ("Mariana Costa Ferreira", "TED MARIANA COSTA F", ForcaEvidencia.NENHUMA),
        # nome diferente
        ("Paulo Mendes", "DEP DINHEIRO AG 0912", ForcaEvidencia.NENHUMA),
        # homônimo parcial não basta
        ("Gustavo Rocha Pereira", "PIX RECEBIDO BEATRIZ ROCHA", ForcaEvidencia.NENHUMA),
    ],
)
def test_compara_nomes(cfg, pagador, descricao, esperado):
    ignorar = cfg.regras.palavras_ignoradas_nome
    assert comparar_nome(tokens(pagador, ignorar), tokens(descricao, ignorar)) == esperado
