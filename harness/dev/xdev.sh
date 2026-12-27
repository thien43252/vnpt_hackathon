#!/bin/sh
# Dựng riêng môi trường của một task (phần mềm desktop trong container hoặc web): sh /src/dev/xdev.sh <tên task> | down
P=xdev; K=/var/lib/docker/volumes/vnpt_kit/_data/kit
if [ "$1" = down ]; then docker rm -f xdev-main >/dev/null 2>&1; docker compose -p $P down -v 2>/dev/null; exit; fi
E=$K/tasks/public/$1/environment
if [ -f $E/docker-compose.yaml ]; then
  printf 'services:\n  main:\n    build: %s\n    container_name: xdev-main\n' "$E" > /tmp/xdev.yaml
  grep -q Xvfb $E/docker-compose.yaml || printf '    command: ["sleep", "infinity"]\n' >> /tmp/xdev.yaml
  docker compose -p $P --project-directory $E -f $E/docker-compose.yaml -f /tmp/xdev.yaml up -d --build 2>&1 | tail -4
else      # task chỉ có Dockerfile
  docker rm -f xdev-main >/dev/null 2>&1; docker build -q -t xdev-main:dev $E && docker run -d --name xdev-main xdev-main:dev sleep infinity >/dev/null
fi
docker exec xdev-main sh -c "mkdir -p /tmp/.hx"
docker cp $K/vharness/assets/libs.tar.gz xdev-main:/tmp/l.tgz && docker exec xdev-main tar -C /tmp/.hx -xzf /tmp/l.tgz
docker exec xdev-main sh -c "mkdir -p /tmp/dinh_kem; printf '\ntry:\n    import hx\n    hx.guard(Session)\nexcept Exception:\n    pass\n' >> /tmp/.hx/lib/requests/__init__.py"
docker cp $K/vharness/assets/hx.py xdev-main:/tmp/.hx/hx.py
