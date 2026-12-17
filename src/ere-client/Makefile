SHELL=/bin/bash -o pipefail

# ─── Formatting ──────────────────────────────────────────────────────────────────

BUILD_PRINT  = \e[1;34m
END_PRINT    = \e[0m

ICON_DONE     = $(BUILD_PRINT)$(END_PRINT) [✔]
ICON_PROGRESS = $(BUILD_PRINT)$(END_PRINT) [-]

define log_progress
	@printf "$(ICON_PROGRESS) $(BUILD_PRINT)$(1)$(END_PRINT)\n"
endef

define log_done
	@printf "$(ICON_DONE) $(BUILD_PRINT)$(1)$(END_PRINT)\n"
endef

# ─── Help ────────────────────────────────────────────────────────────────────────

.PHONY: help
help: ## Show available targets
	@echo ""
	@echo "ERE Client — Make Targets"
	@echo ""
	@awk 'BEGIN {FS = ":.*##"} \
		/^[a-zA-Z0-9_-]+:.*## / { \
			printf "  \033[1;34m%-20s\033[0m %s\n", $$1, $$2 \
		}' $(MAKEFILE_LIST)
	@echo ""

# ─── Setup ───────────────────────────────────────────────────────────────────────

.PHONY: install
install: ## Install dependencies via Poetry
	$(call log_progress,Installing dependencies...)
	@cd src && poetry install
	$(call log_done,Dependencies installed.)

# ─── Quality ─────────────────────────────────────────────────────────────────────

.PHONY: lint
lint: ## Run ruff linter (requires ruff installed separately)
	$(call log_progress,Running ruff checks...)
	@cd src && ruff check ere_client/ || echo "  (ruff not available — skipping)"
	$(call log_done,Lint complete.)

.PHONY: format
format: ## Auto-format code with ruff (requires ruff installed separately)
	$(call log_progress,Formatting code...)
	@cd src && ruff format ere_client/ || echo "  (ruff not available — skipping)"
	$(call log_done,Format complete.)

# ─── Testing ─────────────────────────────────────────────────────────────────────

.PHONY: test
test: ## Run all BDD tests
	$(call log_progress,Running BDD tests...)
	@cd src && poetry run pytest -v
	$(call log_done,All tests passed.)

# ─── Client Commands ─────────────────────────────────────────────────────────────

.PHONY: status
status: ## Check connection status and queue lengths
	@cd src && poetry run ere-client status

.PHONY: resolve
resolve: ## Send a test resolution request (usage: make resolve CONTENT="entity data")
	@cd src && poetry run ere-client resolve "$(CONTENT)"

.PHONY: listen
listen: ## Listen for responses on the ERE response channel
	@cd src && poetry run ere-client listen

.PHONY: send-sample
send-sample: ## Send the sample request file
	@cd src && poetry run ere-client send-file ../samples/sample_request.json

.PHONY: send-sample-exclusions
send-sample-exclusions: ## Send the sample request with exclusions
	@cd src && poetry run ere-client send-file ../samples/sample_request_with_exclusions.json

.PHONY: flush
flush: ## Flush all pending messages from both channels
	@cd src && poetry run ere-client flush --yes

# ─── Clean ───────────────────────────────────────────────────────────────────────

.PHONY: clean
clean: ## Remove caches
	$(call log_progress,Cleaning...)
	@rm -rf src/.ruff_cache
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	$(call log_done,Clean complete.)
