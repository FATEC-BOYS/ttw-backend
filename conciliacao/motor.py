"""Orquestra o pipeline e aplica a classificação (regra 4) com o motivo de cada linha (regra 8).

Fases:
  1. pré-processamento (créditos, estornos, REPASSE)
  2. candidatos compatíveis (regra 2) com evidência
  3. resolução um-para-um global (regras 3 e 5)
  4. somas: split e parcelamento (regra 6), só sobre o que sobrou
  5. classificação e motivo
  6. diagnóstico dos "Não" e alertas
"""
from __future__ import annotations

from collections import defaultdict

from conciliacao.associacao import (
    Aresta,
    buscar_parcelamentos,
    buscar_splits,
    gerar_arestas,
    resolver_um_para_um,
)
from conciliacao.config import Configuracao
from conciliacao.diagnostico import Diagnosticador
from conciliacao.formatacao import Formatador
from conciliacao.integridade import verificar_saldos, verificar_tipos
from conciliacao.modelo import (
    Alerta,
    Classificacao,
    Lancamento,
    RegistroCRM,
    RegistroPendente,
    ResultadoConciliacao,
    ResultadoCredito,
    Severidade,
    TipoAssociacao,
)
from conciliacao.pre_processo import preparar
from conciliacao.regras import AvaliadorEvidencia


def conciliar(
    lancamentos: list[Lancamento], registros: list[RegistroCRM], config: Configuracao
) -> ResultadoConciliacao:
    return _Conciliacao(lancamentos, registros, config).executar()


