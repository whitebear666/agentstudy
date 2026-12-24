PYTHON ?= python3

.PHONY: stats eval
stats:
	$(PYTHON) scripts/stats.py

eval:
	$(PYTHON) -m eval.run_eval
