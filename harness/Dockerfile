# Image nộp bài vòng 2 (chạy không mạng, chỉ đọc, uid 65534)
FROM --platform=linux/amd64 python:3.12-slim-bookworm
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /harness
COPY vharness /harness/vharness
RUN chmod -R a+rX /harness
