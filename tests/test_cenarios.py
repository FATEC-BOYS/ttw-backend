"""Cenários de negócio isolados, cada um com o mínimo de dados para exercitar uma regra."""
from conciliacao.modelo import Classificacao, TipoAssociacao
from conciliacao.motor import conciliar


def _por_linha(resultado):
    return {r.credito.linha: r for r in resultado.creditos}


def test_estorno_faz_o_reenvio_ficar_com_o_registro(cfg, fab):
    original = fab.lanc("2026-10-21", "TED GUSTAVO R PEREIRA OP-10288", "9100.00")
    estorno = fab.lanc("2026-10-23", "ESTORNO TED GUSTAVO R PEREIRA", "-9100.00")
    reenvio = fab.lanc("2026-10-23", "TED GUSTAVO R PEREIRA OP-10288", "9100.00")
    registro = fab.reg("F011", "Gustavo Rocha Pereira", "2026-10-21", "9100.00", oportunidade="OP-10288")

    r = _por_linha(conciliar([original, estorno, reenvio], [registro], cfg))

    assert r[original.linha].classificacao is Classificacao.NAO
    assert r[original.linha].tipo is TipoAssociacao.ESTORNADO
    assert r[reenvio.linha].classificacao is Classificacao.SIM
    assert r[reenvio.linha].ids_crm == ("F011",)
    assert estorno.linha not in r  # estorno não é crédito


def test_estorno_sem_credito_de_origem_gera_alerta(cfg, fab):
    estorno = fab.lanc("2026-10-23", "ESTORNO TED FULANO", "-500.00")
    resultado = conciliar([estorno], [], cfg)
    assert [a.tipo for a in resultado.alertas] == ["ESTORNO_SEM_ORIGEM"]


def test_dois_creditos_disputando_um_registro_sem_estorno(cfg, fab):
    c1 = fab.lanc("2026-10-21", "TED GUSTAVO R PEREIRA OP-10288", "9100.00")
    c2 = fab.lanc("2026-10-23", "TED GUSTAVO R PEREIRA OP-10288", "9100.00")
    registro = fab.reg("F011", "Gustavo Rocha Pereira", "2026-10-21", "9100.00", oportunidade="OP-10288")

    r = _por_linha(conciliar([c1, c2], [registro], cfg))

    # Um para um: só um crédito fica com F011; o mais próximo da data do registro vence.
    assert r[c1.linha].ids_crm == ("F011",)
    assert r[c1.linha].classificacao is Classificacao.PARCIAL  # há outro crédito disputando
    assert r[c2.linha].classificacao is Classificacao.NAO
    assert "já foi usado" in r[c2.linha].motivo


def test_split_dois_registros_do_mesmo_cliente(cfg, fab):
    credito = fab.lanc("2026-10-14", "TED LUCAS OLIVEIRA", "6000.00")
    hotel = fab.reg("F005", "Lucas Oliveira", "2026-10-14", "3000.00", nome="Recebimento - Hotel")
    aereo = fab.reg("F006", "Lucas Oliveira", "2026-10-14", "3000.00", nome="Recebimento - Aéreo")

    (r,) = conciliar([credito], [hotel, aereo], cfg).creditos

    assert r.classificacao is Classificacao.PARCIAL
    assert r.tipo is TipoAssociacao.SPLIT
    assert r.ids_crm == ("F005", "F006")


def test_split_nao_junta_clientes_diferentes(cfg, fab):
    credito = fab.lanc("2026-10-14", "TED LUCAS OLIVEIRA", "6000.00")
    a = fab.reg("F005", "Lucas Oliveira", "2026-10-14", "3000.00")
    b = fab.reg("F006", "Ana Torres", "2026-10-14", "3000.00")

    (r,) = conciliar([credito], [a, b], cfg).creditos

    assert r.classificacao is Classificacao.NAO


def test_parcelamento_dois_creditos_um_registro(cfg, fab):
    c1 = fab.lanc("2026-10-15", "PIX RECEBIDO FERNANDA LIMA", "10000.00")
    c2 = fab.lanc("2026-10-22", "PIX RECEBIDO FERNANDA LIMA", "10000.00")
    registro = fab.reg("F007", "Fernanda Lima", "2026-10-15", "20000.00")

    resultado = conciliar([c1, c2], [registro], cfg)

    for r in resultado.creditos:
        assert r.classificacao is Classificacao.PARCIAL
        assert r.tipo is TipoAssociacao.PARCELAMENTO
        assert r.ids_crm == ("F007",)
    assert resultado.crm_pendentes == ()


