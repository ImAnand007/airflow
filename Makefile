# Freefall development shortcuts. Uses uv (https://docs.astral.sh/uv/).
.DEFAULT_GOAL := help

VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)
export FREEFALL_SETUP_URL ?= https://github.com/galfrevn/airflow/releases/download/v$(VERSION)

.PHONY: help setup demo test doctor dry-run app app-plan dev-app bench bench-learn stress clean ci lint swift-test site-check dmg-plan dmg offline-dmg-plan offline-dmg verify-offline-dmg


help: ## Show the available targets
	@awk 'BEGIN {FS = ":.*## "}; /^[a-zA-Z0-9_.-]+:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install the locked Python environment
	uv sync --locked

demo: ## Run the offline demo with fake browser and desktop routes
	.venv/bin/python -m tools.checks.demo --lang en "open Notes"

test: ## Run the Python test suite
	.venv/bin/python -m pytest -q

doctor: ## Check the local runtime setup
	.venv/bin/python -m runtime --doctor

dry-run: ## Plan one command without acting (needs Accessibility and a brain)
	.venv/bin/python -m runtime --dry-run --text "open notes"

app: ## Run the menu bar app from source
	.venv/bin/python -m desktop.application.menubar

app-plan: ## Print the native Swift dev app plan without building or launching
	python3 tools/checks/dev_launch.py --dry-run

dev-app: ## Build and launch the native Swift dev app against the checkout core
	python3 tools/checks/dev_launch.py

bench: ## Run the text benchmark
	.venv/bin/python -m benchmark.run --text

bench-learn: ## Compare tasks with and without learning, offline
	.venv/bin/python -m benchmark.learning

stress: ## Run the offline stress check
	.venv/bin/python -m tools.checks.stress

clean: ## Remove Python caches
	find . -name "__pycache__" -type d -not -path "./.venv/*" -prune -exec rm -rf {} +
	rm -rf .pytest_cache

ci: lint test swift-test site-check ## Run all local checks

lint: ## Check workflows, shell scripts, Python bytecode and source sizes
	actionlint
	shellcheck clients/macos/scripts/build-app.sh
	.venv/bin/python -m compileall -q runtime action desktop transcription benchmark tests tools training media/onboarding/build.py
	python3 tools/checks/sizes.py

swift-test: ## Run the macOS client tests
	swift test --package-path clients/macos

site-check: ## Lint, generate types, typecheck and build the static site
	npm --prefix site run lint
	cd site && ./node_modules/.bin/next typegen
	npm --prefix site run typecheck
	npm --prefix site run build

dmg-plan: ## Print the disk image build plan without signing
	env -u FREEFALL_SIGN_IDENTITY -u FREEFALL_NOTARY_PROFILE \
		.venv/bin/python tools/packaging/build_dmg.py --dry-run \
		--release "$(VERSION)"

dmg: ## Build the disk image with the configured signing options
	uv run --locked --group release python tools/packaging/build_dmg.py \
		--release "$(VERSION)"

offline-dmg-plan: ## Print the offline disk image build plan without building or signing
	@test -n "$$PAYLOAD" || { echo "PAYLOAD is required: export PAYLOAD=/path/to/payload" >&2; exit 1; }
	.venv/bin/python tools/packaging/build_offline.py --payload "$$PAYLOAD" --release "$(VERSION)" --dry-run

offline-dmg: ## Build the offline disk image from a local payload folder
	@test -n "$$PAYLOAD" || { echo "PAYLOAD is required: export PAYLOAD=/path/to/payload" >&2; exit 1; }
	uv run --locked --group release python tools/packaging/build_offline.py \
		--payload "$$PAYLOAD" --release "$(VERSION)"

verify-offline-dmg: ## Smoke-test a local offline disk image safely
	python3 tools/checks/verify_offline_dmg.py
