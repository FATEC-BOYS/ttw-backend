import csv
import json

from conciliacao import relatorios
from conciliacao.cli import executar

from tests.conftest import CONFIG, DADOS


def _args(saida, crm=DADOS / "crm_financeiros_zoho.csv"):
    return [
        "--config", str(CONFIG),
        "--crm", str(crm),
        "--extrato", f"itau={DADOS / 'extrato_itau_out2026.csv'}",
        "--extrato", f"chase={DADOS / 'extrato_chase_oct2026.csv'}",
        "--saida", str(saida),
    ]


def test_cli_gera_os_arquivos_de_entrega(tmp_path, capsys):
    assert executar(_args(tmp_path)) == 0
    assert "18 créditos: 7 Sim, 5 Parcial, 6 Não" in capsys.readouterr().out

    with (tmp_path / relatorios.ARQUIVO_CONCILIACAO).open(encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    assert len(linhas) == 18
    assert list(linhas[0])[:8] == ["origem", "data", "descricao", "valor", "moeda", "classificacao", "id_crm", "motivo"]

    dados = json.loads((tmp_path / relatorios.ARQUIVO_JSON).read_text(encoding="utf-8"))
    assert dados["resumo"]["por_classificacao"] == {"Sim": 7, "Parcial": 5, "Não": 6}


def test_cli_arquivo_inexistente_retorna_erro(tmp_path, capsys):
    assert executar(_args(tmp_path, crm=tmp_path / "nao_existe.csv")) == 2
    assert "arquivo não encontrado" in capsys.readouterr().err


def test_cli_conta_nao_configurada(tmp_path, capsys):
    args = _args(tmp_path)
    args[args.index("--extrato") + 1] = f"bradesco={DADOS / 'extrato_itau_out2026.csv'}"
    assert executar(args) == 2
    assert "não configurada" in capsys.readouterr().err