def test_parcelamento_exige_evidencia_nos_dois_creditos(cfg, fab):
    # Dois depósitos sem identificação não podem "virar" parcelamento por coincidência de soma.
    c1 = fab.lanc("2026-10-15", "DEP DINHEIRO AG 0912", "10000.00")
    c2 = fab.lanc("2026-10-22", "DEP DINHEIRO AG 0912", "10000.00")
    registro = fab.reg("F007", "Fernanda Lima", "2026-10-15", "20000.00")

    resultado = conciliar([c1, c2], [registro], cfg)

    assert all(r.classificacao is Classificacao.NAO for r in resultado.creditos)


def test_associacao_direta_tem_prioridade_sobre_soma(cfg, fab):
    credito = fab.lanc("2026-10-14", "TED LUCAS OLIVEIRA", "6000.00")
    direto = fab.reg("F001", "Lucas Oliveira", "2026-10-14", "6000.00")
    parte1 = fab.reg("F002", "Lucas Oliveira", "2026-10-14", "3000.00")
    parte2 = fab.reg("F003", "Lucas Oliveira", "2026-10-14", "3000.00")

    (r,) = conciliar([credito], [direto, parte1, parte2], cfg).creditos

    assert r.ids_crm == ("F001",)
    assert r.classificacao is Classificacao.SIM


def test_empate_vira_parcial_e_cita_o_concorrente(cfg, fab):
    credito = fab.lanc("2026-10-20", "DEP DINHEIRO AG 0912", "3500.00")
    a = fab.reg("F009", "Paulo Mendes", "2026-10-20", "3500.00")
    b = fab.reg("F010", "Ana Torres", "2026-10-20", "3500.00")

    resultado = conciliar([credito], [b, a], cfg)
    (r,) = resultado.creditos

    assert r.classificacao is Classificacao.PARCIAL
    assert r.ids_crm == ("F009",)
    assert "F010" in r.motivo
    assert [p.registro.id for p in resultado.crm_pendentes] == ["F010"]


def test_evidencia_desempata_antes_do_id(cfg, fab):
    credito = fab.lanc("2026-10-20", "PIX RECEBIDO ANA TORRES", "3500.00")
    a = fab.reg("F009", "Paulo Mendes", "2026-10-20", "3500.00")
    b = fab.reg("F010", "Ana Torres", "2026-10-20", "3500.00")

    (r,) = conciliar([credito], [a, b], cfg).creditos

    assert r.ids_crm == ("F010",)
    # F009 continua compatível e livre, então concorre: não pode ser "Sim".
    assert r.classificacao is Classificacao.PARCIAL


def test_repasse_nao_concilia_e_gera_alerta(cfg, fab):
    credito = fab.lanc("2026-10-18", "PIX RECEBIDO BEATRIZ ROCHA", "7200.00")
    repasse = fab.reg("F008", "Beatriz Rocha", "2026-10-18", "7200.00", nome="REPASSE fornecedor - Beatriz Rocha")

    resultado = conciliar([credito], [repasse], cfg)
    (r,) = resultado.creditos

    assert r.classificacao is Classificacao.NAO
    assert "REPASSE" in r.motivo
    assert "REPASSE_COM_CREDITO" in {a.tipo for a in resultado.alertas}


def test_motivo_explica_registro_em_outro_mes(cfg, fab):
    credito = fab.lanc("2026-10-12", "PIX RECEBIDO CARLA M SOUZA", "15000.00")
    registro = fab.reg("F004", "Carla Mendes Souza", "2026-09-28", "15000.00")

    (r,) = conciliar([credito], [registro], cfg).creditos

    assert r.classificacao is Classificacao.NAO
    assert "outro mês" in r.motivo


def test_valor_fora_da_tolerancia_e_nao_com_motivo(cfg, fab):
    credito = fab.lanc("2026-10-25", "PIX RECEBIDO HELENA DUARTE", "2150.00")
    registro = fab.reg("F012", "Helena Duarte", "2026-10-25", "2250.00")

    (r,) = conciliar([credito], [registro], cfg).creditos

    assert r.classificacao is Classificacao.NAO
    assert "acima da tolerância" in r.motivo


def test_oportunidade_divergente_nao_conta_como_evidencia(cfg, fab):
    credito = fab.lanc("2026-10-07", "TED MARIANA C FERREIRA OP99999", "8320.00")
    registro = fab.reg("F002", "Mariana Costa Ferreira", "2026-10-07", "8320.00", oportunidade="OP-10245")

    (r,) = conciliar([credito], [registro], cfg).creditos

    assert r.classificacao is Classificacao.PARCIAL
    assert "99999" in r.motivo
