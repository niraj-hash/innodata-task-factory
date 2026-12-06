# Task environment: pallets/itsdangerous at 2.2.0 (096c8d42545d3b68ea21a4f890fb2b2d8979c0bd).
# Built by Harbor for every trial; the agent works in /app.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN git init -q . \
 && git remote add origin https://github.com/pallets/itsdangerous.git \
 && git fetch -q --depth 1 origin 096c8d42545d3b68ea21a4f890fb2b2d8979c0bd \
 && git checkout -q --detach FETCH_HEAD \
 && git remote remove origin \
 && git config --global --add safe.directory /app \
 && test "$(git rev-parse HEAD)" = "096c8d42545d3b68ea21a4f890fb2b2d8979c0bd"
RUN pip install --no-cache-dir -e . pytest==8.4.2 freezegun
ENV PYTHONDONTWRITEBYTECODE=1
