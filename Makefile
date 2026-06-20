.PHONY: install test mcp ingest index corpus help

ROOT := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))

install:
	pip install -e "$(ROOT)"

test:
	python -m pytest tests/ -v

test-cov:
	python -m pytest tests/ --cov=normattiva --cov-report=term-missing -v

mcp:
	python -m normattiva.mcp.server --transport streamable-http --host 0.0.0.0 --port 8000

ingest:
	python -m normattiva.ingestion.pipeline $(ARGS)

index:
	python -m normattiva.ingestion.build_search_index $(ARGS)

corpus:
	python -m normattiva.ingestion.complete_corpus $(ARGS)

help:
	@echo "Targets: install, test, mcp, ingest, index, corpus"
	@echo "  make ingest ARGS='--collection Codici --limit 50'"
	@echo "  make index ARGS='--collection Codici'"