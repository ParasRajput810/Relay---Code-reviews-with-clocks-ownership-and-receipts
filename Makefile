# Relay.
#
#   make up            production-style stack on :8080
#   make up ENV=dev    same stack, hot reload, API on :8000
#
# No migrations, no seeding, no fixtures. The only data in Relay is what it
# imported from Jira and Bitbucket.

SHELL := /bin/bash
.DEFAULT_GOAL := help

ENV ?= prod
ifeq ($(filter $(ENV),dev prod),)
$(error ENV must be dev or prod - got '$(ENV)')
endif

FILES := -f docker-compose.yml
ifeq ($(ENV),dev)
FILES += -f docker-compose.dev.yml
endif
COMPOSE := docker compose $(FILES) --project-name relay

GRN := \033[32m
YLW := \033[33m
DIM := \033[2m
BLD := \033[1m
RST := \033[0m

.PHONY: help
help: ## Show this help
	@echo -e "$(BLD)Relay$(RST) - PR review SLA tracking $(DIM)(ENV=$(ENV))$(RST)"
	@echo ""
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GRN)%-14s$(RST) %s\n", $$1, $$2}'
	@echo ""

.PHONY: up
up: env ## Build and start everything
	$(COMPOSE) up -d --build --remove-orphans
	@$(MAKE) --no-print-directory wait
	@echo ""
ifeq ($(ENV),dev)
	@echo -e "  $(GRN)Relay$(RST)     http://localhost:5173"
	@echo -e "  $(GRN)API docs$(RST)  http://localhost:8000/docs"
else
	@echo -e "  $(GRN)Relay$(RST)     http://localhost:$${PORT:-8080}"
endif
	@echo -e "  $(DIM)Sign in with Atlassian, then open Admin -> Jira to import a sprint.$(RST)"
	@echo ""

.PHONY: down
down: ## Stop, keep the data
	$(COMPOSE) down --remove-orphans

.PHONY: destroy
destroy: ## Stop and delete the database
	@echo -e "  $(YLW)Deleting all Relay data.$(RST)"
	$(COMPOSE) down -v --remove-orphans

.PHONY: restart
restart: down up ## Restart everything

.PHONY: logs
logs: ## Tail logs (SERVICE=backend to narrow)
	$(COMPOSE) logs -f --tail=120 $(SERVICE)

.PHONY: ps
ps: ## Container status
	$(COMPOSE) ps

.PHONY: wait
wait:
	@echo -n "  Starting"
	@for i in $$(seq 1 60); do \
	  if $(COMPOSE) exec -T backend python -c \
	     "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/v1/health')" \
	     >/dev/null 2>&1; then echo -e " $(GRN)ready$(RST)"; exit 0; fi; \
	  echo -n "."; sleep 2; \
	done; \
	echo -e " $(YLW)timed out$(RST) - try: make logs SERVICE=backend"; exit 1

.PHONY: sync
sync: ## Pull the latest from Jira and Bitbucket now
	$(COMPOSE) exec -T backend python -m app.cli sync

.PHONY: tick
tick: ## Run one SLA sweep by hand
	$(COMPOSE) exec -T backend python -m app.cli tick

.PHONY: admin
admin: ## Promote a user to admin (EMAIL=you@company.com)
	@test -n "$(EMAIL)" || (echo "Usage: make admin EMAIL=you@company.com"; exit 1)
	$(COMPOSE) exec -T backend python -m app.cli admin "$(EMAIL)"

.PHONY: mongo
mongo: ## Open a database shell
	$(COMPOSE) exec mongo mongosh relay

.PHONY: backup
backup: ## Dump the database to ./backups
	@mkdir -p backups
	@d="backups/relay-$$(date +%Y%m%d-%H%M%S)"; \
	$(COMPOSE) exec -T mongo mongodump --db relay --archive > "$$d.archive"; \
	echo -e "  $(GRN)Wrote$(RST) $$d.archive"

.PHONY: test
test: ## Run the test suite
	$(COMPOSE) exec -T backend pytest -q

.PHONY: lint
lint: ## Lint the backend
	$(COMPOSE) exec -T backend ruff check app

.PHONY: shell
shell: ## Shell into the backend
	$(COMPOSE) exec backend bash

.PHONY: secret
secret: ## Print a fresh SECRET_KEY
	@openssl rand -hex 32

.PHONY: env
env:
	@test -f .env || ( \
	  cp .env.example .env; \
	  sed -i "s/^SECRET_KEY=.*/SECRET_KEY=$$(openssl rand -hex 32)/" .env; \
	  echo -e "  $(GRN)Created .env$(RST) with a generated SECRET_KEY."; \
	  echo -e "  $(YLW)Add your Atlassian and Bitbucket credentials before signing in.$(RST)"; \
	)
