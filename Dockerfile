# Image Airflow du projet : Airflow officiel, paquet de collecte et dbt.
ARG AIRFLOW_VERSION=3.4.1
FROM apache/airflow:${AIRFLOW_VERSION}-python3.12
ARG AIRFLOW_VERSION

# dbt dans un environnement virtuel séparé : ses dépendances n'interfèrent pas avec celles d'Airflow.
COPY requirements-dbt.txt /tmp/requirements-dbt.txt
RUN python -m venv /opt/airflow/dbt-venv \
 && /opt/airflow/dbt-venv/bin/pip install --no-cache-dir -r /tmp/requirements-dbt.txt

# Paquet de collecte, installé en épinglant Airflow pour ne pas modifier ses dépendances.
COPY --chown=airflow:root pyproject.toml README.md /opt/velib/
COPY --chown=airflow:root src /opt/velib/src
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" /opt/velib

# Le projet dbt est aussi copié dans l'image ; docker-compose le remplace par le dossier local monté.
COPY --chown=airflow:root dbt /opt/velib/dbt
