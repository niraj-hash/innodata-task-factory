# Runner image for the Task Factory. Run it with the Docker socket and the project folder
# mounted at the SAME absolute path as on the host (see README "Run in Docker").
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
# Docker CLI + compose/buildx plugins (the daemon is the host's, via the mounted socket).
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins

WORKDIR /opt/task-factory
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml README.md ./
COPY factory ./factory
RUN pip install --no-cache-dir --no-deps .

RUN git config --global --add safe.directory '*'
ENTRYPOINT ["python", "-m", "factory"]
CMD ["--help"]
