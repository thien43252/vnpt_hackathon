"""Kiểm phần rút gọn ngữ cảnh và chép trang ảnh bằng model giả, không gọi API: python3 /src/dev/test_context.py (chạy trong thư mục kit)"""
import asyncio, json, re, sys, tempfile, time, types
from pathlib import Path
sys.path.insert(0, ".")
from vharness.agent import VAgent, image_part

A = VAgent.__new__(VAgent); A.by_short, A.read_model = {}, "v-flash"
A.forms, A.wrong, A.refused = {}, "", 0
A.logger = types.SimpleNamespace(warning=print)
call = lambda n: {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{n}{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}} for i in range(4)]}
tool = lambda c: {"role": "tool", "tool_call_id": "x", "content": c}
imgs = lambda k: tool([p for i in range(k) for p in ({"type": "text", "text": f"tệp {i}"}, image_part("AAAA"))])


def reset(*msgs, last=0, sent=0):
    A.messages = [{"role": "system", "content": "s" * 6000}, {"role": "user", "content": "u" * 30000}, *msgs]
    A.limit, A.room, A.last_prompt, A.sent = 44000, 49500, last, sent
total = lambda: sum(map(A.size, A.messages))

# còn chỗ: không đụng vào gì
reset(call(1), tool("a" * 9000)); A.compact(); assert len(A.messages[3]["content"]) == 9000
# một lượt có 4 kết quả rất dài: phải cắt cả lượt mới nhất, kết quả lớn trước, và nói rõ là chưa xem hết
reset(call(1), *[tool("a" * 14000) for _ in range(4)], call(2), *[tool("b" * 14000) for _ in range(4)]); A.compact()
assert total() <= A.room, total()
assert all(len(m["content"]) < 700 for m in A.messages[3:7]) and any("CHƯA được xem" in m["content"] for m in A.messages[8:])
# 7 lần xem ảnh trong một lượt, mỗi lần 6 ảnh
reset(call(1), *[imgs(6) for _ in range(7)]); A.compact()
assert total() <= A.room and any(isinstance(m["content"], list) for m in A.messages[3:]), total()
assert any("CHƯA được xem" in str(m["content"]) for m in A.messages[3:])
# lượt trước báo đã dùng 40K, lượt này thêm 20 ảnh: phải bỏ phần cũ, giữ ảnh mới
reset(call(1), tool("a" * 14000), call(2), tool("a" * 14000), call(3), tool("a" * 14000), call(4), imgs(20), last=40000, sent=8); A.compact()
assert isinstance(A.messages[-1]["content"], list) and len(A.messages[3]["content"]) < 700


async def scans():
    """Model giả bỏ sót trang 5 ở lượt đầu và lỗi mạng một lần: phải tự chép lại cho đủ."""
    tries = {"n": 0}
    async def hx(cmd, req, timeout=0):
        if cmd == "sheets":
            return json.dumps({"scans": 9, "pages": {str(i): ["/app/a.pdf", i, 10] for i in range(1, 11)}, "text": {"10": "trang có sẵn chữ"},
                               "sheets": [{"ids": [1, 2, 3], "file": "x"}, {"ids": [4, 5, 6], "file": "y"}, {"ids": [7, 8, 9], "file": "z"}, ], "skipped": []})
        if cmd == "load":
            return json.dumps(["AAAA"] * len(req["files"]))
        A.saved = req
        return "ĐÃ LƯU"
    async def fake(limit, hedge=5, **kw):
        tries["n"] += 1
        ids = [int(i) for i in re.findall(r"\[\[(\d+)\]\]", kw["messages"][1]["content"][-1]["text"])]
        if tries["n"] == 1:
            import httpx, openai
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://x"))
        if tries["n"] == 2:
            ids.remove(5)
        text = "\n".join(f"[[{i}]]\nnội dung {i} [✓]" for i in ids)
        return types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])
    A._hx, A.call, A.steps, A.side, A.model = hx, fake, [], [], "v-flash"
    A.t0, A.budget, A.n_in, A.n_out = time.monotonic(), 570, 0, 0
    out = await A.scan(["/app"])
    assert "ĐÃ LƯU" in out and "CHƯA chép được" not in out, out
    assert A.saved["text"]["5"] == "nội dung 5 [✓]" and len(A.saved["text"]) == 10 and len(A.side) == 2, (A.saved, len(A.side))
asyncio.run(scans())


