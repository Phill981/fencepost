# Fencepost SIMULATION LAB
.PHONY: up down logs attack migrate clean

up: ## build + start the whole lab
	docker compose up --build -d
	@echo "dashboard: http://localhost:8080   control: http://localhost:8000   decide: http://localhost:8100"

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
