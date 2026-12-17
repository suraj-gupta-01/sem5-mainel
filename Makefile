.PHONY: install test serve golden golden-v1 golden-v2 injection security eval eval-ci eval-groq staging fabric-up fabric-down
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
golden-v2:
	python -m authz_rag.golden --golden eval/golden_v2.jsonl --corpus prd+demo --out results/golden_v2_hybrid_hashing.json
security:
	python -m authz_rag.security_eval --out results/security.json
# L8.6: the whole study from one config file (seed, corpus snapshot and config hashes in manifest.json)
eval:
	python -m authz_rag.experiment --config eval/experiment.toml --out results/v1 --gates eval/gates.toml --release results/release/summary.json
# L8.4: what CI runs; exit 1 blocks the merge
eval-ci:
	python -m authz_rag.experiment --config eval/ci.toml --out results/ci --gates eval/gates.toml --release results/release/summary.json
# Real-model generation metrics; the key comes from a git-ignored file, never from the repo.
eval-groq:
	GROQ_API_KEY_FILE=deploy/secrets/groq_api_key python -m authz_rag.experiment --config eval/experiment_groq.toml --out results/v1_groq --gates eval/gates.toml
