PYTHON ?= python3

.PHONY: conciliar testes api

conciliar:
	$(PYTHON) -m conciliacao \
		--config config/padrao.toml \
		--crm dados/crm_financeiros_zoho.csv \
		--extrato itau=dados/extrato_itau_out2026.csv \
		--extrato chase=dados/extrato_chase_oct2026.csv \
		--saida saida

testes:
	$(PYTHON) -m pytest -q

api:
	$(PYTHON) -m uvicorn servidor.app:app --reload --port 8000
