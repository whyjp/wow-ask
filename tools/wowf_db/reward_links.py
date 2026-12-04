"""수동 퀘스트 보상 연결(override_policy.json 의 quest_reward_manual_link). 표준 라이브러리만 쓴다.

QuestieDB 의 questRewards(아이템 → 보상 퀘스트) 역색인에 없는 보상을 사용자가 승인한 목록(quest_reward_links.json)대로 더한다.
- 더하기만 한다(합집합). 다른 퀘스트의 보상과 기존 보상은 건드리지 않는다.
- quests.reward_items 와 items.quest_rewards 양쪽에 반영하고, 바뀐 것은 감사 표 value_overrides 에 남긴다.
- 다시 실행해도 같은 결과. 파이프라인 마지막(제목 사이드카 다음, 감사 동기화 앞)에서 호출한다."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import overrides as OV

HERE = Path(__file__).resolve().parent
LINKS_PATH = HERE / "quest_reward_links.json"
POLICY_ID = "quest_reward_manual_link"
SOURCE = "QuestieDB questRewards 역색인"
WINNER = "tools/wowf_db/quest_reward_links.json (사용자 승인)"


def read_links(path: Path = LINKS_PATH) -> list[dict]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for lk in d.get("links", []):
        if not (isinstance(lk.get("quest_id"), int) and lk.get("item_ids") and all(isinstance(i, int) for i in lk["item_ids"])):
            raise ValueError(f"보상 연결 형식 오류: {lk}")
        if lk.get("decided_by") != "user" or not lk.get("reason"):
            raise ValueError(f"보상 연결에는 decided_by=user 와 reason 이 필요하다: {lk.get('quest_id')}")
        out.append(lk)
    return out


def _ids(s) -> list[int]:
    try:
        v = json.loads(s) if s else []
    except ValueError:
        return []
    return [int(x) for x in v if isinstance(x, int)] if isinstance(v, list) else []


def apply(db_path: Path, path: Path = LINKS_PATH, log=print) -> dict:
    """links 를 DB 에 더한다. 반환: {linked: 퀘스트 수, items_updated, missing: [...]}."""
    db_path = Path(db_path)
    if not db_path.is_file():
        return {"skipped": "DB 없음"}
    if not Path(path).is_file():
        return {"skipped": f"연결 파일 없음({Path(path).name})"}
    links = read_links(path)
    con = sqlite3.connect(str(db_path))
    out = {"linked": 0, "items_updated": 0, "missing": []}
    try:
        with con:
            OV.ensure_table(con)
            bid = OV.build_id(con)
            con.execute("DELETE FROM value_overrides WHERE policy_id=?", (POLICY_ID,))
            for lk in links:
                qid = lk["quest_id"]
                row = con.execute("SELECT reward_items FROM quests WHERE id=?", (qid,)).fetchone()
                if row is None:
                    out["missing"].append(f"quest {qid}")
                    continue
                have = _ids(row[0])
                present = {r[0] for r in con.execute(
                    "SELECT id FROM items WHERE id IN (%s)" % ",".join("?" * len(lk["item_ids"])), lk["item_ids"])}
                add = [i for i in lk["item_ids"] if i in present]
                out["missing"] += [f"item {i}" for i in lk["item_ids"] if i not in present]
                new = sorted(set(have) | set(add))
                con.execute("UPDATE quests SET reward_items=? WHERE id=?", (json.dumps(new), qid))
                before = sorted(set(have) - set(add))       # 이 연결이 없을 때의 값(다시 실행해도 같다)
                if new != before:
                    con.execute("INSERT INTO value_overrides VALUES(?,?,?,?,?,?,?,?,?,?)",
                                ("quests", qid, "reward_items", json.dumps(before), SOURCE, json.dumps(new), WINNER,
                                 POLICY_ID, bid, lk.get("note")))
                    out["linked"] += 1
                for iid in add:
                    qr = _ids(con.execute("SELECT quest_rewards FROM items WHERE id=?", (iid,)).fetchone()[0])
                    nq = sorted(set(qr) | {qid})
                    con.execute("UPDATE items SET quest_rewards=? WHERE id=?", (json.dumps(nq), iid))
                    if nq != sorted(set(qr) - {qid}):
                        con.execute("INSERT INTO value_overrides VALUES(?,?,?,?,?,?,?,?,?,?)",
                                    ("items", iid, "quest_rewards", json.dumps(sorted(set(qr) - {qid})), SOURCE,
                                     json.dumps(nq), WINNER, POLICY_ID, bid, lk.get("note")))
                        out["items_updated"] += 1
    finally:
        con.close()
    log(f"reward_links: 퀘스트 {out['linked']}건, 아이템 {out['items_updated']}건, 없음 {out['missing']}")
    return out
