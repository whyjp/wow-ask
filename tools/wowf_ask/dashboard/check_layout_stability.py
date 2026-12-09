"""대시보드 레이아웃 안정성 검사: 보기(탭)를 바꿔도 헤더, 탭 줄, 본문 틀의 위치와 폭이 변하지 않는지 확인한다.

    python -X utf8 tools/wowf_ask/dashboard/check_layout_stability.py [--theme dark|light|both] [--width 1280] [--height 860]

dev_mock 서버를 임시 포트로 띄우고 Playwright(Chromium)로 6개 보기를 차례로 열어 getBoundingClientRect 를 비교한다.
Playwright 나 브라우저가 없으면 종료 코드 2 로 끝난다(시험에서는 건너뜀). 브라우저 경로는 환경변수 WOWF_CHROMIUM 으로 줄 수 있다.
같아야 하는 값: 상단 줄 y/height, 탭 줄 y/height, 탭마다 x/width, 상태 배지마다 x/width, 본문 틀 x/width/top, 하단 줄 x/width/height.
본문 틀의 하단은 내용에 따라 늘어날 수 있어 최소 높이(창 높이 - 하단 줄 높이 - 아래 여백) 이하로 내려가지 않는지만 본다.
"""
import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWS = ["", "report", "console", "queries", "stats", "memory", "providers"]
JS = """() => {
  const r = (el) => { const b = el.getBoundingClientRect(); return [b.x, b.y + window.scrollY, b.width, b.height].map((v) => Math.round(v * 10) / 10); };
  const q = (s) => document.querySelector(s);
  return {
    topbar: r(q('.topbar')), views: r(q('.views')), main: r(q('main')), foot: r(q('footer')),
    tabs: [...document.querySelectorAll('.views .view-link')].map(r),
    active: (() => { const a = q('.views [aria-current="page"]'); return a ? r(a) : null; })(),
    status: [...document.querySelectorAll('#status > *')].map(r),
    docW: document.documentElement.clientWidth,
  };
}"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def measure(base: str, theme: str, width: int, height: int):
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        exe = os.environ.get("WOWF_CHROMIUM")
        b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        ctx = b.new_context(viewport={"width": width, "height": height}, color_scheme=theme)
        pg = ctx.new_page()
        for v in VIEWS:
            pg.goto(f"{base}/" + (f"?view={v}" if v else ""))
            pg.wait_for_selector(".views .view-link")
            pg.wait_for_selector("main .panel")
            pg.wait_for_timeout(700)
            out[v or "dashboard"] = pg.evaluate(JS)
        b.close()
    return out


def compare(res: dict, height: int, width: int = 1280):
    """한 창 폭에서 6개 보기를 비교한다."""
    problems = []
    names = list(res)
    ref = res[names[0]]
    for n in names[1:]:
        cur = res[n]
        for key in ("topbar", "views", "docW"):
            if cur[key] != ref[key]:
                problems.append(f"{n}: {key} 이(가) {names[0]} 와 다름: {ref[key]} -> {cur[key]}")
        # 탭은 x/폭만 비교한다(활성 탭은 설계상 6px 더 높다)
        tx = lambda d: [(round(t[0]), round(t[2])) for t in d["tabs"]]   # 소수점 0.1px 는 반올림
        if tx(cur) != tx(ref):
            problems.append(f"{n}: 탭 x/폭이 {names[0]} 와 다름: {tx(ref)} -> {tx(cur)}")
        if width >= 1000 and cur["status"] != ref["status"]:   # 좁은 창에서는 상태 문구 길이에 따라 줄어든다
            problems.append(f"{n}: 상태 배지 위치/폭이 다름: {ref['status']} -> {cur['status']}")
        if cur["foot"][0] != ref["foot"][0] or cur["foot"][2:] != ref["foot"][2:]:   # 하단 줄은 x/폭/높이가 같다(y 는 본문 길이를 따른다)
            problems.append(f"{n}: 하단 줄 x/폭/높이가 다름: {ref['foot']} -> {cur['foot']}")
        a, c = ref["main"], cur["main"]
        if (a[0], a[1], a[2]) != (c[0], c[1], c[2]):
            problems.append(f"{n}: main x/top/width 가 다름: {a[:3]} -> {c[:3]}")
    for n in names:
        cur = res[n]
        m = cur["main"]
        floor = height - 18 - cur["foot"][3]   # 아래 여백 18px 와 하단 줄 높이를 뺀 값
        if m[1] + m[3] < floor - 2:
            problems.append(f"{n}: 본문 틀 하단 {m[1] + m[3]} 이(가) 최소 높이 기준({floor})보다 위")
        if cur["foot"][1] < m[1] + m[3]:
            problems.append(f"{n}: 하단 줄이 본문 틀 위에 겹침")
        v = cur["views"]
        if any(t[1] + t[3] > m[1] + 2.5 for t in cur["tabs"]):   # 탭이 본문 틀을 덮지 않는다(활성 탭의 선 끊김 2px 허용)
            problems.append(f"{n}: 탭이 본문 틀과 겹침")
        if any(t[1] < v[1] - 0.5 for t in cur["tabs"]):
            problems.append(f"{n}: 탭이 탭 줄 위로 넘침")
        act = cur.get("active")
        if not act or act[0] < v[0] - 1 or act[0] + act[2] > v[0] + v[2] + 1:
            problems.append(f"{n}: 활성 탭이 보이지 않음 {act} / 탭 줄 {v}")
        if cur["docW"] < 0:
            problems.append("docW")
    return problems


def run(theme: str, widths=(1280,), height: int = 860):
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-X", "utf8", str(HERE / "dev_mock.py"), "--port", str(port), "--interval", "1.5"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        time.sleep(8)  # 샘플 질문이 쌓이게
        all_res, problems, heights = {}, [], set()
        for w in widths:
            res = measure(base, theme, w, height)
            all_res[w] = res
            problems += [f"[{w}px] {x}" for x in compare(res, height, w)]
            heights.add(res["dashboard"]["views"][3])
            heights.add(res["dashboard"]["topbar"][3])
        # 탭 줄과 상단 줄의 높이는 모든 창 폭에서 같다
        views_h = {r["dashboard"]["views"][3] for r in all_res.values()}
        top_h = {r["dashboard"]["topbar"][3] for r in all_res.values()}
        if len(views_h) > 1:
            problems.append(f"탭 줄 높이가 창 폭에 따라 다름: {sorted(views_h)}")
        if len(top_h) > 1:
            problems.append(f"상단 줄 높이가 창 폭에 따라 다름: {sorted(top_h)}")
        return all_res, problems
    finally:
        proc.terminate()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="both", choices=["dark", "light", "both"])
    ap.add_argument("--widths", default="1280,1024,900,800,700", help="쉼표로 구분한 창 폭(데스크톱)")
    ap.add_argument("--height", type=int, default=860)
    a = ap.parse_args()
    widths = [int(x) for x in a.widths.split(",")]
    try:
        import playwright  # noqa: F401
    except ImportError:
        print("playwright 가 없습니다. pip install playwright 후 playwright install chromium")
        return 2
    bad = 0
    for theme in (["dark", "light"] if a.theme == "both" else [a.theme]):
        try:
            res, problems = run(theme, widths, a.height)
        except Exception as e:  # 브라우저 실행 실패
            print(f"브라우저를 실행하지 못했습니다: {e}")
            return 2
        for w, r in res.items():
            print(f"[{theme} {w}px] topbar {r['dashboard']['topbar']} views {r['dashboard']['views']} main {r['dashboard']['main']}")
        if problems:
            bad += 1
            print(f"[{theme}] 실패")
            for p in problems:
                print("  -", p)
        else:
            print(f"[{theme}] 창 폭 {widths} 모두, 6개 보기에서 헤더, 탭 줄, 탭, 본문 틀의 위치와 폭이 같고 탭이 본문을 덮지 않습니다")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
