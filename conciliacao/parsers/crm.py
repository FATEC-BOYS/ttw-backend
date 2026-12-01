"""Parser do relatório de recebimentos do CRM."""
from __future__ import annotations

from conciliacao.config import LayoutCRM
from conciliacao.modelo import RegistroCRM
from conciliacao.parsers.comum import ErroLeitura, Fonte, converter_data, converter_valor, ler_linhas


def ler_crm(fonte: Fonte, layout: LayoutCRM, nome: str | None = None) -> list[RegistroCRM]:
    rotulo = nome or (str(fonte) if not isinstance(fonte, bytes) else "relatório do CRM")
    colunas = [
        layout.coluna_id, layout.coluna_nome, layout.coluna_oportunidade, layout.coluna_pagador,
        layout.coluna_data, layout.coluna_valor, layout.coluna_moeda,
        layout.coluna_tipo_pagamento, layout.coluna_banco,
    ]
    registros: list[RegistroCRM] = []
    vistos: dict[str, int] = {}
    for numero, linha in ler_linhas(fonte, layout.delimitador, layout.encoding, colunas, rotulo):
        try:
            id_registro = linha[layout.coluna_id]
            if not id_registro:
                raise ValueError("ID do registro vazio")
            if id_registro in vistos:
                raise ValueError(f"ID '{id_registro}' repetido (já usado na linha {vistos[id_registro]})")
            vistos[id_registro] = numero
            valor = converter_valor(linha[layout.coluna_valor], layout.numero)
            if valor is None:
                raise ValueError("valor recebido vazio")
            moeda = linha[layout.coluna_moeda].upper()
            if not moeda:
                raise ValueError("moeda vazia")
            registros.append(
                RegistroCRM(
                    id=id_registro,
                    nome=linha[layout.coluna_nome],
                    oportunidade=linha[layout.coluna_oportunidade],
                    pagador=linha[layout.coluna_pagador],
                    data=converter_data(linha[layout.coluna_data], layout.formato_data),
                    valor=valor,
                    moeda=moeda,
                    tipo_pagamento=linha[layout.coluna_tipo_pagamento],
                    banco=linha[layout.coluna_banco],
                    linha=numero,
                )
            )
        except ValueError as erro:
            raise ErroLeitura(rotulo, numero, str(erro)) from None
    return registros
