"""Xem diễn biến một lượt: python show.py <thư mục trial> [số ký tự mỗi phần]"""
import json, sys, glob
n = int(sys.argv[2]) if len(sys.argv) > 2 else 500
t = json.load(open(glob.glob(sys.argv[1] + "*/agent/trajectory.json")[0]))
prev = 0
for s in t["steps"]:
    if s["source"] != "agent":
        print(f"## {s['source']} {len(s['message'])} ký tự"); continue
    e, m = s["extra"], s.get("metrics", {})
    print(f"\n## {s['step_id']} t={e['elapsed_sec']}s (+{e['elapsed_sec'] - prev:.0f}) vào={m.get('prompt_tokens')} ra={m.get('completion_tokens')} {e['finish_reason']}")
    prev = e["elapsed_sec"]
    if n:
        print("NGHĨ:", (s.get("reasoning_content") or "")[:n]); print("NÓI:", s["message"][:n])
        for c in s.get("tool_calls") or []: print("GỌI:", c["function_name"], json.dumps(c["arguments"], ensure_ascii=False)[:n * 2])
        for r in (s.get("observation") or {}).get("results", []): print("KQ:", r["content"][:n])
