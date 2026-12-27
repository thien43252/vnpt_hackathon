# Máy chạy kit track2 (chỉ dùng khi phát triển, KHÔNG phải image nộp bài)
FROM python:3.12-slim-bookworm
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
RUN apt-get update && apt-get install -y --no-install-recommends git unzip && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir harbor==0.27.0
