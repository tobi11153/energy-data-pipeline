FROM apache/airflow:2.10.5-python3.11 AS runtime

USER airflow
WORKDIR /opt/airflow
COPY --chown=airflow:root pyproject.toml README.md requirements.txt ./
COPY --chown=airflow:root src ./src
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=airflow:root dbt ./dbt
COPY --chown=airflow:root dags ./dags
COPY --chown=airflow:root dashboard ./dashboard
COPY --chown=airflow:root tests ./tests
COPY --chown=airflow:root scripts ./scripts

FROM runtime AS local

FROM runtime AS snowflake
COPY --chown=airflow:root requirements-snowflake.txt ./
RUN pip install --no-cache-dir -r requirements-snowflake.txt
