.PHONY: install test serve golden
install:
	pip install -e ".[dev]"
test:
	pytest
serve:
	uvicorn authz_rag.api:dev_app --factory --reload
golden:
	python -m authz_rag.golden --golden eval/golden_v0.jsonl --out results/golden_v0_baseline.json
