# The verifier's container: a plain Linux with the verifier's script and a user without privileges. No Python, no
# network use, nothing of the simulator. Harbor builds it from this folder and does not upload tests/ into it.
ARG BASE_IMAGE=ubuntu:24.04
FROM ${BASE_IMAGE}

RUN useradd --create-home --shell /bin/bash verifier
COPY test.sh /tests/test.sh
RUN chmod 0755 /tests/test.sh
