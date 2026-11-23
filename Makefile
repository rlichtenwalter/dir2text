.DEFAULT_GOAL := help

# pre-commit is a developer tool installed outside the project, not a project
# dependency; this variable is its only pin (Renovate deps-preset regex manager
# owns it). CI and make targets run it ephemerally via uvx; `hooks-install`
# installs it persistently.
PRE_COMMIT_VERSION := 4.7.0

# Operator-supplied variables reach recipes through the environment, read only
# as "$$TAG" and "$$CONFIRM" (shell syntax): a Make-expanded value carrying a quote or $() would
# run as shell (skills/makefile-deploy-contract, "Operator-supplied variables").
export TAG CONFIRM

.PHONY: help install hooks-install check-commit check-push format format-check lint typecheck security deps test check build publish clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies
	uv sync --group dev --extra all

hooks-install: ## Install pre-commit hooks (pinned version)
	@# TRAP: `pre-commit install` embeds the installing interpreter's path in
	@# .git/hooks, and a uvx cache environment can be pruned, so hooks
	@# installed from uvx break later. Install the tool persistently with
	@# `uv tool install` first and run the hooks from that, never from uvx.
	uv tool install pre-commit==$(PRE_COMMIT_VERSION)
	pre-commit install --install-hooks
	pre-commit install --hook-type pre-push

check-commit: ## Run commit-stage hooks on all files (matches CI quality job)
	uvx pre-commit@$(PRE_COMMIT_VERSION) run --all-files --hook-stage pre-commit

check-push: ## Run push-stage hooks on all files (matches CI quality job)
	uvx pre-commit@$(PRE_COMMIT_VERSION) run --all-files --hook-stage pre-push

format: ## Format code
	uv run ruff check --fix src tests
	uv run ruff format src tests

format-check: ## Check formatting without mutating the working tree
	uv run ruff format --check src tests

lint: ## Run linter
	uv run ruff check src tests

typecheck: ## Run type checker
	uv run pyright src

security: ## Run security scan with bandit
	uv run bandit -c pyproject.toml -r src/

deps: ## Check dependency hygiene with deptry
	uv run deptry .

test: ## Run tests
	uv run pytest

check: format-check lint typecheck security deps test ## Run all checks

build: ## Build sdist and wheel into dist/
	rm -rf dist/
	uv build

publish: ## Publish version TAG to PyPI (TAG=X.Y.Z CONFIRM=yes required)
	@test -n "$$TAG" || { \
	  echo "ERROR: TAG=X.Y.Z required. Usage: make publish TAG=X.Y.Z CONFIRM=yes"; \
	  exit 1; \
	}
	@test "$$CONFIRM" = "yes" || { \
	  echo "ERROR: CONFIRM=yes required. Usage: make publish TAG=X.Y.Z CONFIRM=yes"; \
	  exit 1; \
	}
	@case "$$TAG" in ''|*[!0-9.]*|.*|*.|*..*) echo "ERROR: TAG must be X.Y.Z"; exit 1;; esac; \
	printf '%s\n' "$$TAG" | grep -Eqx '(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}' || { echo "ERROR: TAG must be X.Y.Z"; exit 1; }
	@test -f "$(HOME)/.pypirc" || { \
	  echo "ERROR: ~/.pypirc not found — cannot read PyPI token"; \
	  exit 1; \
	}
	@git rev-parse "v$$TAG" >/dev/null 2>&1 || { \
	  echo "ERROR: git tag v$$TAG not found"; \
	  exit 1; \
	}
	@# Clean up any leftovers from a prior failed run
	@git worktree remove --force .publish-worktree 2>/dev/null || true
	@git worktree prune
	@rm -rf dist/ .publish-worktree
	@# Build the tagged version in an isolated worktree so the current
	@# checkout is untouched. Belt and suspenders: re-verify the
	@# pyproject.toml version at the tag and the built wheel version
	@# both match TAG before we call uv publish.
	@set -e; \
	git worktree add --detach .publish-worktree "v$$TAG"; \
	trap 'git worktree remove --force .publish-worktree 2>/dev/null; git worktree prune' EXIT; \
	tag_version=$$(grep '^version = ' .publish-worktree/pyproject.toml | head -1 | sed 's/.*"\(.*\)".*/\1/'); \
	if [ "$$tag_version" != "$$TAG" ]; then \
	  echo "ERROR: pyproject.toml at v$$TAG declares version=$$tag_version, expected $$TAG"; \
	  exit 1; \
	fi; \
	(cd .publish-worktree && uv build --out-dir ../dist); \
	if ! ls dist/dir2text-$$TAG-*.whl >/dev/null 2>&1 || ! ls dist/dir2text-$$TAG.tar.gz >/dev/null 2>&1; then \
	  echo "ERROR: built artifacts in dist/ do not match version $$TAG:"; \
	  ls -la dist/ || true; \
	  exit 1; \
	fi; \
	echo "Publishing dir2text $$TAG to PyPI from dist/..."; \
	token=$$(awk -F'[[:space:]]*=[[:space:]]*' '/^\[pypi\]/{p=1;next} /^\[/{p=0} p && $$1=="password"{print $$2; exit}' "$(HOME)/.pypirc"); \
	if [ -z "$$token" ]; then \
	  echo "ERROR: could not read [pypi] password from ~/.pypirc"; \
	  exit 1; \
	fi; \
	UV_PUBLISH_TOKEN="$$token" uv publish --check-url https://pypi.org/simple/

clean: ## Clean build artifacts
	rm -rf .pytest_cache .ruff_cache __pycache__ dist build *.egg-info
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
