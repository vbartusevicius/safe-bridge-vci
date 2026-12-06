FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1

RUN pip install --no-cache-dir \
    ruff==0.9.6 \
    pyyaml==6.0.2 \
    pytest==8.3.4

WORKDIR /work
