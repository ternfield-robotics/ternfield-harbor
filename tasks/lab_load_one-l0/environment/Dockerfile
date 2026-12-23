# The agent's workspace: a plain Linux with Python and the robot's client. No simulator, no suite code, no key.
ARG BASE_IMAGE=ubuntu:24.04
FROM ${BASE_IMAGE}

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-numpy python3-pil ca-certificates curl git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash agent \
    && mkdir -p /workspace /opt/ternfield \
    && chown agent:agent /workspace

COPY ternfield_robot.py /opt/ternfield/ternfield_robot.py
RUN chmod 0755 /opt/ternfield/ternfield_robot.py \
    && ln -s /opt/ternfield/ternfield_robot.py /usr/local/bin/ternfield-robot

ENV PYTHONPATH=/opt/ternfield
WORKDIR /workspace
