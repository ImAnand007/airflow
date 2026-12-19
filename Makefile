# Freefall development shortcuts. Uses uv (https://docs.astral.sh/uv/).
.DEFAULT_GOAL := help

VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)
export FREEFALL_SETUP_URL ?= https://github.com/galfrevn/frx/releases/download/v$(VERSION)

.PHONY: help setup test doctor dry-run app bench clean ci lint swift-test site-check dmg-plan dmg

help: ## Show the available targets
	@awk 'BEGIN {FS = ":.*## "}; /^[a-zA-Z0-9_.-]+:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install the locked Python environment
	uv sync --locked

test: ## Run the Python test suite
	.venv/bin/python -m pytest -q

doctor: ## Check the local runtime setup
	.venv/bin/python -m runtime --doctor

dry-run: ## Simulate a command without acting
	.venv/bin/python -m runtime --dry-run --text "open notes"

app: ## Run the menu bar app from source
	.venv/bin/python -m desktop.application.menubar

bench: ## Run the text benchmark
	.venv/bin/python -m benchmark.run --text

clean: ## Remove Python caches
	find . -name "__pycache__" -type d -not -path "./.venv/*" -prune -exec rm -rf {} +
	rm -rf .pytest_cache

ci: lint test swift-test site-check ## Run all local checks

lint: ## Check workflows, shell scripts and Python bytecode
	actionlint
	shellcheck clients/macos/scripts/build-app.sh
	.venv/bin/python -m compileall -q runtime action desktop transcription benchmark tests tools

swift-test: ## Run the macOS client tests
	swift test --package-path clients/macos

site-check: ## Lint, typecheck and build the static site
	npm --prefix site run lint
	npm --prefix site run typecheck
	npm --prefix site run build

dmg-plan: ## Print the disk image build plan without signing
	env -u FREEFALL_SIGN_IDENTITY -u FREEFALL_NOTARY_PROFILE \
		.venv/bin/python tools/packaging/build_dmg.py --dry-run \
		--release "$(VERSION)"

dmg: ## Build the disk image with the configured signing options
	uv run --locked --group release python tools/packaging/build_dmg.py \
		--release "$(VERSION)"
