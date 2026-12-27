#!/bin/sh
# Tạo bản sao task KHÔNG chặn mạng, chỉ để thử trên máy có kernel WSL cũ. Không dùng để nộp.
set -e
rm -rf /work_tasks; D=$(pwd)/devtasks; rm -rf "$D"; mkdir -p "$D"
cp -r kit/tasks/examples kit/tasks/public "$D"/
find "$D" -name task.toml -exec sed -i -e 's/^network_mode = .*/network_mode = "public"/' -e '/^allowed_hosts = /d' {} +
