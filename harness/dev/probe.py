"""Đo hệ tọa độ ảnh của từng model: vẽ nút ở vị trí biết trước, hỏi tọa độ pixel."""
import base64, io, os, re, sys
sys.path.insert(0, "/tmp/pl")
from openai import OpenAI
from PIL import Image, ImageDraw

env = dict(l.split("=", 1) for l in open(".env.team").read().splitlines() if "=" in l)
cl = OpenAI(base_url=env["VNPTAI_BASE_URL"], api_key=env["VNPTAI_API_KEY"], timeout=120)
im = Image.new("RGB", (1280, 720), "white")
d = ImageDraw.Draw(im)
pts = {"ALPHA": (150, 90), "BRAVO": (1100, 130), "CHARLIE": (640, 380), "DELTA": (980, 640)}
for n, (x, y) in pts.items():
    d.rectangle([x - 45, y - 14, x + 45, y + 14], fill="#2563eb")
    d.text((x - 18, y - 6), n, fill="white")
b = io.BytesIO(); im.save(b, "PNG")
u = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
print("thật", pts)
for m in env["VNPTAI_MODELS"].split(","):
    r = cl.chat.completions.create(model=m, max_tokens=2000, messages=[
        {"role": "system", "content": "Trả lời ngắn gọn."},
        {"role": "user", "content": [{"type": "image_url", "image_url": {"url": u}},
         {"type": "text", "text": "Ảnh chụp màn hình 1280x720. Cho tọa độ pixel (x,y) tâm của các nút ALPHA, BRAVO, CHARLIE, DELTA. Mỗi nút một dòng."}]}])
    print(m, r.usage.prompt_tokens, r.choices[0].message.content.replace("\n", " ; "))