async def notes():
    """Hai lượt đọc khác nhau, một lượt bỏ sót dòng, một lần 429, rồi mọi lời gọi đều lỗi."""
    import httpx, openai
    bad = lambda code: openai.APIStatusError("x", response=httpx.Response(code, request=httpx.Request("POST", "http://x")), body=None)
    n, saved = {"n": 0}, {}
    async def hx(cmd, req, timeout=0):
        assert cmd == "save"; saved[req["path"]] = req["data"]; return ""
    async def fake(limit, hedge=5, **kw):
        n["n"] += 1
        me, text = n["n"], kw["messages"][0]["content"]
        listed = dict(re.findall(r"^(\d+)\. (.+)$", text.split("<ghi_chu>")[1].split("</ghi_chu>")[0], re.M))
        if me == 1:
            raise bad(500)
        out = []
        for i, t in listed.items():
            if t == "sót" and me == 2:
                continue
            tag = "HUY" if t.startswith("hủy") or (t == "lạ" and me != 3) else "CON"
            out.append(f"| {i} | có dấu | {tag} |" if me == 2 else f"{i}. | vì thế | **{tag}**")
        return types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(message=types.SimpleNamespace(content="Kết quả:\n" + "\n".join(out)))])
    A._hx, A.call, A.steps, A.side, A.model, A.asked = hx, fake, [], [], "v-swift", 0
    A.t0 = time.monotonic()
    A.record_agent = lambda r, calls, results, kind: A.side.append(kind)
    out = await A.classify("quy định {x}", ["HUY", "CON"], ["hủy rồi", "sót", "lạ", "xuống\ndòng", "", "sót"])
    got = saved["/tmp/phan_loai_1.json"]
    assert got == {"hủy rồi": "HUY", "sót": "CON", "lạ": "HUY", "xuống\ndòng": "CON"}, got
    assert n["n"] == 4 and out.count("KHÔNG THỐNG NHẤT") == 1 and "CHƯA phân loại" not in out and len(A.side) == 3, (n, out)
    async def dead(limit, hedge=5, **kw):
        raise bad(400)
    A.call = dead
    out = await A.classify("q", ["HUY", "CON"], ["a", "b"])
    assert saved["/tmp/phan_loai_2.json"] == {} and "CHƯA phân loại được" in out, out
    A.t0 -= 560      # hết giờ: trả về ngay, không treo
    t = time.monotonic(); out = await A.classify("q", ["HUY", "CON"], ["a"]); assert "CHƯA phân loại được" in out and time.monotonic() - t < 1
asyncio.run(notes())

async def ending(states, review, left=400):
    """Vòng lặp chỉ gọi finish: trả về nội dung harness đáp lại ở từng lần."""
    said, box = [], list(states)
    async def query():
        c = types.SimpleNamespace(id="f", type="function", function=types.SimpleNamespace(name="finish", arguments='{"summary": "xong"}'))
        return types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(finish_reason="tool_calls", message=types.SimpleNamespace(content="", reasoning_content=None, tool_calls=[c]))])
    async def state(want=()):
        assert list(want) == ["/app/output/kho/", "/app/output/a.json"], want
        return box.pop(0) if len(box) > 1 else box[0]
    async def rev(instruction, output): return review
    A.query, A.state, A.review, A.verify, A.gui_base, A.messages = query, state, rev, True, None, []
    A.record_agent = lambda r, calls, results, kind="main": said.append(str(results[0][2])[:60])
    A.budget, A.t0 = 570, time.monotonic() - (570 - left)
    await A.loop("Ghi `/app/output/kho/<tên>/...` và `/app/output/a.json`. Kết quả ở /app/output/.")
    return said
run = lambda *a, **k: asyncio.run(ending(*a, **k))
lost = "!! CHƯA CÓ: đề bài nêu /app/output/kho/ nhưng chưa có tệp nào trong đó"
r = run([lost, "đủ"], ""); assert len(r) == 2 and "Chưa kết thúc" in r[0] and lost[3:30] in r[0] and r[1] == "Đã kết thúc.", r      # quên một kết quả: nhắc rồi mới soát
r = run([lost], ""); assert len(r) == 2 and r[1] == "Đã kết thúc.", r      # đúng là không có gì để ghi: lần sau cho qua
r = run(["đủ"], None); assert len(r) == 2 and "tự kiểm tra" in r[0] and r[1] == "Đã kết thúc.", r      # người soát bị cắt: tự kiểm một lượt
r = run(["đủ"], None, left=100); assert r == ["Đã kết thúc (không soát được)."], r


async def gate():
    """Tệp sai khung lúc sắp hết giờ (không còn giờ soát): phải bị giữ lại, sửa xong mới kết thúc, và không giữ quá 2 lần."""
    from vharness import shape
    done = lambda name, args: types.SimpleNamespace(choices=[types.SimpleNamespace(finish_reason="tool_calls", message=types.SimpleNamespace(content="", reasoning_content="",
        tool_calls=[types.SimpleNamespace(id="c", type="function", function=types.SimpleNamespace(name=name, arguments=json.dumps(args)))]))])
    for replies, files, want in [
        (["bash", "finish", "bash", "finish"], ['[{"ma": "X"}]', '[{"ma": "X"}]', '{"ds": [{"ma": "X"}]}', '{"ds": [{"ma": "X"}]}'], 4),
        (["finish"] * 5, ["[]"] * 5, 3),      # model khăng khăng giữ: vẫn được kết thúc
        (["finish"], ['{"ds": []}'], 1),
    ]:
        turn = {"n": 0}
        async def query():
            turn["n"] += 1
            name = replies[turn["n"] - 1]
            return done(name, {"command": "echo > output/answer.json"} if name == "bash" else {})
        async def run(cmd, **kw):
            head = "head -c" in cmd
            return types.SimpleNamespace(stdout=files[turn["n"] - 1] if head else "", stderr="", return_code=0)
        A.query, A.env, A.gui_base, A.verify = query, types.SimpleNamespace(exec=run), None, True
        A.record_agent = lambda *a, **k: None
        A.messages, A.wrong, A.refused, A.cut = [], "", 0, False
        A.forms = shape.templates('ghi `/app/output/answer.json`:\n\n```json\n{"ds": [{"ma": "<mã>"}]}\n```\nDanh sách rỗng ghi `[]`.')
        A.t0, A.budget = time.monotonic() - 520, 570      # còn 50 giây
        await A.loop("đề")
        assert turn["n"] == want, (turn["n"], want, A.messages)
        if replies[0] == "bash":
            assert "thiếu" not in A.messages[1]["content"] and "danh sách" in A.messages[1]["content"], A.messages[1]
asyncio.run(gate())
print("OK")
