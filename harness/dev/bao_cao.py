"""Xuất dev/bao_cao.html thành bao_cao_ky_thuat.pdf ở gốc harness bằng Chrome/Edge: python dev/bao_cao.py [--nhap]
Còn chỗ chưa điền (class="dien") thì chỉ xuất bản nháp dev/bao_cao_nhap.pdf, để không lỡ nộp bản thiếu."""
import os, re, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
src = root / "dev/bao_cao.html"
left = re.findall(r'class="dien">([^<]+)<', src.read_text(encoding="utf-8"))
out = root / ("dev/bao_cao_nhap.pdf" if left or "--nhap" in sys.argv else "bao_cao_ky_thuat.pdf")
exe = next(p for p in (Path(os.environ.get(v, "")) / t for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                       for t in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")) if p.exists())
subprocess.run([str(exe), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out}", src.as_uri()], check=True, capture_output=True, timeout=90)
pages = len(re.findall(rb"/Type\s*/Page[^s]", out.read_bytes()))
print(out.name, pages, "trang", "(TỐI ĐA 5!)" if pages > 5 else "")
if left:
    print(f"Còn {len(left)} chỗ chưa điền:", *left, sep="\n  ")