class _Conciliacao:
    def __init__(self, lancamentos: list[Lancamento], registros: list[RegistroCRM], config: Configuracao) -> None:
        self.config = config
        self.regras = config.regras
        self.fmt = Formatador(config.saida)
        self.avaliador = AvaliadorEvidencia(config.regras)
        self.diag = Diagnosticador(config, self.avaliador, self.fmt)
        self.ordem_contas = {chave: i for i, chave in enumerate(config.contas)}
        self.lancamentos = lancamentos
        self.entrada = preparar(lancamentos, registros, config.regras, self.ordem_contas)
        self.alertas: list[Alerta] = []
        self.notas_crm: dict[str, list[str]] = defaultdict(list)

    # ------------------------------------------------------------------------------
    def executar(self) -> ResultadoConciliacao:
        e = self.entrada
        self._verificar_integridade()

        ativos = [c for c in e.creditos if c.chave not in e.estornados]
        arestas = gerar_arestas(ativos, list(e.crm_validos), self.regras, self.avaliador)
        unicas = resolver_um_para_um(arestas)

        usados = {a.registro.id for a in unicas.values()}
        livres_c = [c for c in ativos if c.chave not in unicas]
        livres_r = [r for r in e.crm_validos if r.id not in usados]
        splits = buscar_splits(livres_c, livres_r, self.regras, self.avaliador)

        com_split = {s.credito.chave for s in splits}
        usados |= {r.id for s in splits for r in s.registros}
        livres_c = [c for c in livres_c if c.chave not in com_split]
        livres_r = [r for r in livres_r if r.id not in usados]
        parcelamentos = buscar_parcelamentos(livres_c, livres_r, self.regras, self.avaliador)
        usados |= {p.registro.id for p in parcelamentos}

        # Quem consumiu cada registro (para explicar concorrência nos "Não").
        uso: dict[str, str] = {}
        for a in unicas.values():
            uso[a.registro.id] = f"crédito {a.credito.referencia} ({self.fmt.data(a.credito.data)})"
        for s in splits:
            for r in s.registros:
                uso[r.id] = f"split do crédito {s.credito.referencia}"
        for p in parcelamentos:
            uso[p.registro.id] = "parcelamento de " + " e ".join(c.referencia for c in p.creditos)

        conciliados = set(unicas) | com_split | {c.chave for p in parcelamentos for c in p.creditos}
        arestas_por_credito: dict[str, list[Aresta]] = defaultdict(list)
        arestas_por_registro: dict[str, list[Aresta]] = defaultdict(list)
        for a in arestas:
            arestas_por_credito[a.credito.chave].append(a)
            arestas_por_registro[a.registro.id].append(a)

        resultados: dict[str, ResultadoCredito] = {}
        for chave, aresta in unicas.items():
            resultados[chave] = self._classificar_unica(
                aresta, arestas_por_credito, arestas_por_registro, usados, conciliados
            )
        for split in splits:
            resultados[split.credito.chave] = self._resultado_split(split)
        for parcelamento in parcelamentos:
            for indice, credito in enumerate(parcelamento.creditos):
                resultados[credito.chave] = self._resultado_parcelamento(parcelamento, indice)
        for credito in e.creditos:
            if credito.chave in e.estornados:
                resultados[credito.chave] = self._resultado_estornado(credito)
            elif credito.chave not in resultados:
                resultados[credito.chave] = self._resultado_nao(credito, uso)

        self._alertas_gerais()
        pendentes = self._pendentes(usados)
        creditos = tuple(resultados[c.chave] for c in e.creditos)
        return ResultadoConciliacao(creditos, pendentes, tuple(self._ordenar_alertas()))

    # ------------------------------------------------------------------------------
    def _verificar_integridade(self) -> None:
        por_conta: dict[str, list[Lancamento]] = defaultdict(list)
        for lanc in self.lancamentos:
            por_conta[lanc.conta].append(lanc)
        for chave, itens in por_conta.items():
            self.alertas += verificar_saldos(itens, self.fmt.valor)
            self.alertas += verificar_tipos(itens, self.config.conta(chave))

    def _descrever_valor(self, credito: Lancamento, valor_crm) -> str:
        if credito.valor == valor_crm:
            return "valor exato"
        diferenca = credito.valor - valor_crm
        pct = self.fmt.percentual(abs(diferenca) / valor_crm)
        tol = f"{self.regras.tolerancia_percentual.normalize():f}%"
        return f"diferença de {self.fmt.valor(diferenca)} ({pct}), dentro da tolerância de {tol}"

    def _classificar_unica(self, aresta, arestas_por_credito, arestas_por_registro, usados, conciliados):
        credito, registro = aresta.credito, aresta.registro
        partes = [aresta.evidencia.detalhe, self._descrever_valor(credito, registro.valor)]
        problemas: list[str] = []

        # Outros registros compatíveis com este crédito que ninguém usou: concorrem.
        concorrentes = [
            a for a in arestas_por_credito[credito.chave]
            if a.registro.id != registro.id and a.registro.id not in usados
        ]
        empatados = [a for a in concorrentes if a.criterio == aresta.criterio]
        if empatados:
            ids = ", ".join(a.registro.id for a in empatados)
            problemas.append(
                f"empate com {ids} (mesma evidência, valor e data); {registro.id} escolhido pelo menor ID"
            )
            self.alertas.append(Alerta(
                Severidade.MEDIA, "EMPATE", (credito.referencia, registro.id, *[a.registro.id for a in empatados]),
                f"Crédito de {self.fmt.valor(credito.valor)} em {self.fmt.data(credito.data)} empata entre "
                f"{registro.id} e {ids}. Confirmar qual registro corresponde.",
            ))
            for a in empatados:
                self.notas_crm[a.registro.id].append(
                    f"empatou com {registro.id} no crédito {credito.referencia} e não foi escolhido"
                )
        outros = [a for a in concorrentes if a not in empatados]
        if outros:
            problemas.append(
                "outro registro compatível concorre: " + ", ".join(a.registro.id for a in outros)
            )

        # Outros créditos compatíveis com este registro que ficaram sem nada.
        disputa = [
            a for a in arestas_por_registro[registro.id]
            if a.credito.chave != credito.chave and a.credito.chave not in conciliados
        ]
        if disputa:
            problemas.append(
                "registro também compatível com " + ", ".join(a.credito.referencia for a in disputa)
            )

        if not aresta.evidencia.forca.forte:
            problemas.append("evidência fraca")

        if aresta.diferenca:
            self.alertas.append(Alerta(
                Severidade.INFO, "DIFERENCA_TOLERADA", (credito.referencia, registro.id),
                f"{registro.id}: recebido {self.fmt.valor(credito.valor)} contra "
                f"{self.fmt.valor(registro.valor)} no CRM (provável tarifa bancária).",
            ))

        classificacao = Classificacao.PARCIAL if problemas else Classificacao.SIM
        return ResultadoCredito(
            credito, classificacao, TipoAssociacao.UNICA, (registro.id,), "; ".join(partes + problemas)
        )

    def _resultado_split(self, split) -> ResultadoCredito:
        r1, r2 = split.registros
        soma = r1.valor + r2.valor
        motivo = (
            f"split: soma de {r1.id} ({self.fmt.valor(r1.valor)}) + {r2.id} ({self.fmt.valor(r2.valor)}) "
            f"= {self.fmt.valor(soma)}, mesmo cliente ({r1.pagador}); {split.evidencia.detalhe}; "
            f"{self._descrever_valor(split.credito, soma)}"
        )
        return ResultadoCredito(
            split.credito, Classificacao.PARCIAL, TipoAssociacao.SPLIT, (r1.id, r2.id), motivo
        )

    def _resultado_parcelamento(self, parcelamento, indice: int) -> ResultadoCredito:
        credito = parcelamento.creditos[indice]
        outro = parcelamento.creditos[1 - indice]
        registro = parcelamento.registro
        motivo = (
            f"parcelamento {indice + 1}/2: com o crédito de {self.fmt.data(outro.data)} "
            f"({self.fmt.valor(outro.valor)}) soma {self.fmt.valor(credito.valor + outro.valor)}, "
            f"que corresponde a {registro.id} ({self.fmt.valor(registro.valor)}); "
            f"{parcelamento.evidencias[indice].detalhe}"
        )
        return ResultadoCredito(
            credito, Classificacao.PARCIAL, TipoAssociacao.PARCELAMENTO, (registro.id,), motivo
        )

    def _resultado_estornado(self, credito: Lancamento) -> ResultadoCredito:
        estorno = self.entrada.estornados[credito.chave]
        self.alertas.append(Alerta(
            Severidade.MEDIA, "ESTORNO", (credito.referencia, estorno.referencia),
            f"Crédito de {self.fmt.valor(credito.valor)} em {self.fmt.data(credito.data)} foi estornado em "
            f"{self.fmt.data(estorno.data)} e não conta como recebimento.",
        ))
        motivo = (
            f"crédito estornado em {self.fmt.data(estorno.data)} ({estorno.referencia}); "
            "não é recebimento efetivo"
        )
        return ResultadoCredito(credito, Classificacao.NAO, TipoAssociacao.ESTORNADO, (), motivo)

    def _resultado_nao(self, credito: Lancamento, uso: dict[str, str]) -> ResultadoCredito:
        d = self.diag.explicar_nao(credito, self.entrada.crm_validos, self.entrada.crm_descartados, uso)
        self.alertas += d.alertas
        for id_registro, notas in d.notas_crm.items():
            self.notas_crm[id_registro] += notas
        return ResultadoCredito(
            credito, Classificacao.NAO, TipoAssociacao.NENHUMA, (), "; ".join(d.motivos)
        )

    def _alertas_gerais(self) -> None:
        e = self.entrada
        meses = {(c.data.year, c.data.month) for c in e.creditos}
        alertas, notas = self.diag.alertas_crm(e.crm_validos, self.config, meses)
        self.alertas += alertas
        for id_registro, itens in notas.items():
            self.notas_crm[id_registro] += itens
        self.alertas += self.diag.alertas_extrato(e.creditos)
        for estorno in e.estornos_sem_origem:
            self.alertas.append(Alerta(
                Severidade.ALTA, "ESTORNO_SEM_ORIGEM", (estorno.referencia,),
                f"Estorno de {self.fmt.valor(estorno.valor)} em {self.fmt.data(estorno.data)} "
                "sem crédito correspondente no extrato.",
            ))

    def _pendentes(self, usados: set[str]) -> tuple[RegistroPendente, ...]:
        pendentes = []
        for r in self.entrada.crm_validos:
            if r.id in usados:
                continue
            notas = self.notas_crm.get(r.id) or ["nenhum crédito correspondente nos extratos"]
            pendentes.append(RegistroPendente(r, "sem recebimento", "; ".join(notas)))
        for r in self.entrada.crm_descartados:
            notas = ["não é recebimento de cliente (regra 7)", *self.notas_crm.get(r.id, [])]
            pendentes.append(RegistroPendente(r, "descartado (REPASSE)", "; ".join(notas)))
        return tuple(sorted(pendentes, key=lambda p: p.registro.id))

    def _ordenar_alertas(self) -> list[Alerta]:
        peso = {Severidade.ALTA: 0, Severidade.MEDIA: 1, Severidade.INFO: 2}
        unicos = list(dict.fromkeys(self.alertas))
        return sorted(unicos, key=lambda a: (peso[a.severidade], a.tipo, a.referencias))
