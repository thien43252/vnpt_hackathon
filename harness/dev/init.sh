#!/bin/sh
# Chạy một lần trong container vnpt-runner: giải nén kit vào volume, tạo .env.team từ api-keys.json
set -e
[ -d kit ] || unzip -q /kit.zip
cd kit
pip install -q --root-user-action=ignore .
umask 077
python - <<'P'
import json
k=json.load(open('/keys.json'))['llmVirtualKey']; p='vnptai-hackathon-2026/v-'
open('.env.team','w').write(f"VNPTAI_API_KEY={k}\nVNPTAI_BASE_URL=https://api.genai.vnpt.vn/llm/v1\nVNPTAI_MODELS={p}flash,{p}swift,{p}pro\n")
P
ln -sfn /src/vharness vharness
track2 doctor
