"""Fase 1: separa o que entra na conciliação e trata estornos na origem.

O estorno é pareado com o crédito que ele anula ANTES da associação. Se isso fosse
deixado para depois, o crédito estornado poderia ficar com o registro do CRM e o
reenvio (o dinheiro que de fato ficou na conta) seria marcado como duplicidade.
"""
from __future__ import annotations

from dataclasses import dataclass

from conciliacao.config import Regras
from conciliacao.modelo import Lancamento, RegistroCRM
from conciliacao.normalizacao import tokens
from conciliacao.regras import eh_credito, eh_estorno, eh_repasse


@dataclass(frozen=True)
class EntradaPreparada:
    creditos: tuple[Lancamento, ...]
    estornados: dict[str, Lancamento]          # chave do crédito -> estorno que o anulou
    estornos_sem_origem: tuple[Lancamento, ...]
    crm_validos: tuple[RegistroCRM, ...]
    crm_descartados: tuple[RegistroCRM, ...]


def parear_estornos(
    creditos: list[Lancamento], estornos: list[Lancamento], regras: Regras
) -> tuple[dict[str, Lancamento], list[Lancamento]]:
    """Cada estorno (valor negativo) anula o crédito mais recente, anterior a ele, da mesma
    conta, com o mesmo valor e cuja descrição contém a descrição do estorno."""
    estornados: dict[str, Lancamento] = {}
    sem_origem: list[Lancamento] = []
    for estorno in sorted(estornos, key=lambda e: (e.conta, e.data, e.linha)):
        if estorno.valor is None or estorno.valor >= 0:
            continue  # estorno a crédito (ex.: devolução de tarifa) não anula recebimento
        termos = set(tokens(estorno.descricao, regras.prefixos_estorno))
        candidatos = [
            c for c in creditos
            if c.conta == estorno.conta
            and c.chave not in estornados
            and c.valor == -estorno.valor
            and (c.data, c.linha) < (estorno.data, estorno.linha)
            and termos <= set(tokens(c.descricao))
        ]
        if candidatos:
            original = max(candidatos, key=lambda c: (c.data, c.linha))
            estornados[original.chave] = estorno
        else:
            sem_origem.append(estorno)
    return estornados, sem_origem


def preparar(
    lancamentos: list[Lancamento],
    registros: list[RegistroCRM],
    regras: Regras,
    ordem_contas: dict[str, int],
) -> EntradaPreparada:
    ordenados = sorted(lancamentos, key=lambda l: (ordem_contas.get(l.conta, len(ordem_contas)), l.conta, l.linha))
    creditos = [l for l in ordenados if eh_credito(l, regras)]
    estornos = [l for l in ordenados if eh_estorno(l, regras)]
    estornados, sem_origem = parear_estornos(creditos, estornos, regras)

    registros_ordenados = sorted(registros, key=lambda r: r.id)
    return EntradaPreparada(
        creditos=tuple(creditos),
        estornados=estornados,
        estornos_sem_origem=tuple(sem_origem),
        crm_validos=tuple(r for r in registros_ordenados if not eh_repasse(r, regras)),
        crm_descartados=tuple(r for r in registros_ordenados if eh_repasse(r, regras)),
    )
