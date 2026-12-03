"""역량 질문 평가 보고서(단일 정적 HTML). 외부 리소스 없음, 인라인 CSS/JS, 인라인 style 속성 없음.

    python -X utf8 tools/wowf_ask/bench/eval_report_html.py                    # <평가 루트>/report.html
    python -X utf8 tools/wowf_ask/bench/eval_report_html.py --with-answers     # 최근 답 원문 포함(공유 주의)

실행이 하나도 없어도 전체 문항 리스트는 보인다. --with-answers 가 없으면 답 원문과 심사 인용(evidence)은 HTML 에 아예 넣지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent
if str(BENCH) not in sys.path:
    sys.path.insert(0, str(BENCH))

import eval_common as C  # noqa: E402
import eval_score as SC  # noqa: E402


def state_summary(item: dict) -> str:
    p = item.get("profile") or {}
    head = f"{p.get('race')}/{p.get('faction')} {p.get('class')} {p.get('level')}"
    zone = (p.get("meta") or {}).get("zone")
    parts = [head + (f", {zone}" if zone else "")]
    st = item.get("state") or {}
    for k, v in st.items():
        if k == "note":
            continue
        if k == "talents" and isinstance(v, dict):
            sp = ", ".join(f"{a} {b}" for a, b in (v.get("spent") or {}).items())
            parts.append(f"특성 {sp}, 미사용 {v.get('unused', 0)}")
        elif k == "money":
            parts.append(f"소지금 {int(v) // 10000}골드")
        elif isinstance(v, list):
            ph = any(isinstance(x, (str, dict)) and "러너가 채움" in json.dumps(x, ensure_ascii=False) for x in v)
            parts.append(f"{k} {len(v)}건" + (" (러너가 채움)" if ph else ""))
        else:
            parts.append(f"{k}")
    return "; ".join(parts)


def load_runs(root: Path, baseline: str | None = None) -> list:
    rows = SC.read_history(root)
    base = SC.pick_baseline(rows, baseline)
    for r in rows:
        r["comparable"] = base is None or (r.get("set_hash"), r.get("scorer"), r.get("judge_model")) == \
            (base.get("set_hash"), base.get("scorer"), base.get("judge_model"))
    return rows


def build_data(st: dict, root: Path, with_answers: bool = False, baseline: str | None = None) -> dict:
    runs = load_runs(root, baseline)
    b = SC.pick_baseline(runs, baseline)
    base_tag = b["tag"] if b else None
    latest_tag = runs[-1]["tag"] if runs else None
    scores, details, answers = {}, {}, {}
    for r in runs:
        tag = r["tag"]
        sp = root / tag / "scores.json"
        if not sp.is_file():
            continue
        try:
            sd = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for qid, q in (sd.get("questions") or {}).items():
            scores.setdefault(qid, {})[tag] = {"mean": q.get("mean"), "sd": q.get("sd"), "n": q.get("n"), "C": q.get("C")}
        for row in sd.get("rows") or []:
            if row.get("rep", 0) != 0:
                continue
            det = {"tag": tag, "total": row.get("total"), "parts": row.get("parts"), "error": row.get("error"),
                   "skipped": row.get("skipped"), "ms": row.get("ms"), "cost_usd": row.get("cost_usd"),
                   "checks": [{k: c.get(k) for k in ("id", "type", "by", "verdict", "pass", "score", "reason")
                               + (("evidence",) if with_answers else ())} for c in row.get("checks") or []],
                   # 형식 위반 사유에는 답 조각이 들어가므로 답 포함 보고서에서만 싣는다
                   "format": [{"id": f.get("id"), "pass": f.get("pass"),
                               "reason": f.get("reason") if with_answers else ("" if f.get("pass") else "위반")}
                              for f in row.get("format") or []]}
            details[SC.rkey(row)] = det           # 이력 순서대로 덮어써서 그 문항이 들어간 가장 최근 실행이 남는다
        if with_answers:
            rp = root / tag / "results.json"
            try:
                rd = json.loads(rp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rd = {}
            for row in rd.get("rows") or []:
                if row.get("rep", 0) == 0 and row.get("lines"):
                    answers[SC.rkey(row)] = {"tag": tag, "lines": row["lines"], "conf": row.get("conf"),
                                          "calls": list(dict.fromkeys(c.split("__")[-1] for c in row.get("calls") or []))}
    qs = []
    for it in st["questions"]:
        k = it["key"]
        q = {"key": k, "id": it["id"], "category": it["category"], "cat": SC.cat_key(it["category"]), "difficulty": it["difficulty"],
             "split": it["split"], "question": it["question"], "state": state_summary(it), "needs": it["needs"],
             "checks": it["checks"], "expected_gap": it.get("expected_gap"), "source": it.get("source"),
             "scores": scores.get(k, {}), "detail": details.get(k)}
        # 문항마다 최근 = 그 문항이 들어간 가장 최근 실행, 기준선 = 기준선 실행(없으면 그 문항이 들어간 첫 실행)
        have = [r["tag"] for r in runs if r["tag"] in q["scores"]]
        q["latest"] = {"tag": have[-1], **q["scores"][have[-1]]} if have else None
        bt = base_tag if base_tag in q["scores"] else (have[0] if have else None)
        q["base"] = {"tag": bt, **q["scores"][bt]} if bt else None
        if with_answers and k in answers:
            q["answer"] = answers[k]
        qs.append(q)
    return {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "set": {"name": st["path"].name, "prefix": st["prefix"], "hash": st["hash"], "n": len(st["questions"])},
            "with_answers": with_answers, "runs": runs, "baseline": base_tag, "latest": latest_tag, "questions": qs,
            "weights": {"C": SC.W_CHECKS, "G": SC.W_GROUND, "F": SC.W_FORMAT, "L": SC.W_LAT, "K": SC.W_COST}}


def embed_json(obj) -> str:
    """<script type=application/json> 안에 넣을 JSON. '<' 를 이스케이프해 </script> 탈출을 막는다."""
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


CSS = r"""
:root{--bg:#f7f7f5;--panel:#ffffff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e2e2dc;--accent:#2f6fdf;--dev:#2f6fdf;--hold:#d9822b;
--base:#9a9a92;--good:#1f8a4c;--bad:#c23b33;--mid:#b8860b;--chip:#efefea}
@media (prefers-color-scheme:dark){:root{--bg:#151513;--panel:#1e1e1c;--ink:#ecece6;--mute:#9b9b94;--line:#33332f;--accent:#6fa0ff;
--dev:#6fa0ff;--hold:#f0a35a;--base:#77776f;--good:#4cc17d;--bad:#ef6b62;--mid:#e0b545;--chip:#2a2a27}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Pretendard","Malgun Gothic",system-ui,sans-serif}
header{padding:20px 28px 8px}h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:0 0 10px}.mute{color:var(--mute)}
main{padding:0 28px 40px;display:grid;gap:16px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:16px}
.cards{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.card .v{font-size:26px;font-weight:600}.card .k{color:var(--mute);font-size:12px}
.delta-up{color:var(--good)}.delta-down{color:var(--bad)}.row2{display:grid;grid-template-columns:3fr 2fr;gap:16px}
svg{display:block;width:100%;height:auto}.axis{stroke:var(--line);stroke-width:1}.axis-t{fill:var(--mute);font-size:11px}
.ln-dev{stroke:var(--dev);fill:none;stroke-width:2}.ln-hold{stroke:var(--hold);fill:none;stroke-width:2}.ln-all{stroke:var(--base);fill:none;stroke-width:1.5;stroke-dasharray:4 3}
.pt-dev{fill:var(--dev)}.pt-hold{fill:var(--hold)}.pt-all{fill:var(--base)}.hit{fill:transparent;cursor:pointer}.hit:hover{fill:var(--chip);opacity:.5}
.bar-base{fill:var(--base)}.bar-new{fill:var(--accent)}.legend{display:flex;gap:14px;font-size:12px;color:var(--mute);margin-top:6px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}.sw-dev{background:var(--dev)}.sw-hold{background:var(--hold)}
.sw-all{background:var(--base)}.sw-base{background:var(--base)}.sw-new{background:var(--accent)}
#tip{min-height:42px;font-size:13px;border-top:1px dashed var(--line);margin-top:8px;padding-top:6px}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px}.filters select,.filters input{background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:5px 8px;font:inherit}
table{width:100%;border-collapse:collapse}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{font-size:12px;color:var(--mute);cursor:pointer;user-select:none;white-space:nowrap}th.sorted::after{content:" ▾"}th.sorted.asc::after{content:" ▴"}
tbody tr{cursor:pointer}tbody tr:hover{background:var(--chip)}tr.sel{background:var(--chip)}
.q{max-width:340px}.small{font-size:12px;color:var(--mute)}.num{text-align:right;font-variant-numeric:tabular-nums}
.chip{display:inline-block;background:var(--chip);border-radius:10px;padding:0 7px;margin:1px 2px 1px 0;font-size:11px}
.s-hi{color:var(--good);font-weight:600}.s-mid{color:var(--mid);font-weight:600}.s-lo{color:var(--bad);font-weight:600}
#detail{display:none}#detail.open{display:block}.ok{color:var(--good)}.ng{color:var(--bad)}.uc{color:var(--mid)}
.ans{background:var(--chip);border-radius:6px;padding:8px 10px;white-space:pre-wrap}.warn{color:var(--bad)}
.kv{display:grid;grid-template-columns:120px 1fr;gap:4px 10px}
"""

JS = r"""
const D=JSON.parse(document.getElementById('data').textContent);
const $=s=>document.querySelector(s);const NS='http://www.w3.org/2000/svg';
function el(t,a,txt){const e=document.createElement(t);if(a)for(const k in a)e.setAttribute(k,a[k]);if(txt!=null)e.textContent=txt;return e}
function sv(t,a){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);return e}
function f1(v){return v==null?'-':(+v).toFixed(1)}
function cls(v){return v==null?'':v>=70?'s-hi':v>=40?'s-mid':'s-lo'}
const runs=D.runs,base=runs.find(r=>r.tag===D.baseline),last=runs.find(r=>r.tag===D.latest);
function lastWith(k){for(let i=runs.length-1;i>=0;i--){if(runs[i][k]!=null)return runs[i]}return null}
const lastDev=lastWith('dev'),lastHold=lastWith('holdout'),lastAll=[...runs].reverse().find(r=>r.split==null||r.split==='all')||last;
function card(k,v,d){const c=el('div',{class:'panel card'});c.append(el('div',{class:'k'},k));const vv=el('div',{class:'v'},v);c.append(vv);
 if(d!=null){const s=el('div',{class:d>=0?'delta-up':'delta-down'},(d>=0?'+':'')+d.toFixed(1)+' 기준선 대비');c.append(s)}return c}
(function summary(){const box=$('#cards');
 const dd=(lastDev&&base&&base.dev!=null&&lastDev!==base)?lastDev.dev-base.dev:null;
 const dh=(lastHold&&base&&base.holdout!=null&&lastHold!==base)?lastHold.holdout-base.holdout:null;
 box.append(card('최근 전체 실행',lastAll?f1(lastAll.mean):'-'),card('최근 dev'+(lastDev?' ('+lastDev.tag+')':''),lastDev?f1(lastDev.dev):'-',dd),
  card('최근 holdout'+(lastHold?' ('+lastHold.tag+')':''),lastHold?f1(lastHold.holdout):'-',dh),
  card('실행 수',String(runs.length)),card('문항 수',String(D.set.n)));
 const m=$('#meta');m.textContent=`세트 ${D.set.name} (${D.set.hash}) · 기준선 ${D.baseline||'없음'} · 최근 ${D.latest||'없음'}`+(last?` · 최근 변경: ${last.note||'-'}`:'')+` · 생성 ${D.generated_utc}`;
 if(last&&last.invalid){$('#warn').textContent=`최근 실행 ${last.tag}는 무효(환경 오류 다수): 인프라 오류 제외 ${last.n_infra}문항, 평균은 n=${last.n} 기준.`}
 else if(last&&!last.comparable){$('#warn').textContent='최근 실행은 기준선과 세트 해시, 채점기 판 또는 심사 모델이 달라 직접 비교할 수 없다.'}})();
(function chart(){const box=$('#chart');if(!runs.length){box.append(el('p',{class:'mute'},'아직 실행 이력이 없다.'));return}
 const W=640,H=240,L=36,R=12,T=12,B=28,n=runs.length;const x=i=>n===1?(L+W-R)/2:L+i*(W-L-R)/(n-1),y=v=>T+(100-v)*(H-T-B)/100;
 const s=sv('svg',{viewBox:`0 0 ${W} ${H}`,role:'img','aria-label':'실행별 평균 점수'});
 for(const g of [0,25,50,75,100]){s.append(sv('line',{x1:L,x2:W-R,y1:y(g),y2:y(g),class:'axis'}));const t=sv('text',{x:4,y:y(g)+4,class:'axis-t'});t.textContent=g;s.append(t)}
 for(const [key,c] of [['mean','all'],['dev','dev'],['holdout','hold']]){const pts=runs.map((r,i)=>r[key]==null?null:[x(i),y(r[key])]);
  let d='';pts.forEach(p=>{if(p)d+=(d?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)});if(d)s.append(sv('path',{d,class:'ln-'+c}));
  pts.forEach(p=>{if(p)s.append(sv('circle',{cx:p[0],cy:p[1],r:3.5,class:'pt-'+c}))})}
 runs.forEach((r,i)=>{const t=sv('text',{x:x(i),y:H-8,class:'axis-t','text-anchor':'middle'});t.textContent=String(i+1);s.append(t);
  const w=n===1?60:Math.max(14,(W-L-R)/(n-1));const h=sv('rect',{x:x(i)-w/2,y:T,width:w,height:H-T-B,class:'hit'});
  h.addEventListener('mouseenter',()=>tip(i));h.addEventListener('focus',()=>tip(i));h.setAttribute('tabindex','0');s.append(h)});
 box.append(s);tip(n-1)})();
function tip(i){const r=runs[i],p=i>0?runs[i-1]:null,b=$('#tip');b.textContent='';
 const dl=(k)=>p&&r[k]!=null&&p[k]!=null?` (${r[k]-p[k]>=0?'+':''}${(r[k]-p[k]).toFixed(1)})`:'';
 b.append(el('div',null,`#${i+1} ${r.tag} · ${String(r.utc||'').slice(0,16)} · 커밋 ${r.commit||'-'}${r.dirty?'*':''}${r.comparable?'':' · 기준선과 비교 불가'}`));
 b.append(el('div',null,`변경: ${r.note||'-'}`));
 if(r.n_infra)b.append(el('div',{class:'warn'},`인프라 오류 제외 ${r.n_infra}문항, 평균은 n=${r.n} 기준`+(r.invalid?' · 무효(환경 오류 다수)':'')));
 b.append(el('div',{class:'small'},`전체 ${f1(r.mean)}${dl('mean')} · dev ${f1(r.dev)}${dl('dev')} · holdout ${f1(r.holdout)}${dl('holdout')} · n ${r.n} · 반복 sd ${f1(r.repeat_sd_mean)} · 답 $${r.answer_usd??'-'} · 심사 $${r.judge_usd??'-'} · ${r.wall_s??'-'}초`))}
(function bars(){const box=$('#bars');if(!lastAll||!base){box.append(el('p',{class:'mute'},'실행 이력이 생기면 범주별 기준선과 최근을 비교한다.'));return}
 const cats=[...new Set([...Object.keys(base.by_category||{}),...Object.keys(lastAll.by_category||{})])].sort();
 const W=420,rowH=34,L=110,H=cats.length*rowH+10;const s=sv('svg',{viewBox:`0 0 ${W} ${H}`,role:'img','aria-label':'범주별 기준선과 최근 비교'});
 const sx=v=>L+(W-L-40)*(v||0)/100;
 cats.forEach((c,i)=>{const y0=i*rowH+6;const t=sv('text',{x:4,y:y0+17,class:'axis-t'});t.textContent=c;s.append(t);
  const bv=(base.by_category||{})[c],nv=(lastAll.by_category||{})[c];
  s.append(sv('rect',{x:L,y:y0,width:Math.max(0,sx(bv)-L),height:11,class:'bar-base'}));s.append(sv('rect',{x:L,y:y0+13,width:Math.max(0,sx(nv)-L),height:11,class:'bar-new'}));
  const tv=sv('text',{x:sx(Math.max(bv||0,nv||0))+4,y:y0+20,class:'axis-t'});tv.textContent=`${f1(bv)} → ${f1(nv)}`;s.append(tv)});
 box.append(s)})();
const QS=D.questions;let sortKey='id',asc=true;
function latestScore(q){return q.latest?q.latest.mean:null}
function baseScore(q){return q.base?q.base.mean:null}
function fillSel(id,vals){const s=$(id);for(const v of vals){s.append(el('option',{value:String(v)},String(v)))}}
fillSel('#f-cat',[...new Set(QS.map(q=>q.cat))].sort());fillSel('#f-diff',[...new Set(QS.map(q=>q.difficulty))].sort());
function bandOf(v){return v==null?'none':v>=70?'hi':v>=40?'mid':'lo'}
function render(){const tb=$('#rows');tb.textContent='';
 const fc=$('#f-cat').value,fd=$('#f-diff').value,fs=$('#f-split').value,fb=$('#f-band').value,ft=$('#f-text').value.trim();
 let list=QS.filter(q=>(!fc||q.cat===fc)&&(!fd||String(q.difficulty)===fd)&&(!fs||q.split===fs)&&(!fb||bandOf(latestScore(q))===fb)&&(!ft||(q.id+' '+q.question).includes(ft)));
 const key={id:q=>q.id,cat:q=>q.category,diff:q=>q.difficulty,split:q=>q.split,latest:q=>latestScore(q)??-1,base:q=>baseScore(q)??-1,
  delta:q=>(latestScore(q)!=null&&baseScore(q)!=null)?latestScore(q)-baseScore(q):-999,gap:q=>q.expected_gap||''}[sortKey];
 list.sort((a,b)=>{const x=key(a),y=key(b);return (x<y?-1:x>y?1:0)*(asc?1:-1)});
 for(const q of list){const tr=el('tr',{'data-id':q.id});const ls=latestScore(q),bs=baseScore(q);
  tr.append(el('td',null,q.id),el('td',null,q.category),el('td',{class:'num'},String(q.difficulty)),el('td',null,q.split));
  const tq=el('td',{class:'q'},q.question);tq.append(el('div',{class:'small'},q.state));tr.append(tq);
  const tn=el('td');q.needs.forEach(n=>tn.append(el('span',{class:'chip'},n)));tr.append(tn);
  const tc=el('td',{class:'small'});tc.textContent=q.checks.map(c=>c.id).join(', ');tc.title=q.checks.map(c=>`${c.id}: ${c.desc}`).join('\n');tr.append(tc);
  tr.append(el('td',{class:'num '+cls(ls)},f1(ls)),el('td',{class:'num'},f1(bs)));
  const d=(ls!=null&&bs!=null)?ls-bs:null;tr.append(el('td',{class:'num '+(d==null?'':d>=0?'delta-up':'delta-down')},d==null?'':(d>=0?'+':'')+d.toFixed(1)));
  tr.append(el('td',null,q.expected_gap||''));tr.addEventListener('click',()=>detail(q,tr));tb.append(tr)}
 $('#count').textContent=`${list.length} / ${QS.length}문항`}
document.querySelectorAll('th[data-k]').forEach(th=>th.addEventListener('click',()=>{const k=th.dataset.k;asc=sortKey===k?!asc:true;sortKey=k;
 document.querySelectorAll('th').forEach(t=>t.classList.remove('sorted','asc'));th.classList.add('sorted');if(asc)th.classList.add('asc');render()}));
['#f-cat','#f-diff','#f-split','#f-band'].forEach(s=>$(s).addEventListener('change',render));$('#f-text').addEventListener('input',render);
function detail(q,tr){document.querySelectorAll('tr.sel').forEach(t=>t.classList.remove('sel'));tr.classList.add('sel');
 const p=$('#detail');p.className='panel open';p.textContent='';p.append(el('h2',null,`${q.id} · ${q.category} · 난이도 ${q.difficulty} · ${q.split}`));
 p.append(el('p',null,q.question),el('p',{class:'small'},q.state+(q.source?` · 출처 유형 ${q.source}`:'')+(q.expected_gap?` · 예상 공백 ${q.expected_gap}`:'')));
 const hs=el('table');const hh=el('tr');['실행','변경','점수','sd','검증 통과율'].forEach(h=>hh.append(el('th',null,h)));hs.append(hh);
 runs.forEach((r,i)=>{const s=q.scores[r.tag];if(!s)return;const t=el('tr');t.append(el('td',null,`#${i+1} ${r.tag}`),el('td',{class:'small'},r.note||''),
  el('td',{class:'num '+cls(s.mean)},f1(s.mean)),el('td',{class:'num'},f1(s.sd)),el('td',{class:'num'},s.C==null?'-':(s.C*100).toFixed(0)+'%'));hs.append(t)});
 p.append(el('h2',null,'실행별 점수'));p.append(hs.children.length>1?hs:el('p',{class:'mute'},'아직 측정 전'));
 const d=q.detail;p.append(el('h2',null,d?`항목별 채점 (${d.tag})`:'검증 항목'));
 const ct=el('table');const ch=el('tr');['항목','유형','판정','근거'].forEach(h=>ch.append(el('th',null,h)));ct.append(ch);
 const byId={};(d&&d.checks||[]).forEach(c=>byId[c.id]=c);
 const all=[...q.checks.map(c=>({id:c.id,type:c.type,desc:c.desc})),...(d?d.checks.filter(c=>!q.checks.some(x=>x.id===c.id)).map(c=>({id:c.id,type:c.type,desc:'(자동 검사)'})):[])];
 for(const c of all){const r=byId[c.id];const t=el('tr');const v=r?(r.verdict||(r.pass?'pass':'fail')):'-';
  t.append(el('td',null,c.id),el('td',{class:'small'},`${c.type}${r?' · '+r.by:''}`));const tv=el('td',{class:v==='pass'?'ok':v==='unclear'?'uc':v==='-'?'':'ng'},v);t.append(tv);
  const tdr=el('td',{class:'small'},c.desc);if(r&&r.reason)tdr.append(el('div',null,'→ '+r.reason));if(r&&r.evidence)tdr.append(el('div',{class:'mute'},'인용: '+r.evidence));t.append(tdr);ct.append(t)}
 p.append(ct);
 if(d){const kv=el('div',{class:'kv'});const pr=d.parts||{};
  [['총점',f1(d.total)],['구성',`검증 ${pr.C??'-'} · 근거 ${pr.G??'없음'} · 형식 ${pr.F??'-'} · 지연 ${pr.L??'-'} · 비용 ${pr.K??'-'}`],
   ['시간·비용',`${d.ms!=null?(d.ms/1000).toFixed(1)+'초':'-'} · $${d.cost_usd??'-'}`],['오류',d.error||'없음'],
   ['형식',(d.format||[]).map(f=>`${f.id} ${f.pass?'통과':'위반('+f.reason+')'}`).join(' · ')]].forEach(([k,v])=>{kv.append(el('div',{class:'mute'},k),el('div',null,v))});
  p.append(el('h2',null,'최근 채점 요약'),kv)}
 if(q.answer){p.append(el('h2',null,`답 (${q.answer.tag}, conf ${q.answer.conf})`),el('div',{class:'ans'},q.answer.lines.join('\n')),el('p',{class:'small'},'도구: '+q.answer.calls.join(', ')))}
 else if(!D.with_answers){p.append(el('p',{class:'small mute'},'답 원문은 --with-answers 로 만든 보고서에만 들어간다.'))}
 p.scrollIntoView({behavior:'smooth',block:'nearest'})}
render();
"""


def render_html(data: dict) -> str:
    w = data["weights"]
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>역량 질문 평가</title><style>{CSS}</style></head>
<body><header><h1>와스크 역량 질문 평가</h1><div id="meta" class="mute"></div><div id="warn" class="warn"></div></header>
<main>
<section id="cards" class="cards"></section>
<section class="row2">
 <div class="panel"><h2>실행별 평균 점수</h2><div id="chart"></div>
  <div class="legend"><span><i class="sw sw-dev"></i>dev</span><span><i class="sw sw-hold"></i>holdout</span><span><i class="sw sw-all"></i>전체</span></div>
  <div id="tip" class="mute"></div></div>
 <div class="panel"><h2>범주별 기준선과 최근</h2><div id="bars"></div>
  <div class="legend"><span><i class="sw sw-base"></i>기준선</span><span><i class="sw sw-new"></i>최근</span></div></div>
</section>
<section class="panel"><h2>전체 문항 <span id="count" class="small"></span></h2>
 <div class="filters">
  <select id="f-cat"><option value="">범주 전체</option></select>
  <select id="f-diff"><option value="">난이도 전체</option></select>
  <select id="f-split"><option value="">dev+holdout</option><option value="dev">dev</option><option value="holdout">holdout</option></select>
  <select id="f-band"><option value="">점수대 전체</option><option value="hi">70 이상</option><option value="mid">40~70</option><option value="lo">40 미만</option><option value="none">미측정</option></select>
  <input id="f-text" type="search" placeholder="id나 질문 검색">
 </div>
 <table><thead><tr><th data-k="id">id</th><th data-k="cat">범주</th><th data-k="diff">난이도</th><th data-k="split">분할</th><th>질문 · 합성 상태</th>
 <th>필요 도구</th><th>검증 항목</th><th data-k="latest">최근</th><th data-k="base">기준선</th><th data-k="delta">Δ</th><th data-k="gap">예상 공백</th></tr></thead>
 <tbody id="rows"></tbody></table></section>
<section id="detail"></section>
<section class="panel small mute">점수 = (검증 {w['C']}·C + 근거 {w['G']}·G + 형식 {w['F']}·F + 지연 {w['L']}·L·C + 비용 {w['K']}·K·C) / (100 − 근거가 없으면 {w['G']}) × 100.
 문항 행을 누르면 실행별 점수와 항목별 채점 근거가 열린다. 채점 규칙은 tools/wowf_ask/bench/README.md.</section>
</main>
<script type="application/json" id="data">{embed_json(data)}</script>
<script>{JS}</script>
</body></html>
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="역량 질문 평가 HTML 보고서")
    ap.add_argument("--set", default=None)
    ap.add_argument("--eval-root", default=None)
    ap.add_argument("--out", default=None, help="출력 경로(기본 <평가 루트>/report.html)")
    ap.add_argument("--baseline", default=None, help="기준선 tag(기본 첫 실행)")
    ap.add_argument("--with-answers", action="store_true", help="최근 답 원문과 심사 인용 포함")
    a = ap.parse_args(argv)
    root = C.eval_root(a.eval_root)
    data = build_data(C.load_set(a.set), root, a.with_answers, a.baseline)
    out = Path(a.out) if a.out else root / "report.html"
    C.guard_eval_write(out, root)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data), encoding="utf-8")
    print(f"보고서: {out} (문항 {len(data['questions'])}, 실행 {len(data['runs'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
