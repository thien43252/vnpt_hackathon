"""Sau một cú bấm trượt, cú bấm kế tiếp có trúng không? So phản hồi của hai bản hx.py.
python miss_eval.py <thư mục ảnh> <số lượt> <tên=đường dẫn hx.py> ..."""
import base64, importlib.util, io, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
sys.argv, args = [sys.argv[0], sys.argv[1], "1", "px"], sys.argv[:]
from click_eval import CASE, M, cl, prompts
# ảnh, mục cần bấm, khung thật của mục, điểm bấm trượt
ONLY = slice(int(os.environ.get("TU", 0)), None)
MISS = [("x11.png", "nút 'Lưu đáp án'", (781, 719, 886, 746), (845, 768)), ("x11.png", "ô nhập 'Tỷ suất lợi nhuận năm 2026'", (1000, 626, 1256, 647), (1133, 681)),
        ("web.jpg", "ô chọn TT của dòng PC-4526", (997, 402, 1043, 424), (1020, 397)), ("web.jpg", "nút 'Áp dụng'", (256, 251, 341, 277), (298, 289))]


def load(path):
    s = importlib.util.spec_from_file_location(Path(path).stem + str(abs(hash(path))), path)
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
    return m


def feedback(hx, im, at):
    sc = hx.Screen.__new__(hx.Screen); sc.shots, sc.notes = [], []
    out = hx.missed(sc, im, (*at, im))
    return "; ".join(sc.notes), [*sc.shots, ("màn hình hiện tại", out)]


def uri(im):
    b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=90)
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}}


def ask(job):
    hx, (f, what, box, at) = job
    h, extra, tool = CASE[f][:3]
    im = Image.open(Path(args[1]) / f).convert("RGB")
    note, shots = feedback(hx, im, at)
    parts = [{"type": "text", "text": note}]
    for t, i in shots:
        parts += [{"type": "text", "text": f"[{t}]"}, uri(i)]
    msg = [{"role": "system", "content": prompts.SYSTEM + extra},
           {"role": "user", "content": [{"type": "text", "text": "Màn hình hiện tại:"}, uri(im), {"type": "text", "text": f"Việc duy nhất còn lại: bấm vào {what}. Gọi gui ngay."}]},
           {"role": "assistant", "content": f"Tôi bấm vào {what}.", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "gui", "arguments": json.dumps({"actions": [{"type": "click", "x": at[0], "y": at[1]}]})}}]},
           {"role": "tool", "tool_call_id": "c1", "content": parts}]
    for _ in range(6):
        try:
            r = cl.chat.completions.create(model=M, max_tokens=4000, reasoning_effort="low", messages=msg, tools=[tool])
            break
        except Exception as e:
            err = str(e)[:150]
            time.sleep(15 if "429" in str(e) else 3)
    else:
        return err, 0
    c = r.choices[0].message.tool_calls
    try:
        a = next(a for a in hx._loads(json.loads(c[0].function.arguments)["actions"]) if "click" in a.get("type", ""))
        hx.Screen.height = h
        a = hx._norm(a)
        return (box[0] <= a["x"] <= box[2] and box[1] <= a["y"] <= box[3], a["x"] - at[0], a["y"] - at[1]), r.usage.total_tokens
    except Exception as e:
        return "không có click: " + str(c and c[0].function.arguments)[:120], r.usage.total_tokens


if __name__ == "__main__":
    total = 0
    for spec in args[3:]:
        name, path = spec.split("=")
        hx = load(path)
        for case in MISS[ONLY]:
            with ThreadPoolExecutor(3) as ex:
                res = list(ex.map(ask, [(hx, case)] * int(args[2])))
            total += sum(t for _, t in res)
            good = [r for r, _ in res if isinstance(r, tuple)]
            need = (round((case[2][1] + case[2][3]) / 2) - case[3][1])
            print(f"{name:5} {case[1][:34]:34} trúng {sum(g[0] for g in good)}/{len(res)} | cần dời y {need:+}, đã dời (x,y)", [g[1:] for g in good], [r for r, _ in res if not isinstance(r, tuple)], flush=True)
    print("token", total)
