"""Testes da API HTTP, com os arquivos reais enviados como upload."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from conciliacao import relatorios
from servidor.app import app

from tests.conftest import DADOS

CRM = DADOS / "crm_financeiros_zoho.csv"
ITAU = DADOS / "extrato_itau_out2026.csv"
CHASE = DADOS / "extrato_chase_oct2026.csv"


@pytest.fixture(scope="module")
def cliente():
    return TestClient(app)


def _arquivos(**campos):
    return [(campo, (caminho.name, caminho.read_bytes(), "text/csv")) for campo, caminho in campos.items()]


def test_saude(cliente):
    assert cliente.get("/api/saude").json() == {"status": "ok"}


def test_contas_vem_da_configuracao(cliente):
    dados = cliente.get("/api/contas").json()
    assert dados["campo_crm"] == "crm"
    assert [c["chave"] for c in dados["contas"]] == ["itau", "chase"]
    assert dados["exemplo_disponivel"] is True


def test_conciliar_upload_igual_ao_exemplo(cliente):
    resposta = cliente.post("/api/conciliar", files=_arquivos(crm=CRM, itau=ITAU, chase=CHASE))
    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["resumo"]["por_classificacao"] == {"Sim": 7, "Parcial": 5, "Não": 6}
    # Upload e exemplo usam o mesmo motor: o resultado tem de ser idêntico.
    assert dados == cliente.get("/api/exemplo").json()


def test_conciliar_so_um_extrato(cliente):
    resposta = cliente.post("/api/conciliar", files=_arquivos(crm=CRM, chase=CHASE))
    assert resposta.status_code == 200
    assert resposta.json()["resumo"]["creditos"] == 4


def test_zip_contem_os_arquivos_de_entrega(cliente):
    resposta = cliente.post("/api/conciliar/zip", files=_arquivos(crm=CRM, itau=ITAU, chase=CHASE))
    assert resposta.status_code == 200
    assert resposta.headers["content-type"] == "application/zip"
    nomes = set(zipfile.ZipFile(io.BytesIO(resposta.content)).namelist())
    assert nomes == {
        relatorios.ARQUIVO_CONCILIACAO, relatorios.ARQUIVO_CRM_PENDENTES,
        relatorios.ARQUIVO_ALERTAS, relatorios.ARQUIVO_JSON,
    }


def test_zip_e_deterministico(cliente):
    assert cliente.get("/api/exemplo/zip").content == cliente.get("/api/exemplo/zip").content


def test_sem_crm_retorna_422(cliente):
    resposta = cliente.post("/api/conciliar", files=_arquivos(itau=ITAU))
    assert resposta.status_code == 422
    assert "crm" in resposta.json()["detail"]


def test_sem_extrato_retorna_422(cliente):
    resposta = cliente.post("/api/conciliar", files=_arquivos(crm=CRM))
    assert resposta.status_code == 422


def test_campo_desconhecido_retorna_422(cliente):
    resposta = cliente.post("/api/conciliar", files=_arquivos(crm=CRM, bradesco=ITAU))
    assert resposta.status_code == 422
    assert "bradesco" in resposta.json()["detail"]


def test_arquivo_no_layout_errado_informa_o_nome(cliente):
    # Extrato do Chase enviado no campo do Itaú: colunas não batem.
    arquivos = [("crm", ("crm.csv", CRM.read_bytes(), "text/csv")),
                ("itau", ("trocado.csv", CHASE.read_bytes(), "text/csv"))]
    resposta = cliente.post("/api/conciliar", files=arquivos)
    assert resposta.status_code == 422
    assert "trocado.csv" in resposta.json()["detail"]
    assert "colunas ausentes" in resposta.json()["detail"]


def test_arquivo_vazio_retorna_422(cliente):
    arquivos = [("crm", ("crm.csv", b"", "text/csv")), ("itau", ("itau.csv", ITAU.read_bytes(), "text/csv"))]
    assert cliente.post("/api/conciliar", files=arquivos).status_code == 422


def test_arquivo_acima_do_limite_retorna_413(cliente):
    from servidor.app import cfg

    grande = b"x" * (cfg.api.tamanho_maximo_bytes + 1)
    arquivos = [("crm", ("crm.csv", grande, "text/csv")), ("itau", ("itau.csv", ITAU.read_bytes(), "text/csv"))]
    assert cliente.post("/api/conciliar", files=arquivos).status_code == 413
