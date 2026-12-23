# The simulator of a Ternfield Robotics job and the server of the robot's calls (`cellserver`).
# Build context: the root of a release (suite/, cellserver/), which `make release` writes.
#   docker build -t ghcr.io/ternfield-robotics/cell-sim:v3 -f sidecar/Dockerfile .
ARG BASE_IMAGE=python:3.12-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.6

FROM ${UV_IMAGE} AS uv

# The robot models: a sparse clone of MuJoCo Menagerie at the commit the suite pins (suite/THIRD_PARTY.md).
FROM ${BASE_IMAGE} AS models
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY suite/ternfield/fetch_assets.py /tmp/fetch_assets.py
RUN TERNFIELD_ASSETS=/opt/assets python /tmp/fetch_assets.py

FROM ${BASE_IMAGE}

# Software rendering for MuJoCo: OSMesa, and the GL libraries PyOpenGL loads.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libosmesa6 libgl1 libglx-mesa0 \
    && rm -rf /var/lib/apt/lists/*

# uv, to install exactly what the suite's lock file names.
COPY --from=uv /uv /usr/local/bin/uv

WORKDIR /opt/suite
COPY suite/pyproject.toml suite/uv.lock suite/README.md suite/LICENSE suite/THIRD_PARTY.md ./
# The ffmpeg binary of imageio-ffmpeg is only for writing films and is not redistributed in this image.
RUN uv sync --frozen --no-dev --no-install-project --no-cache \
    && rm -f .venv/lib/python3*/site-packages/imageio_ffmpeg/binaries/ffmpeg*
COPY suite/ternfield ./ternfield
COPY --from=models /opt/assets /opt/assets
COPY cellserver /opt/cellserver/cellserver

LABEL org.opencontainers.image.source="https://github.com/ternfield-robotics/ternfield-harbor" \
      org.opencontainers.image.description="Simulator of the Ternfield Robotics Harbor tasks" \
      org.opencontainers.image.licenses="MIT AND BSD-3-Clause AND BSD-2-Clause"

ENV PATH=/opt/suite/.venv/bin:$PATH \
    PYTHONPATH=/opt/suite:/opt/cellserver \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MUJOCO_GL=osmesa \
    TERNFIELD_ASSETS=/opt/assets \
    CELL_LOG_DIR=/logs/cell \
    CELL_PORT=8000

RUN useradd --create-home cell && mkdir -p /logs/cell && chown cell:cell /logs/cell
USER cell
WORKDIR /logs/cell
EXPOSE 8000

# The job and the layout come from the task: CELL_TASK, CELL_LAYOUT, CELL_MODE, CELL_CALL_BUDGET_FACTOR
# (docker-compose.yaml of the task). CELL_ALLOW_REFERENCE and CELL_SEAL_KEY come from the environment `harbor` runs in.
ENTRYPOINT ["python", "-m", "cellserver"]
