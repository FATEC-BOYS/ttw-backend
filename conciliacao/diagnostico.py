"""Fase 6: explica os "Não" e levanta alertas sobre os dados.

Para cada crédito sem registro compatível, procura o "quase-acerto": um registro que
seria compatível se uma única restrição fosse relaxada (outro mês, outra moeda, valor
fora da tolerância, registro de REPASSE). Isso transforma "não achei" em uma pista.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from conciliacao.config import Configuracao
from conciliacao.formatacao import Formatador
from conciliacao.modelo import Alerta, Lancamento, RegistroCRM, Severidade
from conciliacao.normalizacao import normalizar, numeros
from conciliacao.regras import (
    AvaliadorEvidencia,
    compativel,
    dentro_tolerancia,
    diferenca_relativa,
    mesma_moeda,
    mesmo_mes,
)


@dataclass
class Diagnostico:
    motivos: list[str] = field(default_factory=list)
    alertas: list[Alerta] = field(default_factory=list)
    # Observações a anexar nos registros do CRM que ficaram sem recebimento.
    notas_crm: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))


class Diagnosticador:
    def __init__(self, config: Configuracao, avaliador: AvaliadorEvidencia, fmt: Formatador) -> None:
        self._regras = config.regras
        self._avaliador = avaliador
        self._fmt = fmt

    def explicar_nao(
        self,
        credito: Lancamento,
        crm_validos: tuple[RegistroCRM, ...],
        crm_descartados: tuple[RegistroCRM, ...],
        uso: dict[str, str],
    ) -> Diagnostico:
        """uso: id do registro -> descrição de quem o consumiu (para registros já conciliados)."""
        d = Diagnostico()
        f = self._fmt
        tol = f"{self._regras.tolerancia_percentual.normalize():f}%"
        livres = [r for r in crm_validos if r.id not in uso]

        for r in crm_validos:
            if r.id in uso and compativel(credito, r, self._regras):
                d.motivos.append(f"registro compatível {r.id} já foi usado por {uso[r.id]}")

        for r in crm_descartados:
            if compativel(credito, r, self._regras):
                ev = self._avaliador.avaliar(credito, r)
                d.motivos.append(
                    f"o registro com mesmo valor e mês é {r.id}, um REPASSE descartado pela regra 7"
                )
                d.alertas.append(Alerta(
                    Severidade.ALTA, "REPASSE_COM_CREDITO", (credito.referencia, r.id),
                    f"Crédito de {f.valor(credito.valor)} em {f.data(credito.data)} corresponde ao "
                    f"registro {r.id} ('{r.nome}'), marcado como REPASSE ({ev.detalhe}). "
                    "Confirmar se é recebimento de cliente lançado com o nome errado.",
                ))
                d.notas_crm[r.id].append(
                    f"crédito {credito.referencia} de {f.valor(credito.valor)} corresponde a este REPASSE"
                )

        for r in livres:
            ev = self._avaliador.avaliar(credito, r)
            if not ev.forca.forte:
                continue
            valor_ok = dentro_tolerancia(credito.valor, r.valor, self._regras)
            moeda_ok = mesma_moeda(credito, r)
            mes_ok = mesmo_mes(credito, r)

            if valor_ok and moeda_ok and not mes_ok:
                d.motivos.append(
                    f"mesmo valor no CRM ({r.id}: {ev.detalhe}), mas em outro mês ({f.mes(r.data)})"
                )
                d.alertas.append(Alerta(
                    Severidade.MEDIA, "REGISTRO_EM_OUTRO_MES", (credito.referencia, r.id),
                    f"Crédito em {f.data(credito.data)} corresponde a {r.id}, registrado em "
                    f"{f.data(r.data)}. Conferir a data no CRM.",
                ))
                d.notas_crm[r.id].append(
                    f"crédito {credito.referencia} de {f.data(credito.data)} tem mesmo valor e pagador, em outro mês"
                )
            elif valor_ok and mes_ok and not moeda_ok:
                d.motivos.append(
                    f"mesmo valor no CRM ({r.id}: {ev.detalhe}), mas em moeda {r.moeda} "
                    f"(crédito em {credito.moeda}; não há conversão de câmbio)"
                )
                d.alertas.append(Alerta(
                    Severidade.ALTA, "MOEDA_DIVERGENTE", (credito.referencia, r.id),
                    f"{r.id} está em {r.moeda}, mas o crédito correspondente entrou em "
                    f"{credito.moeda} na conta {credito.origem}. Provável erro de moeda no CRM.",
                ))
                d.notas_crm[r.id].append(
                    f"crédito {credito.referencia} tem mesmo valor e pagador, em {credito.moeda}"
                )
            elif moeda_ok and mes_ok and not valor_ok:
                pct = f.percentual(diferenca_relativa(credito.valor, r.valor))
                d.motivos.append(
                    f"registro {r.id} ({ev.detalhe}) tem valor {f.valor(r.valor)}: diferença de {pct}, "
                    f"acima da tolerância de {tol}"
                )
                d.alertas.append(Alerta(
                    Severidade.MEDIA, "VALOR_DIVERGENTE", (credito.referencia, r.id),
                    f"Crédito de {f.valor(credito.valor)} e registro {r.id} de {f.valor(r.valor)} "
                    f"({pct} de diferença). Conferir desconto, pagamento parcial ou erro de digitação.",
                ))
                d.notas_crm[r.id].append(
                    f"crédito {credito.referencia} do mesmo pagador com valor {f.valor(credito.valor)} ({pct} de diferença)"
                )

        if not d.motivos:
            d.motivos.append("nenhum registro no CRM com mesma moeda, mês e valor compatível")
            d.alertas.append(Alerta(
                Severidade.ALTA, "CREDITO_NAO_IDENTIFICADO", (credito.referencia,),
                f"Crédito de {f.valor(credito.valor)} {credito.moeda} em {f.data(credito.data)} "
                f"('{credito.descricao}') sem registro no CRM.",
            ))
        return d

    def alertas_crm(
        self, crm_validos: tuple[RegistroCRM, ...], config: Configuracao, meses_extrato: set[tuple[int, int]]
    ) -> tuple[list[Alerta], dict[str, list[str]]]:
        alertas: list[Alerta] = []
        notas: dict[str, list[str]] = defaultdict(list)

        grupos: dict[tuple, list[RegistroCRM]] = defaultdict(list)
        for r in crm_validos:
            # O nome do financeiro entra na chave: F005 (Hotel) e F006 (Aéreo) são
            # recebimentos distintos da mesma oportunidade, não duplicidade.
            chave = (normalizar(r.nome), normalizar(r.pagador), numeros(r.oportunidade), r.data, r.valor, r.moeda)
            grupos[chave].append(r)
        for repetidos in grupos.values():
            if len(repetidos) > 1:
                ids = tuple(r.id for r in repetidos)
                alertas.append(Alerta(
                    Severidade.ALTA, "DUPLICIDADE_CRM", ids,
                    f"Registros {', '.join(ids)} idênticos (nome, pagador, oportunidade, data, valor e moeda). "
                    "Provável lançamento duplicado ou parcela ainda não recebida.",
                ))
                for r in repetidos:
                    outros = ", ".join(i for i in ids if i != r.id)
                    notas[r.id].append(f"idêntico a {outros} (possível duplicidade)")

        moeda_por_banco = {normalizar(c.banco_no_crm): c for c in config.contas.values()}
        for r in crm_validos:
            conta = moeda_por_banco.get(normalizar(r.banco))
            if conta and conta.moeda != r.moeda:
                alertas.append(Alerta(
                    Severidade.ALTA, "MOEDA_INCOMPATIVEL_COM_CONTA", (r.id,),
                    f"{r.id} indica banco {r.banco} (conta em {conta.moeda}), mas moeda {r.moeda}.",
                ))
            if (r.data.year, r.data.month) not in meses_extrato:
                alertas.append(Alerta(
                    Severidade.MEDIA, "REGISTRO_FORA_DO_PERIODO", (r.id,),
                    f"{r.id} tem data {self._fmt.data(r.data)}, fora do período dos extratos.",
                ))
                notas[r.id].append("data fora do período dos extratos")
        return alertas, notas

    def alertas_extrato(self, creditos: tuple[Lancamento, ...]) -> list[Alerta]:
        grupos: dict[tuple, list[Lancamento]] = defaultdict(list)
        for c in creditos:
            grupos[(c.conta, c.data, c.valor, normalizar(c.descricao))].append(c)
        return [
            Alerta(
                Severidade.MEDIA, "DUPLICIDADE_EXTRATO", tuple(c.referencia for c in repetidos),
                f"Créditos idênticos no extrato ({self._fmt.valor(repetidos[0].valor)} em "
                f"{self._fmt.data(repetidos[0].data)}). Confirmar se não é lançamento em dobro.",
            )
            for repetidos in grupos.values() if len(repetidos) > 1
        ]
