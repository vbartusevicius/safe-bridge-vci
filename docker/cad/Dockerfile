FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglu1-mesa \
    libxrender1 \
    libxcursor1 \
    libxft2 \
    libxinerama1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    cadquery==2.8.0 \
    cadquery-ocp==7.9.3.1.1 \
    trimesh==4.5.3 \
    numpy==2.1.3 \
    pyyaml==6.0.2 \
    pytest==8.3.4

WORKDIR /work
