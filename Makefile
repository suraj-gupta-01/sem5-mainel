.PHONY: install test serve golden golden-v1 injection staging fabric-up fabric-down
install:
	pip install -e ".[dev]"
test:
	pytest
serve:
	uvicorn authz_rag.api:dev_app --factory --reload
golden:
	python -m authz_rag.golden --golden eval/golden_v0.jsonl --out results/golden_v0_baseline.json
golden-v1:
	python -m authz_rag.golden --golden eval/golden_v1.jsonl --corpus prd+demo --out results/golden_v1_hybrid_hashing.json
injection:
	python -m authz_rag.injection_eval --out results/injection_v1.json
staging:
	docker compose --profile staging up -d --build
fabric-up:
	ledger/fabric/network.sh up
fabric-down:
	ledger/fabric/network.sh down
