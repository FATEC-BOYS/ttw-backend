from decimal import Decimal

from conciliacao import regras


def test_tolerancia_no_limite_exato_de_1_por_cento(cfg):
    assert regras.dentro_tolerancia(Decimal("9900.00"), Decimal("10000.00"), cfg.regras)
    assert regras.dentro_tolerancia(Decimal("10100.00"), Decimal("10000.00"), cfg.regras)


def test_tolerancia_acima_de_1_por_cento(cfg):
    assert not regras.dentro_tolerancia(Decimal("9899.99"), Decimal("10000.00"), cfg.regras)


def test_tolerancia_sem_erro_de_ponto_flutuante(cfg):
    # Com float, 0.1 + 0.2 != 0.3; com Decimal a regra é exata.
    assert regras.dentro_tolerancia(Decimal("0.30"), Decimal("0.1") + Decimal("0.2"), cfg.regras)


def test_compatibilidade_exige_mesmo_mes(cfg, fab):
    credito = fab.lanc("2026-10-12", "PIX RECEBIDO CARLA M SOUZA", "15000.00")
    registro = fab.reg("F004", "Carla Mendes Souza", "2026-09-28", "15000.00")
    assert not regras.compativel(credito, registro, cfg.regras)


def test_compatibilidade_exige_mesma_moeda_sem_cambio(cfg, fab):
    credito = fab.lanc("2026-10-30", "PIX RECEBIDO MARCOS VIEIRA", "4400.00")
    registro = fab.reg("F014", "Marcos Vieira", "2026-10-30", "4400.00", moeda="EUR")
    assert not regras.compativel(credito, registro, cfg.regras)


def test_so_creditos_entram(cfg, fab):
    assert regras.eh_credito(fab.lanc("2026-10-05", "PIX RECEBIDO X", "10.00"), cfg.regras)
    assert not regras.eh_credito(fab.lanc("2026-10-06", "TARIFA PACOTE SERVICOS", "-89.90"), cfg.regras)
    assert not regras.eh_credito(fab.lanc("2026-10-31", "SALDO DO DIA", None, saldo="1.00"), cfg.regras)
    assert not regras.eh_credito(fab.lanc("2026-10-23", "ESTORNO TED X", "-10.00"), cfg.regras)
    # estorno a crédito (devolução de tarifa) também não é recebimento
    assert not regras.eh_credito(fab.lanc("2026-10-23", "ESTORNO TARIFA", "89.90"), cfg.regras)


def test_repasse_e_descartado_em_qualquer_caixa(cfg, fab):
    assert regras.eh_repasse(fab.reg("F1", "Beatriz", "2026-10-18", "1", nome="REPASSE fornecedor"), cfg.regras)
    assert regras.eh_repasse(fab.reg("F2", "Beatriz", "2026-10-18", "1", nome="Repasse - hotel"), cfg.regras)
    assert not regras.eh_repasse(fab.reg("F3", "Beatriz", "2026-10-18", "1", nome="Recebimento"), cfg.regras)
