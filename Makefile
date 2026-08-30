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
else
FILES += -f docker-compose.prod.yml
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
up: env preflight ## Build and start everything
	$(COMPOSE) up -d --build --remove-orphans
	@$(MAKE) --no-print-directory wait
	@echo ""
ifeq ($(ENV),dev)
	@echo -e "  $(GRN)Relay$(RST)     http://localhost:5173"
	@echo -e "  $(GRN)API docs$(RST)  http://localhost:8000/docs"
else
	@echo -e "  $(GRN)Relay$(RST)     $$(grep '^PUBLIC_URL=' .env | cut -d= -f2-)"
	@echo -e "  $(DIM)Routed by Traefik. No port is published.$(RST)"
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

.PHONY: deploy
deploy: ## Pull, rebuild and restart in place (prod)
	git pull --ff-only
	$(MAKE) up ENV=prod
	@echo -e "  $(GRN)Deployed$(RST)"

.PHONY: traefik-network
traefik-network: ## Show which network Traefik is on
	@echo "Traefik is attached to:"
	@docker inspect traefik --format '{{range $$k,$$v := .NetworkSettings.Networks}}  {{$$k}}{{"\n"}}{{end}}' 2>/dev/null \
	  || echo "  (no container named 'traefik' — check: docker ps)"

.PHONY: preflight
preflight: ## Check the deployment will actually work
ifeq ($(ENV),prod)
	@fail=0; \
	url=$$(grep '^PUBLIC_URL=' .env | cut -d= -f2-); \
	host=$$(grep '^RELAY_HOST=' .env | cut -d= -f2-); \
	net=$$(grep '^TRAEFIK_NETWORK=' .env | cut -d= -f2-); \
	net=$${net:-traefik}; \
	case "$$url" in \
	  https://*) ;; \
	  *) echo -e "  $(YLW)PUBLIC_URL must be an https:// address$(RST) — got '$$url'"; fail=1;; \
	esac; \
	case "$$url" in \
	  *localhost*) echo -e "  $(YLW)PUBLIC_URL still points at localhost$(RST)"; fail=1;; \
	esac; \
	test -n "$$host" || { echo -e "  $(YLW)RELAY_HOST is not set$(RST) — Traefik has no hostname to route"; fail=1; }; \
	grep -q '^SECRET_KEY=.\{32,\}' .env || { echo -e "  $(YLW)SECRET_KEY is missing or too short$(RST) — run: make secret"; fail=1; }; \
	grep -q '^ATLASSIAN_CLIENT_ID=.\+' .env || { echo -e "  $(YLW)ATLASSIAN_CLIENT_ID is empty$(RST)"; fail=1; }; \
	grep -q '<.*>' .env && { echo -e "  $(YLW).env still contains a <placeholder>$(RST)"; fail=1; }; \
	docker network inspect "$$net" >/dev/null 2>&1 || { \
	  echo -e "  $(YLW)Docker network '$$net' does not exist$(RST)"; \
	  echo -e "  $(DIM)Traefik's network is one of:$(RST) $$(docker network ls --format '{{.Name}}' | tr '\n' ' ')"; \
	  fail=1; }; \
	res=$$(grep '^TRAEFIK_CERT_RESOLVER=' .env | cut -d= -f2-); \
	test -n "$$res" || { echo -e "  $(YLW)TRAEFIK_CERT_RESOLVER is not set$(RST)"; fail=1; }; \
	tcmd=$$(docker inspect traefik --format '{{join .Config.Cmd " "}}' 2>/dev/null); \
	if [ -n "$$tcmd" ] && [ -n "$$res" ]; then \
	  echo "$$tcmd" | grep -q "certificatesresolvers\.$$res\." || { \
	    echo -e "  $(YLW)Traefik has no cert resolver named '$$res'$(RST)"; \
	    echo -e "  $(DIM)It defines:$(RST) $$(echo "$$tcmd" | tr " " "\n" | sed -n 's/.*certificatesresolvers\.\([^.]*\)\..*/\1/p' | sort -u | tr "\n" " ")"; \
	    echo -e "  $(DIM)A router pointing at a missing resolver is dropped silently — it looks like a 404.$(RST)"; \
	    fail=1; }; \
	  ep=$$(grep '^TRAEFIK_HTTPS_ENTRYPOINT=' .env | cut -d= -f2-); ep=$${ep:-websecure}; \
	  echo "$$tcmd" | grep -q "entrypoints\.$$ep\.address" || { \
	    echo -e "  $(YLW)Traefik has no entrypoint named '$$ep'$(RST)"; \
	    echo -e "  $(DIM)It defines:$(RST) $$(echo "$$tcmd" | tr " " "\n" | sed -n 's/.*entrypoints\.\([^.]*\)\.address.*/\1/p' | sort -u | tr "\n" " ")"; \
	    fail=1; }; \
	fi; \
	test $$fail -eq 0 || { echo ""; echo -e "  $(YLW)Fix the above, then run again.$(RST)"; exit 1; }; \
	echo -e "  $(GRN)Preflight passed$(RST)  host=$$host network=$$net"
endif

.PHONY: env
env:
	@test -f .env || ( \
	  cp .env.example .env; \
	  sed -i "s/^SECRET_KEY=.*/SECRET_KEY=$$(openssl rand -hex 32)/" .env; \
	  echo -e "  $(GRN)Created .env$(RST) with a generated SECRET_KEY."; \
	  echo -e "  $(YLW)Add your Atlassian and Bitbucket credentials before signing in.$(RST)"; \
	)
