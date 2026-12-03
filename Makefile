# Self-Healing AI GitOps Platform - local developer entrypoints.
# Run `make help` for the full list. CI runs the same underlying commands.

SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

APP_DIR := app
AGENT_DIR := ai-agent
APP_PY := $(APP_DIR)/.venv/bin/python
AGENT_PY := $(AGENT_DIR)/.venv/bin/python

HELM ?= helm
KUBECONFORM ?= kubeconform
KYVERNO ?= kyverno
TRIVY ?= trivy
HADOLINT ?= hadolint
GITLEAKS ?= gitleaks
CHECKOV ?= checkov

.PHONY: help setup-dev lint fmt typecheck test test-app test-agent \
	manifests render policy-test security check validate scenario diagnostics clean

help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup-dev: ## Create both virtualenvs and install pinned dev dependencies
	python3 -m venv $(APP_DIR)/.venv
	$(APP_DIR)/.venv/bin/pip install --upgrade pip
	$(APP_DIR)/.venv/bin/pip install -r $(APP_DIR)/requirements.txt -r $(APP_DIR)/requirements-dev.txt
	python3 -m venv $(AGENT_DIR)/.venv
	$(AGENT_DIR)/.venv/bin/pip install --upgrade pip
	$(AGENT_DIR)/.venv/bin/pip install -r $(AGENT_DIR)/requirements.txt -r $(AGENT_DIR)/requirements-dev.txt

lint: ## Ruff lint both services
	cd $(APP_DIR) && .venv/bin/python -m ruff check .
	cd $(AGENT_DIR) && .venv/bin/python -m ruff check .

fmt: ## Auto-fix lint findings (review the diff)
	cd $(APP_DIR) && .venv/bin/python -m ruff check --fix .
	cd $(AGENT_DIR) && .venv/bin/python -m ruff check --fix .

typecheck: ## Strict mypy for both services
	cd $(APP_DIR) && .venv/bin/python -m mypy src
	cd $(AGENT_DIR) && .venv/bin/python -m mypy src

test: test-app test-agent ## Run both test suites

test-app: ## App tests with coverage
	cd $(APP_DIR) && .venv/bin/python -m pytest --cov=src --cov-report=term-missing --cov-fail-under=80

test-agent: ## Agent tests with coverage
	cd $(AGENT_DIR) && .venv/bin/python -m pytest --cov=src --cov-report=term-missing --cov-fail-under=70

render: ## Render both charts into ./rendered (gitignored)
	mkdir -p rendered
	$(HELM) template demo-app helm/application \
		-f gitops/environments/production/app-values.yaml --namespace demo-app > rendered/app.yaml
	$(HELM) template ai-agent helm/ai-agent \
		-f gitops/environments/production/agent-values.yaml --namespace ai-agent > rendered/agent.yaml

manifests: render ## Helm lint, render, and kubeconform validation
	$(HELM) lint helm/application
	$(HELM) lint helm/ai-agent
	$(KUBECONFORM) -strict -summary -ignore-missing-schemas -kubernetes-version 1.31.0 \
		rendered/app.yaml rendered/agent.yaml
	$(KUBECONFORM) -strict -summary -ignore-missing-schemas -kubernetes-version 1.31.0 \
		kubernetes/namespaces/namespaces.yaml kubernetes/policies/*.yaml monitoring/manifests/*.yaml

policy-test: ## Run Kyverno policy unit tests
	$(KYVERNO) test security/kyverno/tests --detailed-results

security: ## Trivy, hadolint, gitleaks, and Checkov (when installed)
	$(TRIVY) config --config security/trivy/trivy.yaml --quiet .
	$(TRIVY) fs --config security/trivy/trivy.yaml --scanners secret --quiet .
	@if command -v $(HADOLINT) >/dev/null 2>&1; then \
		$(HADOLINT) app/Dockerfile ai-agent/Dockerfile; \
	else echo "skip: hadolint not installed"; fi
	@if command -v $(GITLEAKS) >/dev/null 2>&1; then \
		$(GITLEAKS) dir . --config .gitleaks.toml --redact; \
	else echo "skip: gitleaks not installed"; fi
	@if command -v $(CHECKOV) >/dev/null 2>&1; then \
		$(CHECKOV) --config-file security/checkov/.checkov.yaml; \
	else echo "skip: checkov not installed"; fi

check: lint typecheck test manifests policy-test security ## Every local gate

validate: ## Read-only live cluster validation (needs KUBECONFIG)
	./scripts/validation/validate-platform.sh

scenario: ## Inject a demo fault: make scenario FAULT=readiness_fail
	@test -n "$(FAULT)" || { echo "usage: make scenario FAULT=<mode>"; exit 1; }
	./scripts/diagnostics/inject-fault.sh --fault "$(FAULT)"

diagnostics: ## Collect a redacted incident bundle
	./scripts/diagnostics/collect-diagnostics.sh

clean: ## Remove local caches and rendered output
	rm -rf rendered
	find $(APP_DIR) $(AGENT_DIR) -name '__pycache__' -type d -prune -exec rm -rf {} +
	rm -rf $(APP_DIR)/.pytest_cache $(AGENT_DIR)/.pytest_cache
	rm -rf $(APP_DIR)/.mypy_cache $(AGENT_DIR)/.mypy_cache
	rm -rf $(APP_DIR)/.ruff_cache $(AGENT_DIR)/.ruff_cache
	rm -f $(APP_DIR)/.coverage $(AGENT_DIR)/.coverage
