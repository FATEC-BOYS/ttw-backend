"""Linha de comando: lê os arquivos, concilia e grava os resultados."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from conciliacao import config as configuracao
from conciliacao import relatorios
from conciliacao.config import ErroConfiguracao
from conciliacao.motor import conciliar
from conciliacao.parsers import ErroLeitura, ler_crm, ler_extrato


def _extrato(valor: str) -> tuple[str, Path]:
    chave, separador, caminho = valor.partition("=")
    if not separador or not chave or not caminho:
        raise argparse.ArgumentTypeError("use o formato CONTA=CAMINHO (ex.: itau=dados/extrato.csv)")
    return chave.strip(), Path(caminho.strip())


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="conciliar", description="Pré-conciliação de recebimentos: extratos bancários x CRM."
    )
    parser.add_argument("--config", required=True, type=Path, help="arquivo TOML de configuração")
    parser.add_argument("--crm", required=True, type=Path, help="relatório de recebimentos do CRM")
    parser.add_argument(
        "--extrato", required=True, action="append", type=_extrato, metavar="CONTA=CAMINHO",
        help="extrato bancário; CONTA é a chave em [contas.*] da configuração (repita para cada conta)",
    )
    parser.add_argument("--saida", required=True, type=Path, help="pasta onde os resultados serão gravados")
    return parser


def executar(argumentos: list[str] | None = None) -> int:
    args = criar_parser().parse_args(argumentos)
    try:
        cfg = configuracao.carregar(args.config)
        lancamentos = []
        for chave, caminho in args.extrato:
            lancamentos += ler_extrato(caminho, cfg.conta(chave))
        registros = ler_crm(args.crm, cfg.crm)
    except (ErroConfiguracao, ErroLeitura) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2

    resultado = conciliar(lancamentos, registros, cfg)
    arquivos = relatorios.gravar(resultado, args.saida, cfg.saida)

    r = relatorios.resumo(resultado)
    c = r["por_classificacao"]
    print(f"{r['creditos']} créditos: {c['Sim']} Sim, {c['Parcial']} Parcial, {c['Não']} Não")
    for moeda, valores in r["valores_por_moeda"].items():
        print(f"  {moeda}: " + ", ".join(f"{k} {v}" for k, v in valores.items()))
    print(f"{r['crm_sem_recebimento']} registros do CRM sem recebimento, {r['alertas']} alertas")
    print("Arquivos gerados:")
    for arquivo in arquivos:
        print(f"  {arquivo}")
    return 0


def main() -> None:
    sys.exit(executar())
