# Task environment: pallets/click at 8.5.1 (cf19179e8e2fd54c601378cec9e0d21bb12b6fb1).
# Built by Harbor for every trial; the agent works in /app.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN apt-get update \
 && apt-get install -y --no-install-recommends git less \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN git init -q . \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q --detach FETCH_HEAD \
 && git remote remove origin \
 && git config --global --add safe.directory /app \
 && test "$(git rev-parse HEAD)" = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
RUN pip install --no-cache-dir -e . pytest==8.4.2
ENV PYTHONDONTWRITEBYTECODE=1
