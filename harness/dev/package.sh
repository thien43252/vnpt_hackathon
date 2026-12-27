#!/bin/sh
# Đóng gói bài nộp vòng 2: sh dev/package.sh  (chạy trong thư mục harness, cần docker)
# Kết quả: dist/code.zip, dist/image.tar.gz, dist/SHA256.txt
set -e
export MSYS_NO_PATHCONV=1
[ -f bao_cao_ky_thuat.pdf ] || echo "CẢNH BÁO: chưa có bao_cao_ky_thuat.pdf (bắt buộc khi nộp)"
find vharness -name __pycache__ -prune -exec rm -rf {} +
docker build --platform linux/amd64 -t vharness:v1 .
docker run --rm --network none --read-only --user 65534:65534 --tmpfs /tmp:size=1g --tmpfs /work:size=1g -e HOME=/work \
  --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2 -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python vharness:v1 -c "
import importlib, importlib.metadata, json, platform
from harbor.agents.base import BaseAgent
m, c = 'vharness.agent:VAgent'.split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent)
from vharness.agent import ASSETS
assert (ASSETS / 'libs.tar.gz').read_bytes()[:2] == b'\x1f\x8b'
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))"
docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' vharness:v1
mkdir -p dist
docker run --rm -i -v "$(pwd -W 2>/dev/null || pwd):/s" -w /s python:3.12-slim-bookworm python - <<'P'
import zipfile, pathlib
root = pathlib.Path('.')
files = [root / n for n in ('submission.json', 'Dockerfile', '.dockerignore', 'requirements.txt', 'README.md', 'bao_cao_ky_thuat.pdf')]
files += [p for p in (root / 'vharness').rglob('*') if p.is_file() and '__pycache__' not in p.parts]
files += [root / 'dev' / n for n in ('build_libs.sh', 'package.sh', 'test_hx.py', 'test_context.py', 'test_stream.py', 'test_shape.py')]      # ghi chú chạy thử không đưa vào bài nộp
with zipfile.ZipFile('dist/code.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    for f in files:
        if f.exists():
            z.write(f, f.as_posix())
P
docker save vharness:v1 | gzip > dist/image.tar.gz
(cd dist && sha256sum code.zip image.tar.gz | tee SHA256.txt && ls -la)
