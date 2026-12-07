# Workshop helpers. `final` = the finished app in santa_line/, `build` = the scaffold in build/.
.PHONY: run restart run-build test test-build

run:            ## run the finished app
	uv run santa-line

restart:        ## same as run; the app frees its port on start, so this replaces a running copy
	uv run santa-line

run-build:      ## run your workshop build
	PYTHONPATH=build uv run santa-line

test:           ## test the finished app
	uv run pytest -q

test-build:     ## test your workshop build; S=3 checks RUNBOOK section 3, L=2 checks live code 2 (5.6.2)
	PYTHONPATH=build uv run pytest -q $(if $(S),-m section$(S),)$(if $(L),-m live$(L),)

.PHONY: docs check-docs
.PHONY: provision-cluster check-llm test-atlas check-storage-solutions check-live-code
check-storage-solutions: ## instructor check: validate section 5 model answers in the scaffold
	PYTHONPATH=build uv run python scripts/check_storage_solutions.py

check-live-code: ## instructor check: uncomment the four live-code blocks in a temp copy of build/ and run their tests
	uv run python scripts/check_live_code.py

provision-cluster: ## one ephemeral cluster; secrets go to .secrets/, never stdout
	uv run python scripts/provision_ephemeral_cluster.py $(ARGS)

check-llm:      ## live Responses compatibility check (uses .env; incurs model usage)
	uv run python scripts/check_llm.py

test-atlas:     ## strict live check; automatically provision/reuse the workshop cluster
	uv run pytest -q -m atlas --run-atlas

docs:           ## regenerate the status-page section in README/RUNBOOK and docs/status-page.html from docs/status-page.md
	python3 scripts/sync_docs.py

check-docs:     ## fail if README, RUNBOOK and the HTML page disagree
	python3 scripts/sync_docs.py --check
