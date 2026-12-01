"""Regras de negócio puras (sem estado), uma função por regra do enunciado."""
from __future__ import annotations

from decimal import Decimal

from conciliacao.config import Regras
from conciliacao.modelo import Evidencia, ForcaEvidencia, Lancamento, RegistroCRM
from conciliacao.normalizacao import ExtratorOportunidade, comparar_nome, normalizar, numeros, tokens


# Regra 1 ---------------------------------------------------------------------------

def eh_estorno(lanc: Lancamento, regras: Regras) -> bool:
    descricao = normalizar(lanc.descricao)
    return any(descricao.startswith(normalizar(p)) for p in regras.prefixos_estorno)


def eh_credito(lanc: Lancamento, regras: Regras) -> bool:
    """Só créditos entram: valor positivo, não é linha de saldo nem estorno."""
    return lanc.valor is not None and lanc.valor > 0 and not eh_estorno(lanc, regras)


# Regra 7 ---------------------------------------------------------------------------

def eh_repasse(registro: RegistroCRM, regras: Regras) -> bool:
    nome = set(tokens(registro.nome))
    return any(normalizar(p) in nome for p in regras.palavras_descarte_crm)


# Regra 2 ---------------------------------------------------------------------------

def mesma_moeda(credito: Lancamento, registro: RegistroCRM) -> bool:
    return credito.moeda == registro.moeda


def mesmo_mes(credito: Lancamento, registro: RegistroCRM) -> bool:
    return (credito.data.year, credito.data.month) == (registro.data.year, registro.data.month)


def dentro_tolerancia(valor_credito: Decimal, valor_crm: Decimal, regras: Regras) -> bool:
    """Diferença absoluta até a tolerância, calculada sobre o valor do CRM (fonte da verdade)."""
    return abs(valor_credito - valor_crm) <= valor_crm * regras.tolerancia


def diferenca_relativa(valor_credito: Decimal, valor_crm: Decimal) -> Decimal:
    return abs(valor_credito - valor_crm) / valor_crm


def compativel(credito: Lancamento, registro: RegistroCRM, regras: Regras) -> bool:
    return (
        mesma_moeda(credito, registro)
        and mesmo_mes(credito, registro)
        and dentro_tolerancia(credito.valor, registro.valor, regras)
    )


# Evidência (regra 4) ----------------------------------------------------------------

class AvaliadorEvidencia:
    def __init__(self, regras: Regras) -> None:
        self._regras = regras
        self._extrator = ExtratorOportunidade(regras.prefixos_oportunidade)

    def oportunidades_citadas(self, descricao: str) -> frozenset[str]:
        return self._extrator.extrair(descricao)

    def avaliar(self, credito: Lancamento, registro: RegistroCRM) -> Evidencia:
        citadas = self._extrator.extrair(credito.descricao)
        do_registro = numeros(registro.oportunidade)
        comuns = citadas & do_registro
        if comuns:
            return Evidencia(
                ForcaEvidencia.OPORTUNIDADE,
                f"oportunidade {', '.join(sorted(comuns))} citada no extrato",
            )
        if citadas:
            # O extrato aponta outra oportunidade: o nome sozinho não basta.
            return Evidencia(
                ForcaEvidencia.NENHUMA,
                f"extrato cita oportunidade {', '.join(sorted(citadas))}, "
                f"mas o registro é {registro.oportunidade}",
            )
        ignorar = self._regras.palavras_ignoradas_nome
        forca = comparar_nome(tokens(registro.pagador, ignorar), tokens(credito.descricao, ignorar))
        if forca is ForcaEvidencia.NOME_EXATO:
            return Evidencia(forca, f"nome do pagador {registro.pagador} confere")
        if forca is ForcaEvidencia.NOME_ABREVIADO:
            return Evidencia(forca, f"nome do pagador {registro.pagador} confere por abreviação")
        return Evidencia(ForcaEvidencia.NENHUMA, "extrato sem oportunidade nem nome do pagador")
