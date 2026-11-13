.PHONY: install test serve
install:
	pip install -e ".[dev]"
test:
	pytest
serve:
	uvicorn authz_rag.api:dev_app --factory --reload
