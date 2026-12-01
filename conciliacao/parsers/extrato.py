"""Parser genérico de extrato bancário: o layout de cada banco vem da configuração."""
from __future__ import annotations

from conciliacao.config import LayoutConta
from conciliacao.modelo import Lancamento
from conciliacao.parsers.comum import ErroLeitura, Fonte, converter_data, converter_valor, ler_linhas


def ler_extrato(fonte: Fonte, layout: LayoutConta, nome: str | None = None) -> list[Lancamento]:
    rotulo = nome or (str(fonte) if not isinstance(fonte, bytes) else f"extrato {layout.origem}")
    colunas = [layout.coluna_data, layout.coluna_descricao, layout.coluna_valor]
    colunas += [c for c in (layout.coluna_saldo, layout.coluna_tipo) if c]

    lancamentos: list[Lancamento] = []
    for numero, linha in ler_linhas(fonte, layout.delimitador, layout.encoding, colunas, rotulo):
        try:
            lancamentos.append(
                Lancamento(
                    conta=layout.chave,
                    origem=layout.origem,
                    linha=numero,
                    data=converter_data(linha[layout.coluna_data], layout.formato_data),
                    descricao=linha[layout.coluna_descricao],
                    valor=converter_valor(linha[layout.coluna_valor], layout.numero),
                    saldo=(
                        converter_valor(linha[layout.coluna_saldo], layout.numero)
                        if layout.coluna_saldo else None
                    ),
                    moeda=layout.moeda,
                    tipo_informado=linha[layout.coluna_tipo] if layout.coluna_tipo else None,
                )
            )
        except ValueError as erro:
            raise ErroLeitura(rotulo, numero, str(erro)) from None
    return lancamentos
