#!/bin/sh
# Dựng riêng môi trường GUI của một task public để thử công cụ gui: sh /src/dev/guidev.sh <tên task> | down
# (chạy trong vnpt-runner; sau đó: docker exec -i guidev-main python3 /tmp/.hx/hx.py gui)
P=guidev; K=/var/lib/docker/volumes/vnpt_kit/_data/kit
B=vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41
if [ "$1" = down ]; then docker compose -p $P down -v; exit; fi
E=$K/tasks/public/$1/environment
printf 'services:\n  main:\n    image: %s\n    container_name: guidev-main\n    command: sleep infinity\n' "$B" > /tmp/guidev.yaml
docker compose -p $P --project-directory $E -f $E/docker-compose.yaml -f /tmp/guidev.yaml up -d 2>&1 | tail -4
TOK=$(sed -n 's/.*ENV_TOKEN: *"\(.*\)".*/\1/p' $E/docker-compose.yaml)
docker exec guidev-main sh -c "mkdir -p /app/output /tmp/.hx && printf %s '$TOK' > /app/.gui_token"
docker cp $K/vharness/assets/libs.tar.gz guidev-main:/tmp/l.tgz && docker exec guidev-main tar -C /tmp/.hx -xzf /tmp/l.tgz
docker cp $K/vharness/assets/hx.py guidev-main:/tmp/.hx/hx.py
