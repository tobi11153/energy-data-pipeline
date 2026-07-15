.PHONY: build init up down reset logs test lint dbt-deps dbt-build run trigger kpis demo demo-fixture dashboard

build:
	docker compose build

init:
	docker compose up -d postgres minio
	docker compose run --rm minio-init
	docker compose run --rm airflow-init

up: init
	docker compose up -d airflow-webserver airflow-scheduler
	@echo "Airflow: http://localhost:8080  |  MinIO: http://localhost:9001"

down:
	docker compose down

reset:
	docker compose down --volumes --remove-orphans

logs:
	docker compose logs --follow airflow-scheduler airflow-webserver

test:
	docker compose run --rm --no-deps pipeline pytest -q

lint:
	docker compose run --rm --no-deps pipeline ruff check src dags dashboard tests scripts
	docker compose run --rm --no-deps pipeline ruff format --check src dags dashboard tests scripts

dbt-deps:
	docker compose run --rm --no-deps pipeline dbt deps --project-dir /opt/airflow/dbt --profiles-dir /opt/airflow/dbt

dbt-build:
	docker compose run --rm --no-deps pipeline dbt build --project-dir /opt/airflow/dbt --profiles-dir /opt/airflow/dbt

run:
	@test -n "$(START)" || (echo "START is required, for example START=2025-01-01"; exit 1)
	@test -n "$(END)" || (echo "END is required, for example END=2025-01-02"; exit 1)
	docker compose --profile tools run --rm pipeline energy-pipeline run --start "$(START)" --end "$(END)"

trigger:
	docker compose exec airflow-scheduler airflow dags trigger eia_energy_pipeline

kpis:
	docker compose --profile tools run --rm pipeline energy-pipeline kpis

dashboard:
	docker compose --profile dashboard up -d --build dashboard
	@echo "Dashboard: http://localhost:8501"

demo: init
	docker compose --profile dashboard stop dashboard
	docker compose --profile tools run --rm \
		-e EIA_API_KEY=DEMO_KEY \
		-e EIA_RESPONDENTS=CISO,PJM \
		-e EIA_REQUEST_DELAY_SECONDS=0.1 \
		-e DUCKDB_PATH=/opt/airflow/data/demo.duckdb \
		pipeline energy-pipeline run \
		--start 2025-01-01 --end 2025-01-08
	DUCKDB_PATH=/opt/airflow/data/demo.duckdb \
		docker compose --profile dashboard up -d --build dashboard
	@echo "Dashboard: http://localhost:8501  |  Real EIA demo: CISO + PJM, Jan 1-7 2025"

demo-fixture: init
	docker compose --profile dashboard stop dashboard
	docker compose --profile tools run --rm \
		-e DUCKDB_PATH=/opt/airflow/data/fixture-demo.duckdb \
		pipeline python scripts/load_sample.py
	docker compose --profile tools run --rm \
		-e DUCKDB_PATH=/opt/airflow/data/fixture-demo.duckdb \
		pipeline dbt build --project-dir /opt/airflow/dbt --profiles-dir /opt/airflow/dbt
	DUCKDB_PATH=/opt/airflow/data/fixture-demo.duckdb \
		docker compose --profile dashboard up -d --build dashboard
	@echo "Dashboard: http://localhost:8501  |  Offline fixture demo"
