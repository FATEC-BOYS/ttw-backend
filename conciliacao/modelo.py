"""Modelo de domínio. Objetos imutáveis: cada fase do pipeline produz dados novos."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, IntEnum


class Classificacao(str, Enum):
    SIM = "Sim"
    PARCIAL = "Parcial"
    NAO = "Não"


class TipoAssociacao(str, Enum):
    UNICA = "única"
    SPLIT = "split"
    PARCELAMENTO = "parcelamento"
    ESTORNADO = "estornado"
    NENHUMA = "nenhuma"


class ForcaEvidencia(IntEnum):
    """Quanto o texto do extrato identifica o registro do CRM. Maior é mais forte."""

    NENHUMA = 0
    NOME_ABREVIADO = 1
    NOME_EXATO = 2
    OPORTUNIDADE = 3

    @property
    def forte(self) -> bool:
        return self >= ForcaEvidencia.NOME_ABREVIADO


class Severidade(str, Enum):
    ALTA = "alta"
    MEDIA = "média"
    INFO = "info"


@dataclass(frozen=True)
class Lancamento:
    """Uma linha de extrato bancário, já normalizada."""

    conta: str          # chave da conta na configuração (ex.: "itau")
    origem: str         # nome exibido (ex.: "Itaú")
    linha: int          # linha no arquivo de origem (cabeçalho = 1)
    data: date
    descricao: str
    valor: Decimal | None
    saldo: Decimal | None
    moeda: str
    tipo_informado: str | None = None

    @property
    def chave(self) -> str:
        return f"{self.conta}:{self.linha}"

    @property
    def referencia(self) -> str:
        return f"{self.origem} linha {self.linha}"


@dataclass(frozen=True)
class RegistroCRM:
    id: str
    nome: str
    oportunidade: str
    pagador: str
    data: date
    valor: Decimal
    moeda: str
    tipo_pagamento: str
    banco: str
    linha: int


@dataclass(frozen=True)
class Evidencia:
    forca: ForcaEvidencia
    detalhe: str


@dataclass(frozen=True)
class ResultadoCredito:
    credito: Lancamento
    classificacao: Classificacao
    tipo: TipoAssociacao
    ids_crm: tuple[str, ...]
    motivo: str


@dataclass(frozen=True)
class RegistroPendente:
    registro: RegistroCRM
    situacao: str
    observacao: str


@dataclass(frozen=True)
class Alerta:
    severidade: Severidade
    tipo: str
    referencias: tuple[str, ...]
    mensagem: str


@dataclass(frozen=True)
class ResultadoConciliacao:
    creditos: tuple[ResultadoCredito, ...]
    crm_pendentes: tuple[RegistroPendente, ...]
    alertas: tuple[Alerta, ...]
