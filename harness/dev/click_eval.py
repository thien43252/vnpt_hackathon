"""Đo tỉ lệ cú bấm trúng phần tử trên ảnh màn hình đã biết vị trí, dùng đúng lời nhắc và công cụ của harness.
python click_eval.py <thư mục ảnh> <số lượt> <chế độ,...>    chế độ: px (pixel), n (thang 0..1000), thêm r = có thước ở mép ảnh
Dùng key 2. Ảnh: x11.png (d4.xem-bao-cao.s0101), web.jpg (d1.duyet-phieu-chi-gui.s0116)."""
import base64, io, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path[:0] = ["/tmp/pl", "/src", "/src/vharness/assets"]
from openai import OpenAI
from PIL import Image
import hx
import importlib.util


def load(name):      # nạp prompts, tools mà không nạp harbor
    s = importlib.util.spec_from_file_location(name, f"/src/vharness/{name}.py")
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    return m


prompts, tools = load("prompts"), load("tools")
env = dict(l.split("=", 1) for l in open("/var/lib/docker/volumes/vnpt_kit/_data/.env.key2").read().splitlines() if "=" in l)
cl = OpenAI(base_url=env["VNPTAI_BASE_URL"], api_key=env["VNPTAI_API_KEY"], timeout=120, max_retries=0)
M = next(m for m in env["VNPTAI_MODELS"].split(",") if m.endswith("v-pro"))
CASE = {
    "x11.png": (800, prompts.GUI_X11, tools.GUI_X11, "ô nhập 'Số hiệu báo cáo in ở trang đầu'; ô nhập 'Chi nhánh có doanh thu năm 2026 cao nhất...'; ô nhập 'Tỷ suất lợi nhuận năm 2026'; nút 'Trang sau'; nút 'Lưu đáp án'",
                [(1000, 655, 1256, 676), (1000, 684, 1256, 705), (1000, 626, 1256, 647), (238, 560, 335, 588), (781, 719, 886, 746)]),
    "web.jpg": (720, prompts.GUI, tools.GUI, "ô chọn TT của dòng PC-4526; ô Mã LD của dòng PC-4526; ô chọn TT của dòng PC-4468; ô Mã LD của dòng PC-4471; nút 'Lưu'",
                [(997, 402, 1043, 424), (1066, 402, 1204, 425), (997, 561, 1043, 583), (1066, 657, 1204, 680), (38, 298, 95, 324)])}


def ruler(im, unit=0, lines=False):
    """Thử nghiệm: thước ở mép trái, phải, trên; lines = thêm vạch ngang mờ."""
    from PIL import ImageDraw, ImageFont
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 10) if Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists() else ImageFont.load_default()
    o = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(o); W, H = im.size
    for v in range(50, unit or H, 50):
        y = v * H // unit if unit else v
        if lines:
            d.line([0, y, W, y], fill=(255, 0, 0, 60))
        for x0 in (0, W - 26):
            d.rectangle([x0, y - 6, x0 + 25, y + 6], fill=(255, 243, 176, 255)); d.text((x0 + 3, y - 6), str(v), fill=(176, 0, 0, 255), font=f)
    for v in range(100, unit or W, 100):
        x = v * W // unit if unit else v
        d.rectangle([x - 13, 0, x + 13, 11], fill=(255, 243, 176, 255)); d.text((x - 11, 0), str(v), fill=(176, 0, 0, 255), font=f)
    return Image.alpha_composite(im.convert("RGBA"), o).convert("RGB")


def ask(job):
    f, mode = job
    h, extra, tool, what, rects = CASE[f]
    im = Image.open(Path(sys.argv[1]) / f).convert("RGB")
    if "r" in mode or "l" in mode:
        im = ruler(im, 1000 if "n" in mode else 0, "l" in mode)
    b = io.BytesIO(); im.save(b, "JPEG", quality=90)
    sysm = prompts.SYSTEM + extra
    if "n" in mode:
        sysm = re.sub(r"Tọa độ là pixel thật của ảnh \d+x\d+;", "Tọa độ theo thang 0..1000 cho mỗi chiều của ảnh (góc trên trái 0,0; góc dưới phải 1000,1000);", sysm)
    if "r" in mode or "l" in mode:
        sysm = sysm.replace("x và y là hai số nguyên riêng.", "x và y là hai số nguyên riêng. Số đỏ nền vàng ở mép ảnh là thước tọa độ do công cụ vẽ" + (", vạch đỏ mờ nằm đúng các mức y đó" if "l" in mode else "") + ".")
    msg = [{"role": "system", "content": sysm},
           {"role": "user", "content": [{"type": "text", "text": "Màn hình hiện tại:"}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}},
                                        {"type": "text", "text": f"Gọi gui đúng một lần, gồm đúng 5 thao tác click, lần lượt vào: {what}."}]}]
    for _ in range(6):
        try:
            r = cl.chat.completions.create(model=M, max_tokens=4000, reasoning_effort="low", messages=msg, tools=[tool])
            break
        except Exception as e:
            time.sleep(15 if "429" in str(e) else 3)
    else:
        return f, mode, None, 0
    hx.Screen.height, tok = h, r.usage.total_tokens
    c = r.choices[0].message.tool_calls
    try:
        acts = [a for a in hx._loads(json.loads(c[0].function.arguments)["actions"]) if a.get("type") != "shot"]
        hx.Screen.scale = 1000 if "n" in mode else 0
        pts = [(a["x"], a["y"]) for a in map(hx._norm, acts)][:5]
    except Exception as e:
        return f, mode, None, tok
    return f, mode, [(x0 <= x <= x1 and y0 <= y <= y1, round(x - (x0 + x1) / 2), round(y - (y0 + y1) / 2)) for (x, y), (x0, y0, x1, y1) in zip(pts, rects)], tok


if __name__ == "__main__":
    n, modes = int(sys.argv[2]), sys.argv[3].split(",")
    total = 0
    for m in modes:      # _norm dùng biến toàn cục nên chạy lần lượt từng chế độ và từng ảnh
        for f in CASE:
            with ThreadPoolExecutor(3) as ex:
                res = list(ex.map(ask, [(f, m)] * n))
            total += sum(r[3] for r in res)
            good = [r[2] for r in res if r[2]]
            hit = sum(p[0] for g in good for p in g); al = sum(len(g) for g in good)
            print(f"{m:3} {f:8} trúng {hit}/{al}, lượt đọc được {len(good)}/{n}", flush=True)
            for i in range(5):
                print("     phần tử", i + 1, "lệch (x,y):", [g[i][1:] for g in good if len(g) > i])
    print("token", total)
