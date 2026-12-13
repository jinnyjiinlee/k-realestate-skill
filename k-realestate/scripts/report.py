"""결정 리포트 HTML 한 장. Claude가 쓴 판단(spec JSON) + 숫자(analyze/budget 결과)를 합쳐 렌더.
usage: python3 report.py spec.json out.html"""
import json, sys, html, pathlib

def eok(man):
    if man is None: return "-"
    e, r = divmod(int(round(man)), 10000)
    return f"{e}억 {r:,}만" if e and r else (f"{e}억" if e else f"{r:,}만")

def sgn(v, unit="%"):
    if v is None: return "-"
    return f"{'+' if v > 0 else ''}{v}{unit}"

def spark(monthly, w=520, h=120):
    pts = [(i, m["median"]) for i, m in enumerate(monthly) if m["median"]]
    if len(pts) < 2: return '<p class="muted">거래가 적어 그래프를 그리지 않았어요</p>'
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    lo, hi = min(ys), max(ys); span = (hi - lo) or 1
    X = lambda i: 8 + (i - xs[0]) / ((xs[-1] - xs[0]) or 1) * (w - 16)
    Y = lambda v: h - 14 - (v - lo) / span * (h - 34)
    path = " ".join(f"{'M' if k == 0 else 'L'}{X(i):.1f},{Y(v):.1f}" for k, (i, v) in enumerate(pts))
    dots = "".join(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="2.2"/>' for i, v in pts)
    first, last = monthly[xs[0]]["ym"], monthly[xs[-1]]["ym"]
    return (f'<svg viewBox="0 0 {w} {h}" class="spark"><path d="{path}"/>{dots}'
            f'<text x="8" y="{h-1}">{first[:4]}.{first[4:]}</text><text x="{w-8}" y="{h-1}" text-anchor="end">{last[:4]}.{last[4:]}</text>'
            f'<text x="{w-8}" y="12" text-anchor="end">월별 중위가 · 가장 높은 달 {eok(hi)}</text></svg>')

E = html.escape
TONE = {"통과": "ok", "주의": "warn", "미달": "bad"}

def candidate(c):
    a, p = c["analysis"], c["analysis"]["price"]
    j, v, rg = a["jeonse"], a["volume"], a["region_trend"]
    checks = "".join(f'<li><span class="tag {TONE.get(k["result"], "")}">{E(k["result"])}</span>'
                     f'<b>{E(k["principle"])}</b><span class="why">{E(k["why"])}</span></li>' for k in c.get("checks", []))
    thin = '<p class="note">최근 6개월 거래가 3건 미만이라 시세가 흔들릴 수 있어요</p>' if p.get("thin") else ""
    return f'''<section class="cand">
  <header><div><p class="eyebrow">{E(a["region"])} · {E(str(a.get("dong") or ""))}</p>
  <h2>{E(a["apt"])} <small>전용 {a["area_m2"]}㎡ · {a.get("build_year") or "-"}년 준공{(" · " + E(a["rebuild"]["flag"])) if a.get("rebuild", {}).get("flag") else ""}</small></h2></div>
  <p class="verdict {E(c.get("verdict_tone", ""))}">{E(c.get("verdict", ""))}</p></header>
  <p class="lead">{E(c.get("summary", ""))}</p>
  <div class="nums">
    <div><span>최근 시세</span><b>{eok(p["recent_median"])}</b><em>{", ".join(p.get("recent_basis", []))} 중개거래</em></div>
    <div><span>1년 전 대비</span><b>{sgn(p["yoy_pct"])}</b><em>지역 전체 {sgn(rg["yoy_pct"])}</em></div>
    <div><span>최고가 대비</span><b>{sgn(p["from_peak_pct"])}</b><em>최고 {eok(p["peak"])} ({p["peak_when"]})</em></div>
    <div><span>전세가율</span><b>{sgn(j["ratio_pct"], "%").lstrip("+")}</b><em>전세 {eok(j["jeonse_median"])} · {j["n"]}건</em></div>
    <div><span>최근 6개월 거래</span><b>{v["last6m"]}건</b><em>직전 6개월 {v["prev6m"]}건</em></div>
  </div>{thin}
  {spark(a["monthly"])}
  <h3>판단 원칙 대입</h3><ul class="checks">{checks}</ul>
</section>'''

def budget_block(b):
    if not b: return ""
    rows = "".join(f"<tr><td>{E(k)}</td><td>{eok(v)}</td></tr>" for k, v in b.get("limits", {}).items())
    extra = f'<p class="note">{E(b["land_permit"])}</p>' if b.get("land_permit") else ""
    return f'''<section class="budget"><h2>우리 예산</h2>
  <div class="nums">
    <div><span>살 수 있는 최대 가격</span><b>{eok(b["max_price"])}</b><em>세금·중개비 포함 역산</em></div>
    <div><span>대출 가능액</span><b>{eok(b.get("loan_limit"))}</b><em>막히는 곳: {E(b.get("binding", "-"))}</em></div>
    <div><span>월 상환</span><b>{b.get("monthly_payment", "-")}만</b><em>금리 {b.get("rate_pct")}% · {E(b.get("rate_source", ""))}</em></div>
    <div><span>모자란 돈</span><b>{eok(b.get("shortfall"))}</b><em>취득세·부대비 {eok(b.get("acq_cost"))} 포함</em></div>
  </div><table>{rows}</table>{extra}</section>'''

def render(spec):
    css = (pathlib.Path(__file__).parent.parent / "templates" / "report.css").read_text()
    cands = "".join(candidate(c) for c in spec["candidates"])
    rec = spec.get("recommendation", {})
    reasons = "".join(f"<li>{E(r)}</li>" for r in rec.get("reasons", []))
    todo = "".join(f"<li>{E(t)}</li>" for t in spec.get("checklist", []))
    subs = "".join(f'<li><b>{E(s["name"])}</b> {E(s.get("note", ""))}</li>' for s in spec.get("subscription", []))
    return f'''<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(spec["title"])}</title><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css"><style>{css}</style></head><body><main>
<p class="eyebrow">K-부동산 매매 리포트 · {E(spec["date"])}</p><h1>{E(spec["title"])}</h1>
<section class="rec"><p class="eyebrow">결론</p><p class="pick">{E(rec.get("pick", ""))}</p><ol>{reasons}</ol></section>
{budget_block(spec.get("budget"))}{cands}
{f'<section><h2>근처 청약</h2><ul class="plain">{subs}</ul></section>' if subs else ""}
<section><h2>계약 전에 할 일</h2><ol class="todo">{todo}</ol></section>
<footer>실거래가·전월세: 국토교통부 · 금리: 한국은행 · 청약: 한국부동산원 청약홈 · 대출 규제 기준일 {E(spec.get("rules_as_of", ""))}<br>
참고용 분석이며 투자 권유가 아닙니다. 실제 대출 한도는 은행 사전심사로 확인하세요.</footer></main></body></html>'''

if __name__ == "__main__":
    spec = json.loads(pathlib.Path(sys.argv[1]).read_text())
    pathlib.Path(sys.argv[2]).write_text(render(spec))
    print("saved", sys.argv[2])
