SHELL=/bin/bash -o pipefail

# ─── Formatting ──────────────────────────────────────────────────────────────────

BUILD_PRINT  = \e[1;34m
END_PRINT    = \e[0m

ICON_DONE     = $(BUILD_PRINT)$(END_PRINT) [✔]
ICON_ERROR    = $(BUILD_PRINT)$(END_PRINT) [✗]
ICON_PROGRESS = $(BUILD_PRINT)$(END_PRINT) [-]

define log_progress
	@printf "$(ICON_PROGRESS) $(BUILD_PRINT)$(1)$(END_PRINT)\n"
endef

define log_done
	@printf "$(ICON_DONE) $(BUILD_PRINT)$(1)$(END_PRINT)\n"
endef

# ─── Variables ───────────────────────────────────────────────────────────────────

IMAGE_NAME     = ere-prototype
IMAGE_TAG      = latest
COMPOSE        = docker compose
COMPOSE_REDIS  = $(COMPOSE) -f docker-compose.yml -f docker-compose.redis.yml

# ─── Help ────────────────────────────────────────────────────────────────────────

.PHONY: help
help: ## Show available targets
	@echo ""
	@echo "ERE Prototype Template — Make Targets"
	@echo ""
	@echo "  Development:"
	@awk 'BEGIN {FS = ":.*##"} \
		/^[a-zA-Z0-9_-]+:.*## / { \
			printf "  \033[1;34m%-24s\033[0m %s\n", $$1, $$2 \
		}' $(MAKEFILE_LIST)
	@echo ""

# ─── Setup ───────────────────────────────────────────────────────────────────────

.PHONY: install
install: ## Install all dependencies via Poetry (including storage drivers)
	$(call log_progress,Installing dependencies...)
	@poetry install --extras all-storage
	$(call log_done,Dependencies installed.)

# ─── Quality ─────────────────────────────────────────────────────────────────────

.PHONY: lint
lint: ## Run ruff linter
	$(call log_progress,Running ruff checks...)
	@poetry run ruff check ere/ tests/
	$(call log_done,Lint passed.)

.PHONY: format
format: ## Auto-format code with ruff
	$(call log_progress,Formatting code...)
	@poetry run ruff format ere/ tests/
	$(call log_done,Code formatted.)

.PHONY: lint-fix
lint-fix: ## Auto-fix linting issues with ruff
	$(call log_progress,Auto-fixing lint issues...)
	@poetry run ruff check --fix ere/ tests/
	$(call log_done,Lint issues fixed.)

# ─── Testing ─────────────────────────────────────────────────────────────────────

.PHONY: test
test: ## Run all tests (excludes Docker tests)
	$(call log_progress,Running all tests...)
	@poetry run pytest -v -m "not docker"
	$(call log_done,All tests passed.)

.PHONY: test-bdd
test-bdd: ## Run BDD feature tests only (excludes Docker)
	$(call log_progress,Running BDD tests...)
	@poetry run pytest -v -m "bdd and not docker"
	$(call log_done,BDD tests passed.)

.PHONY: test-unit
test-unit: ## Run unit tests only
	$(call log_progress,Running unit tests...)
	@poetry run pytest -v -m unit
	$(call log_done,Unit tests passed.)

.PHONY: test-docker
test-docker: docker-build ## Run Docker deployment BDD tests (requires Docker)
	$(call log_progress,Running Docker deployment tests...)
	@poetry run pytest -v -m docker
	$(call log_done,Docker tests passed.)

.PHONY: test-all
test-all: ## Run ALL tests including Docker deployment tests
	$(call log_progress,Running all tests including Docker...)
	@poetry run pytest -v
	$(call log_done,All tests passed.)

.PHONY: coverage
coverage: ## Run tests with coverage report (excludes Docker)
	$(call log_progress,Running tests with coverage...)
	@poetry run coverage run -m pytest -m "not docker"
	@poetry run coverage report --show-missing
	@poetry run coverage html
	$(call log_done,Coverage report generated in htmlcov/.)

# ─── Run (local) ─────────────────────────────────────────────────────────────────

.PHONY: run
run: ## Start the ERE service locally (in-memory backends)
	$(call log_progress,Starting ERE service locally...)
	@poetry run python -m ere.main

.PHONY: run-redis
run-redis: ## Start the ERE service locally (connecting to local Redis)
	$(call log_progress,Starting ERE service with Redis backend...)
	@poetry run python -m ere.main --config config/ere_config_docker.yaml

# ─── Docker ──────────────────────────────────────────────────────────────────────

.PHONY: docker-build
docker-build: ## Build the ERE Docker image
	$(call log_progress,Building Docker image $(IMAGE_NAME):$(IMAGE_TAG)...)
	@docker build -t $(IMAGE_NAME):$(IMAGE_TAG) .
	$(call log_done,Docker image built.)

.PHONY: docker-up
docker-up: ## Start ERE only (in-memory backends, no Redis)
	$(call log_progress,Starting ERE container...)
	@$(COMPOSE) up -d --build ere
	$(call log_done,ERE container started.)

.PHONY: docker-up-redis
docker-up-redis: ## Start ERE + Redis (messaging via Redis)
	$(call log_progress,Starting ERE + Redis...)
	@REDIS_PORT=6380 ERE_CONFIG=/app/config/ere_config_docker.yaml $(COMPOSE) --profile redis up -d --build
	$(call log_done,ERE + Redis started.)
	@echo "  Redis:         localhost:$${REDIS_PORT:-6380}"

.PHONY: docker-up-mongodb
docker-up-mongodb: ## Start ERE + MongoDB + Mongo Express
	$(call log_progress,Starting ERE + MongoDB + Mongo Express...)
	@REDIS_PORT=6380 ERE_CONFIG=/app/config/ere_config_docker.yaml $(COMPOSE) --profile mongodb up -d --build
	$(call log_done,ERE + MongoDB + Mongo Express started.)
	@echo "  MongoDB:       localhost:$${MONGODB_PORT:-27017}"
	@echo "  Mongo Express: http://localhost:$${MONGO_EXPRESS_PORT:-8081}"

.PHONY: docker-up-postgres
docker-up-postgres: ## Start ERE + PostgreSQL (pgvector) + pgAdmin
	$(call log_progress,Starting ERE + PostgreSQL + pgAdmin...)
	@$(COMPOSE) --profile postgres up -d --build
	$(call log_done,ERE + PostgreSQL + pgAdmin started.)
	@echo "  PostgreSQL:    localhost:$${POSTGRES_PORT:-5432}"
	@echo "  pgAdmin:       http://localhost:$${PGADMIN_PORT:-5050}"

.PHONY: docker-up-full
docker-up-full: ## Start all services (ERE + Redis + MongoDB + PostgreSQL + GUIs)
	$(call log_progress,Starting full stack...)
	@REDIS_PORT=6380 ERE_CONFIG=/app/config/ere_config_docker.yaml $(COMPOSE) --profile full up -d --build
	$(call log_done,Full stack started.)
	@echo "  Redis:         localhost:$${REDIS_PORT:-6380}"
	@echo "  Redis Insight: http://localhost:$${REDISINSIGHT_PORT:-5540}"
	@echo "  MongoDB:       localhost:$${MONGODB_PORT:-27017}"
	@echo "  Mongo Express: http://localhost:$${MONGO_EXPRESS_PORT:-8081}"
	@echo "  PostgreSQL:    localhost:$${POSTGRES_PORT:-5432}"
	@echo "  pgAdmin:       http://localhost:$${PGADMIN_PORT:-5050}"

.PHONY: docker-up-override
docker-up-override: ## Start all services using the redis override file
	$(call log_progress,Starting with docker-compose.redis.yml override...)
	@$(COMPOSE_REDIS) up -d
	$(call log_done,All services started via override.)
	@echo "  Redis:         localhost:$${REDIS_PORT:-6379}"
	@echo "  Redis Insight: http://localhost:$${REDISINSIGHT_PORT:-5540}"

.PHONY: docker-down
docker-down: ## Stop and remove all containers
	$(call log_progress,Stopping all containers...)
	@$(COMPOSE) --profile full down
	$(call log_done,All containers stopped.)

.PHONY: docker-down-volumes
docker-down-volumes: ## Stop containers and remove volumes (clean state)
	$(call log_progress,Stopping containers and removing volumes...)
	@$(COMPOSE) --profile full down -v
	$(call log_done,Containers stopped and volumes removed.)

.PHONY: docker-logs
docker-logs: ## Tail logs from all running containers
	@$(COMPOSE) --profile full logs -f

.PHONY: docker-logs-ere
docker-logs-ere: ## Tail logs from the ERE container only
	@$(COMPOSE) logs -f ere

.PHONY: docker-ps
docker-ps: ## Show status of all containers
	@$(COMPOSE) --profile full ps

.PHONY: docker-restart
docker-restart: docker-down docker-up-full ## Restart the full stack

# ─── Clean ───────────────────────────────────────────────────────────────────────

.PHONY: clean
clean: ## Remove generated/cached files
	$(call log_progress,Cleaning...)
	@rm -rf .pytest_cache htmlcov .coverage __pycache__ .ruff_cache
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	$(call log_done,Clean complete.)

.PHONY: clean-docker
clean-docker: ## Remove Docker images and volumes for this project
	$(call log_progress,Cleaning Docker resources...)
	@$(COMPOSE) --profile full down -v --rmi local 2>/dev/null || true
	@docker rmi $(IMAGE_NAME):$(IMAGE_TAG) 2>/dev/null || true
	$(call log_done,Docker resources cleaned.)

.PHONY: clean-all
clean-all: clean clean-docker ## Remove all generated files and Docker resources
	$(call log_done,Full clean complete.)
