# Fencepost SIMULATION LAB
.PHONY: up up-login down logs attack migrate clean

up: ## build + start the whole lab
	docker compose up --build -d
	@echo "website: http://localhost:8080   dashboard: http://app.localhost:8080   admin: http://admin.localhost:8080/admin   control: http://localhost:8000   decide: http://localhost:8100"

up-login: ## like up, but with the real sign-in flow instead of open lab mode
	FENCEPOST_OPEN_DASHBOARD=0 docker compose up --build -d
	@echo "dashboard: http://app.localhost:8080/login   (sign-in links appear as a dev-only button)"

down: ## stop and remove containers + volumes
	docker compose down -v

logs: ## follow the simulator's verdict stream
	docker compose logs -f simulator

attack: ## restart the simulator in attack mode (impersonator + rotator burst)
	SIM_SCENARIO=attack docker compose up -d --force-recreate simulator
	docker compose logs -f simulator

migrate: ## apply every infra/clickhouse migration to the running lab (idempotent)
	docker compose exec clickhouse bash /docker-entrypoint-initdb.d/01-init-schema.sh

clean: ## down -v plus locally built images
	docker compose down -v --rmi local
