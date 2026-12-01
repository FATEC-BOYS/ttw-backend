"""Fases 2 a 4: candidatos, resolução um-para-um global e somas (split/parcelamento).

A resolução é global: todas as associações possíveis (arestas) são ordenadas por um
critério explícito e atribuídas da mais forte para a mais fraca. Assim a ordem das
linhas nos arquivos nunca muda o resultado.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from conciliacao.config import Regras
from conciliacao.modelo import Evidencia, Lancamento, RegistroCRM
from conciliacao.normalizacao import normalizar
from conciliacao.regras import AvaliadorEvidencia, compativel, dentro_tolerancia, mesma_moeda, mesmo_mes


@dataclass(frozen=True)
class Aresta:
    credito: Lancamento
    registro: RegistroCRM
    evidencia: Evidencia

    @property
    def diferenca(self) -> Decimal:
        return abs(self.credito.valor - self.registro.valor)

    @property
    def distancia_dias(self) -> int:
        return abs((self.credito.data - self.registro.data).days)

    @property
    def criterio(self) -> tuple:
        """Critério de desempate (regra 3): evidência > diferença de valor > distância de data."""
        return (-self.evidencia.forca, self.diferenca, self.distancia_dias)

    @property
    def ordem(self) -> tuple:
        # Último recurso, só para determinismo: menor ID do CRM, depois linha do extrato.
        return (*self.criterio, self.registro.id, self.credito.chave)


@dataclass(frozen=True)
class Split:
    """Um crédito = soma de dois registros do mesmo cliente."""

    credito: Lancamento
    registros: tuple[RegistroCRM, RegistroCRM]
    evidencia: Evidencia


@dataclass(frozen=True)
class Parcelamento:
    """Um registro = soma de dois créditos."""

    registro: RegistroCRM
    creditos: tuple[Lancamento, Lancamento]
    evidencias: tuple[Evidencia, Evidencia]


def gerar_arestas(
    creditos: list[Lancamento], registros: list[RegistroCRM], regras: Regras, avaliador: AvaliadorEvidencia
) -> list[Aresta]:
    return [
        Aresta(c, r, avaliador.avaliar(c, r))
        for c in creditos
        for r in registros
        if compativel(c, r, regras)
    ]


def resolver_um_para_um(arestas: list[Aresta]) -> dict[str, Aresta]:
    """Regra 5: cada crédito e cada registro são usados no máximo uma vez."""
    escolhidas: dict[str, Aresta] = {}
    registros_usados: set[str] = set()
    for aresta in sorted(arestas, key=lambda a: a.ordem):
        if aresta.credito.chave in escolhidas or aresta.registro.id in registros_usados:
            continue
        escolhidas[aresta.credito.chave] = aresta
        registros_usados.add(aresta.registro.id)
    return escolhidas


def buscar_splits(
    creditos: list[Lancamento], registros: list[RegistroCRM], regras: Regras, avaliador: AvaliadorEvidencia
) -> list[Split]:
    """Pares de registros do mesmo pagador cuja soma corresponde a um crédito."""
    opcoes: list[tuple[tuple, Split]] = []
    for credito in creditos:
        mesmos_mes_moeda = [r for r in registros if mesma_moeda(credito, r) and mesmo_mes(credito, r)]
        for r1, r2 in combinations(mesmos_mes_moeda, 2):
            if normalizar(r1.pagador) != normalizar(r2.pagador):
                continue
            soma = r1.valor + r2.valor
            if not dentro_tolerancia(credito.valor, soma, regras):
                continue
            evidencia = max(
                (avaliador.avaliar(credito, r1), avaliador.avaliar(credito, r2)), key=lambda e: e.forca
            )
            chave = (-evidencia.forca, abs(credito.valor - soma), r1.id, r2.id, credito.chave)
            opcoes.append((chave, Split(credito, (r1, r2), evidencia)))

    escolhidos: list[Split] = []
    creditos_usados: set[str] = set()
    registros_usados: set[str] = set()
    for _, split in sorted(opcoes, key=lambda o: o[0]):
        ids = {r.id for r in split.registros}
        if split.credito.chave in creditos_usados or ids & registros_usados:
            continue
        escolhidos.append(split)
        creditos_usados.add(split.credito.chave)
        registros_usados |= ids
    return escolhidos


def buscar_parcelamentos(
    creditos: list[Lancamento], registros: list[RegistroCRM], regras: Regras, avaliador: AvaliadorEvidencia
) -> list[Parcelamento]:
    """Pares de créditos do mesmo mês e moeda cuja soma corresponde a um registro.

    Exige evidência forte (oportunidade ou nome) em ambos os créditos: sem isso, dois
    depósitos quaisquer poderiam somar o valor de um registro por coincidência.
    """
    opcoes: list[tuple[tuple, Parcelamento]] = []
    for registro in registros:
        candidatos = [c for c in creditos if mesma_moeda(c, registro) and mesmo_mes(c, registro)]
        for c1, c2 in combinations(candidatos, 2):
            soma = c1.valor + c2.valor
            if not dentro_tolerancia(soma, registro.valor, regras):
                continue
            e1, e2 = avaliador.avaliar(c1, registro), avaliador.avaliar(c2, registro)
            if not (e1.forca.forte and e2.forca.forte):
                continue
            chave = (-min(e1.forca, e2.forca), abs(soma - registro.valor), registro.id, c1.chave, c2.chave)
            opcoes.append((chave, Parcelamento(registro, (c1, c2), (e1, e2))))

    escolhidos: list[Parcelamento] = []
    creditos_usados: set[str] = set()
    registros_usados: set[str] = set()
    for _, parcelamento in sorted(opcoes, key=lambda o: o[0]):
        chaves = {c.chave for c in parcelamento.creditos}
        if parcelamento.registro.id in registros_usados or chaves & creditos_usados:
            continue
        escolhidos.append(parcelamento)
        registros_usados.add(parcelamento.registro.id)
        creditos_usados |= chaves
    return escolhidos
