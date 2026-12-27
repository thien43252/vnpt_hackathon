"""Tóm tắt điểm, thời gian, token của một job: python score.py jobs/<tên>"""
import json, sys
from pathlib import Path
tot = n = 0
for d in sorted(p.parent for p in Path(sys.argv[1]).glob("*/result.json")):
    r = json.loads((d / "result.json").read_text())
    t = d / "agent/trajectory.json"
    m = json.loads(t.read_text()) if t.exists() else {"steps": [], "final_metrics": {}}
    rw = ((r.get("verifier_result") or {}).get("rewards") or {}).get("reward")
    el = max([s.get("extra", {}).get("elapsed_sec", 0) for s in m["steps"]] or [0])
    wt = max([s.get("extra", {}).get("waited_sec", 0) for s in m["steps"]] or [0])
    f = m["final_metrics"]
    print(f"{d.name[:48]:48} điểm={rw} bước={len(m['steps']) - 2} {el:.0f}s(chờ {wt:.0f}) vào={f.get('total_prompt_tokens')} ra={f.get('total_completion_tokens')} {(r.get('exception_info') or {}).get('exception_type', '')}")
    n += 1; tot += rw or 0
print("tổng", tot, "/", n)
