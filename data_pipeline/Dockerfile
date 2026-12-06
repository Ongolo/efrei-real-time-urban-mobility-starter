# syntax=docker/dockerfile:1
# Image du pipeline ETL. Build depuis la racine du dépôt :
#   docker build -f data_pipeline/Dockerfile -t <user>/mobility-pipeline:<tag> .
FROM python:3.13-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY data_pipeline/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

FROM python:3.13-slim
ARG APP_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="mobility-pipeline" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION}
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY mobility_core/ mobility_core/
COPY starter/ starter/
COPY data_pipeline/ data_pipeline/
COPY database/__init__.py database/__init__.py
COPY database/cassandra/schema.cql database/cassandra/schema.cql
USER 10001
EXPOSE 9100
CMD ["python", "-m", "data_pipeline.run"]
