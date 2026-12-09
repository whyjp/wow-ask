"""테스트 전용 가짜 백엔드: WFA 프레임(버퍼에서 내려온 것만)을 보고 슬롯 Data.lua 를 윈도우로 쓴다.

B 의 service.py 가 아니다. 계약 4절 슬롯 형식/윈도우를 최소로 흉내 낸다.
"""
from __future__ import annotations

import os
import re

SLOTS = 256
WINDOW = 12        # 단일 답
WINDOW_MULTI = 48  # ask (25.4 v11.0: B 와 동일, 256 에서 잘림)


def unescape(s: str) -> str:
    return re.sub(r"%([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)


def parse(line: str):
    i = line.find("WFA|1|")
    if i < 0:
        return None
    parts = line[i:].split("|", 5)
    if len(parts) != 6:
        return None
    _, _, sid, seq, kind, payload = parts
    fields = {}
    for kv in payload.split(";") if payload else []:
        k, _, v = kv.partition("=")
        fields[unescape(k)] = unescape(v)
    return {"sid": sid, "seq": int(seq), "kind": kind, "payload": payload, "fields": fields}


def lua_str(s) -> str:
    data = s.encode("utf-8") if isinstance(s, str) else bytes(s)
    out = ['"']
    for b in data:
        if b == 0x5C:
            out.append("\\\\")
        elif b == 0x22:
            out.append('\\"')
        elif b == 0x0A:
            out.append("\\n")
        elif b < 0x20 or b == 0x7F:
            out.append(f"\\{b:03d}")
        else:
            out.append(chr(b))   # latin-1 문자 = 원 바이트 (UTF-8 바이트 그대로 둔다)
    out.append('"')
    return "".join(out)


def lua_val(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {lua_val(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "{ " + ", ".join(lua_val(x) for x in v) + " }"
    return lua_str(v)


def slot_name(n):
    return f"WowAskSlot{n:03d}"


def write_slot(slots_dir, n, rec: dict | None):
    key = f"{n:03d}"
    d = os.path.join(slots_dir, slot_name(n))
    os.makedirs(d, exist_ok=True)
    if rec is None:
        body = '{ status = "empty" }'
    else:
        items = []
        for k, v in rec.items():
            if isinstance(v, bool):
                items.append(f"{k} = {'true' if v else 'false'}")
            elif isinstance(v, (int, float)):
                items.append(f"{k} = {v}")
            elif isinstance(v, list):
                items.append(f"{k} = {{ " + ", ".join(lua_val(x) for x in v) + " }")
            elif isinstance(v, dict):
                items.append(f"{k} = {lua_val(v)}")
            else:
                items.append(f"{k} = {lua_str(v)}")
        body = "{ " + ", ".join(items) + " }"
    src = f'WowAskSlotData = WowAskSlotData or {{}}\nWowAskSlotData["{key}"] = {body}\n'
    tmp = os.path.join(d, "Data.lua.tmp")
    with open(tmp, "wb") as f:
        f.write(src.encode("latin-1"))
    os.replace(tmp, os.path.join(d, "Data.lua"))


def init_slots(slots_dir):
    for n in range(1, SLOTS + 1):
        write_slot(slots_dir, n, None)


class Backend:
    """mode: dict intent -> {delay, status, conf, cached, err} 또는 None(응답 없음)."""

    def __init__(self, modes=None, default=None):
        self.modes = modes or {}
        self.default = default if default is not None else {"delay": 14.0}
        self.pending = []      # (due, slots_dir, start, rec, skip_loaded)
        self.seen = []
        self.resets = 0
        self.awaiting = []     # [{rec, start, ids:set, got:set, sd}]
        self.rpc = []          # RPC 프레임 필드
        self.collect = None    # CP 응답 레코드(계약 27): dict 또는 callable(cp_fields) -> dict|None(응답 없음). qid 는 자동으로 cpid
        self.cp = []           # 받은 CP 필드
        self.sel = None        # SEL 응답 레코드(계약 47): dict 또는 callable(sel_fields) -> dict|None(응답 없음). qid 는 자동으로 sq
        self.sel_seen = []     # 받은 SEL 필드

    def attach(self, m):
        m.on_line.append(self.on_line)
        m.tick_hooks.append(self)

    def next_due(self):
        return min((p[0] for p in self.pending), default=None)

    def tick(self, m):
        due = sorted((p for p in self.pending if p[0] <= m.now_s + 1e-9), key=lambda p: p[0])
        self.pending = [p for p in self.pending if p[0] > m.now_s + 1e-9]
        loaded = {name for _, name in m.slot_loads}
        for _, sd, start, rec, skip in due:
            win = WINDOW_MULTI if rec.get("intent") == "ask" else WINDOW
            self.written = getattr(self, "written", []) + [(start, min(start + win - 1, SLOTS))]
            for n in range(start, min(start + win - 1, SLOTS) + 1):
                if skip and slot_name(n) in loaded:
                    continue
                write_slot(sd, n, rec)

    def on_line(self, m, line):
        f = parse(line)
        if not f or f["kind"] == "PUMP":
            return
        self.seen.append((m.now_s - m.t0, f))
        if f["kind"] == "RPC":
            fl = f["fields"]
            self.rpc.append(fl)
            done_part = fl.get("ok") == "0" or fl.get("part", "1/1").split("/")[0] == fl.get("part", "1/1").split("/")[1]
            for aw in list(self.awaiting):
                if fl.get("id") in aw["ids"] and done_part:
                    aw["got"].add(fl["id"])
                    if aw["got"] >= aw["ids"]:
                        self.awaiting.remove(aw)
                        self.pending.append((m.now_s + 0.3, aw["sd"], aw["start"], aw["rec"], True))
            return
        if f["kind"] == "CP":
            fl = f["fields"]
            self.cp.append(fl)
            rec = self.collect(fl) if callable(self.collect) else self.collect
            if rec is not None:
                rec = dict(rec)
                rec.setdefault("qid", fl["cpid"])
                self.pending.append((m.now_s + 0.3, m.slots_dir, int(fl["slot"]), rec, True))
            return
        if f["kind"] == "SEL":
            fl = f["fields"]
            self.sel_seen.append(fl)
            rec = self.sel(fl) if callable(self.sel) else self.sel
            if rec is not None:
                rec = dict(rec)
                rec.setdefault("status", "sel")
                rec.setdefault("qid", fl["sq"])
                self.pending.append((m.now_s + 0.3, m.slots_dir, int(fl["slot"]), rec, True))
            return
        if f["kind"] == "HELLO":
            init_slots(m.slots_dir)
            self.resets += 1
        elif f["kind"] == "Q":
            fl = f["fields"]
            mode = self.modes.get(fl.get("intent"), self.default)
            if mode is None or mode.get("none"):   # 응답 없음 모드
                return
            rec = {"status": mode.get("status", "ok"), "qid": fl["qid"], "intent": fl.get("intent")}
            if rec["status"] == "ok":
                rec.update({"lines": mode.get("lines", ["첫째 줄: 센진 마을 남쪽 멧돼지", "둘째 줄: \"따옴표\" \\ 역슬래시",
                                                        "셋째 줄"]),
                            "src": mode.get("src", "wowdb guide"), "conf": mode.get("conf", "high"),
                            "cached": mode.get("cached", False), "t": 1796200000, "ms": int(mode.get("delay", 0) * 1000)})
                if "want" in mode:
                    rec["want"] = mode["want"]
                if "extra" in mode:   # 페르소나 거울(pn/ps/pe/pr/pm) 같은 추가 필드
                    rec.update(mode["extra"])
                if "refs" in mode:
                    rec["refs"] = mode["refs"]
            else:
                rec["err"] = mode.get("err", "timeout")
            steps_out = []   # (at, rec) 이 질문의 단계 레코드
            if mode.get("parts"):
                # 1Q-N답(20.2): 단계마다 누적 answers 레코드를 아직 로드되지 않은 윈도우 슬롯에 쓴다
                answers = []
                for step in mode["parts"]:
                    if step.get("qid"):
                        # 다른 질문의 늦은 레코드 흉내: 이 질문의 누적 answers 와 섞지 않는다
                        other = {"status": step["status"], "qid": step["qid"], "intent": fl.get("intent"),
                                 "answers": [{"n": 1, "tier": step.get("tier", "fast"), "lines": step["lines"]}],
                                 "lines": step["lines"], "src": "x", "conf": "high"}
                        self.pending.append((m.now_s + step["at"], m.slots_dir, int(fl["slot"]), other, True))
                        continue
                    if step.get("lines") is not None:
                        answers.append({"n": len(answers) + 1, "tier": step.get("tier", "deep"), "lines": step["lines"],
                                        "refs": step.get("refs", []), "conf": step.get("conf", "high"),
                                        "ms": int(step["at"] * 1000)})
                    latest = answers[-1] if answers else {}
                    r = {"status": step["status"], "qid": step.get("qid", fl["qid"]), "intent": fl.get("intent"),
                         "answers": [dict(a) for a in answers], "total_ms": int(step["at"] * 1000),
                         "tiers_pending": step.get("pending", ["deep"] if step["status"] == "part" else []),
                         "src": "wowdb guide", "conf": latest.get("conf", "high"), "cached": False, "t": 1796200000}
                    if latest:
                        r["lines"] = latest["lines"]
                        r["refs"] = latest["refs"]
                    if step.get("err"):
                        r["err"] = step["err"]
                    for key in ("progress", "steps", "facts", "factrefs", "salvaged", "stall", "el", "hb", "noted"):   # 22.2 / 25.3
                        if key in step:
                            r[key] = step[key]
                    if step.get("no_answers"):
                        r["answers"] = []
                    if step.get("legacy"):
                        r.pop("answers", None)
                    steps_out.append((step["at"], r))
                    self.pending.append((m.now_s + step["at"], m.slots_dir, int(fl["slot"]), r, True))
            hb = mode.get("hb")
            if hb:
                # 25.3 하트비트: every 초마다 윈도우(로드 안 된 칸)에 현재 레코드 + hb/el(+stall) 를 다시 쓴다.
                # until 이후 멈춤(작업 스레드 사망 흉내). 기본 until = 최종 레코드 시각
                last_at = max((a for a, _ in steps_out), default=mode.get("delay", 14.0))
                every, until = hb.get("every", 3.0), hb.get("until", last_at)
                k, t = 0, hb.get("first", 0.5)
                while t < until - 1e-9:
                    k += 1
                    cur = [r for a, r in steps_out if a <= t + 1e-9 and r["status"] == "part"]
                    if cur:
                        r = dict(cur[-1])
                    else:
                        r = {"status": "part", "qid": fl["qid"], "intent": fl.get("intent"), "answers": [],
                             "progress": {"n": hb.get("n", 1), "label": hb.get("label", "자료 확인")}}
                    r["hb"], r["el"] = k, int(t)
                    if hb.get("stall_from") is not None and t >= hb["stall_from"]:
                        r["stall"] = hb.get("stall", "wowdb %d초" % int(t - hb["stall_from"]))
                    self.pending.append((m.now_s + t, m.slots_dir, int(fl["slot"]), r, True))
                    t += every
            if mode.get("parts"):
                return
            if mode.get("calls"):
                call_rec = {"status": "call", "qid": fl["qid"], "calls": mode["calls"]}
                self.pending.append((m.now_s + mode.get("call_delay", 0.5), m.slots_dir, int(fl["slot"]), call_rec, False))
                if not mode.get("no_final"):
                    self.awaiting.append({"rec": rec, "start": int(fl["slot"]), "sd": m.slots_dir,
                                          "ids": {c["id"] for c in mode["calls"]}, "got": set()})
                return
            self.pending.append((m.now_s + mode.get("delay", 14.0), m.slots_dir, int(fl["slot"]), rec, False))
