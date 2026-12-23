PYTHON ?= python3

.PHONY: stats
stats:
	$(PYTHON) scripts/stats.py
