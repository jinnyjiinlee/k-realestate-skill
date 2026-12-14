"""결정 리포트 HTML 한 장. Claude가 쓴 판단(spec JSON) + 숫자(analyze/budget 결과)를 합쳐 렌더.
usage: python3 report.py spec.json out.html"""
import json, sys, html, pathlib, re, os, shutil, subprocess, tempfile
from common import usage, eok, write_atomic, basis_span   # eok: 만원 → '15억 3,800만'(analyze peak_note와 같은 표기)

E = html.escape

def sgn(v, unit="%"):
    if v is None: return "-"
    return f"{'+' if v > 0 else ''}{v}{unit}"

def jeonse_pts(monthly, jeonse):
    """전세 월별 중위(jeonse.monthly)를 매매 그래프 가로축(monthly의 달)에 맞춘 점 목록 [(칸, 값)]. 2점 미만이면 []."""
    at = {m["ym"]: i for i, m in enumerate(monthly)}
    pts = [(at[m["ym"]], m["median"]) for m in (jeonse or []) if m.get("median") and m.get("ym") in at]
    return pts if len(pts) >= 2 else []

STALE_MONTHS = 3   # 마지막 중개거래 뒤로 빈 달이 이만큼이면 「최근 시세」가 아니라 「마지막 시세」

def idle_months(monthly):
    """마지막 중개거래 달 뒤로 거래 없는 달 수(이번 달 포함). 월별 자료가 없으면 0."""
    xs = [i for i, m in enumerate(monthly or []) if m.get("median")]
    return len(monthly) - 1 - xs[-1] if xs else 0

def ym_text(ym):
    """월별 자료의 '202606' → '2026.06'(실거래 날짜와 같은 점 표기)."""
    return f"{ym[:4]}.{ym[4:]}"

def last_ym(monthly):
    """마지막 중개거래 달 → '2026.06'"""
    return ym_text([m["ym"] for m in (monthly or []) if m.get("median")][-1])

def line_paths(ps, X, Y):
    """[(달 순번, 값)] → (실선, 점선, 점) SVG path. 바로 다음 달끼리는 실선, 거래 없는 달을 건너뛴 구간은 점선.
    매매 선(spark)과 전세 띠(jeonse_strip)가 같이 쓴다."""
    solid, dashed = [], []
    for (i0, v0), (i1, v1) in zip(ps, ps[1:]):
        (solid if i1 - i0 == 1 else dashed).append(f"M{X(i0):.1f},{Y(v0):.1f}L{X(i1):.1f},{Y(v1):.1f}")
    return "".join(solid), "".join(dashed), "".join(f"M{X(i):.1f},{Y(v):.1f}h0" for i, v in ps)

def price_cell(a):
    """비교표 시세 칸. 몇 달째 거래가 끊겼으면 그 시세가 언제 것인지 같이 보여요."""
    v = f'<span class="nw">{eok(a["price"].get("recent_median"))}</span>'   # 모바일 3열에서 「30억 / 3,500만」으로 갈라지지 않게
    if idle_months(a.get("monthly")) >= STALE_MONTHS:
        v += f' <span class="sub nw">({E(basis_span(a["price"].get("recent_basis")) or last_ym(a["monthly"]))} 거래)</span>'
    return v

def pending_band(monthly, pending, X, w, h):
    """신고 기한(계약 후 30일) 안인 끝 달들을 옅은 칸으로. pending은 analyze volume.pending_months('2026.11' 꼴).
    그 달 거래는 아직 덜 들어와서 점이 하나뿐이거나 비어 있어도 시세가 빠진 게 아니에요. 칸이 없으면 ''."""
    want = {str(x).replace(".", "") for x in (pending or ())}
    idx = [i for i, m in enumerate(monthly) if m.get("ym") in want]
    if not idx: return ""
    x0 = max(0.0, X(idx[0]) - (X(1) - X(0)) / 2 if len(monthly) > 1 else 0.0)
    return f'<rect class="pend" x="{x0:.1f}" y="0" width="{w - x0:.1f}" height="{h}"/>'

def pending_label(monthly, pending):
    """그래프 아래 한 줄: 「2026.11·2026.12는 신고 기한 안이라 거래가 더 들어올 수 있어요(옅은 칸)」."""
    want = [str(x) for x in (pending or ()) if str(x).replace(".", "") in {m.get("ym") for m in monthly}]
    if not want: return ""
    return f'<p class="pnote">옅은 칸({"·".join(want)})은 신고 기한(계약 후 30일) 안이라 거래가 더 들어올 수 있어요</p>'

def spark(monthly, w=600, h=140, rng=None, jeonse=None, jtrend=None, pending=None, peak=None):
    """월별 중위가 선. 가로축은 조회 기간 전체(거래 없는 끝 달도 빈칸으로 보여요),
    거래 없는 달을 건너뛴 구간은 점선. pending(신고 기한 안인 달 목록)을 주면 그 달들을 옅은 칸으로. rng=(낮은값, 높은값)을 주면 후보끼리 같은 세로 눈금을 써요.
    jeonse(analyze jeonse.monthly)를 주면 아래에 같은 가로축의 전세 띠 그래프(회색, 자기 눈금)를 붙여요.
    같은 눈금에 겹치면 서울처럼 전세가율 40%대인 곳은 매매 선이 납작해져 흐름이 안 보여서 따로 그려요.
    글자는 SVG 밖 HTML에 둬서 화면 폭과 상관없이 같은 크기로 보여요."""
    pts = [(i, m["median"]) for i, m in enumerate(monthly) if m.get("median")]
    if len(pts) < 2: return '<p class="muted">거래가 적어 그래프를 그리지 않았어요</p>'
    jpts = jeonse_pts(monthly, jeonse)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    lo, hi = min(ys), max(ys)
    own = rng == "own"   # 가격대가 많이 달라 후보마다 자기 눈금
    glo, ghi = rng if rng and not own else (lo, hi)
    span = (ghi - glo) or 1
    last = (len(monthly) - 1) or 1
    X = lambda i: 6 + i / last * (w - 12)
    Y = lambda v: h - 8 - (v - glo) / span * (h - 16)
    solid, dashed, dots = line_paths(pts, X, Y)
    ym = lambda k: ym_text(monthly[k]["ym"])
    gap = '<span>점선은 거래가 없던 달을 건너뛴 구간</span>' if dashed or any(b[0] - a[0] > 1 for a, b in zip(jpts, jpts[1:])) else ""
    idle = idle_months(monthly)
    stale = (f'<p class="note">{ym(xs[-1] + 1)} 이후 {idle}개월째 중개거래가 없어요. 마지막 점은 최근 시세가 아니에요</p>'
             if idle >= STALE_MONTHS else "")
    when = lambda v: ym(xs[ys.index(v)])
    # 그 달 중위가가 최고가 계산에서 뺀 튀는 거래(꼭대기층 등)라면 숫자칸 「최고 거래」보다 커 보여서 이유를 붙여요
    hi_note = ", 최고가에서 뺀 거래" if peak and hi > peak else ""
    sep = '<i class="sep"> · </i>'
    same = (f'{sep}<span class="nw">가격대가 달라 단지마다 눈금이 달라요</span>' if own
            else f'{sep}<span class="nw">후보끼리 같은 눈금</span>' if rng else "")
    scale = (f'<span class="yt">{eok(ghi)}</span><span class="yb">{eok(glo)}</span>' if rng else "")
    jstrip = jeonse_strip(jpts, ym, X, w, jtrend) if jpts else ""
    return (f'<figure class="spark{" scaled" if rng else ""}"><figcaption><b>월별 중위가</b><span><span class="nw">가장 높은 달 {eok(hi)}({when(hi)}{hi_note})</span>{sep}'
            f'<span class="nw">가장 낮은 달 {eok(lo)}({when(lo)})</span>{same}</span></figcaption><div class="plot">{scale}'
            f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" aria-label="월별 중위가 추이">'
            f'{pending_band(monthly, pending, X, w, h)}<path class="grid" d="M0,8H{w}"/><path class="line" d="{solid}"/><path class="gap" d="{dashed}"/><path class="dot" d="{dots}"/></svg></div>{jstrip}'
            f'<div class="axis"><span>{ym(0)}</span>{gap}<span>{ym(len(monthly) - 1)}</span></div>{pending_label(monthly, pending)}{stale}</figure>')

def jeonse_strip(jpts, ym, X, w, trend=None, h=56):
    """매매 그래프 바로 아래 전세 띠 그래프: 같은 가로 위치(X), 세로는 전세끼리의 눈금. 위에 한 줄 설명."""
    vs = [v for _, v in jpts]
    jlo, jhi = min(vs), max(vs)
    Y = lambda v: h - 6 - (v - jlo) / ((jhi - jlo) or 1) * (h - 12)
    solid, dashed, dots = line_paths(jpts, X, Y)
    t = trend or {}
    # 앞·뒤를 두 덩어리로 묶어요. 한 덩어리면 모바일(390폭)에서 오른쪽으로 넘쳐 잘려요.
    # 화살표는 뒤 덩어리 앞에 둬요. 앞에 붙이면 줄이 바뀔 때 「→」가 줄 끝에 혼자 매달려요
    move = (f'<span><span class="nw">{E(t.get("from_months", "앞 3달"))} {eok(t["from"])}</span> <span class="nw">→ {E(t.get("to_months", "최근 3달"))} {eok(t["to"])} ({sgn(t.get("change_pct"))})</span></span>' if t.get("from") and t.get("to")
            else f'<span class="nw">마지막 달 {eok(jpts[-1][1])} ({ym(jpts[-1][0])})</span>')
    return (f'<div class="jstrip"><p><b>전세 새 계약 중위</b>{move}'
            f'<span class="nw">갱신 계약 뺌, 전세끼리 눈금</span></p>'
            f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" aria-label="월별 전세 새 계약 중위 추이">'
            f'<path class="jline" d="{solid}"/><path class="jgap" d="{dashed}"/><path class="jdot" d="{dots}"/></svg></div>')

def date_dot(text):
    """'2026-12-13' → '2026.12.13'(실거래 날짜와 같은 점 표기). 날짜 모양이 아니면 그대로."""
    return re.sub(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)", r"\1.\2.\3", str(text or ""))

def ym_dot(text):
    """'한국은행 주담대 평균금리 202610' → '... 2026.10'(6자리 연월만 바꿔요)"""
    return re.sub(r"(?<!\d)(20\d\d)(0[1-9]|1[0-2])(?!\d)", r"\1.\2", text or "")

SHARE_MIN = 1 / 3   # 한 후보의 가격 폭이 합친 폭의 이만큼도 안 되면 같은 눈금에서 선이 납작해져요

def shared_range(cands):
    """후보 2개 이상이면 모든 후보 월별 중위가의 최저·최고(같은 세로 눈금용). 후보 1개면 None.
    가격대가 크게 달라(노원 8억 vs 강남 34억) 한 후보 선이 납작해지면 "own"(후보마다 자기 눈금)."""
    if len(cands) < 2: return None
    per = [[m["median"] for m in (c["analysis"].get("monthly") or []) if m.get("median")] for c in cands]
    ys = [y for v in per for y in v]
    if not ys: return None
    span = max(ys) - min(ys)
    if span and any(len(v) >= 2 and (max(v) - min(v)) / span < SHARE_MIN for v in per): return "own"
    return (min(ys), max(ys))

def short_name(apt):
    """'마포래미안푸르지오 (4개 단지 합산)' → '마포래미안푸르지오'"""
    return re.sub(r"\s*\([^)]*합산\)$", "", apt)

def keep_paren(name):
    """좁은 표 머리용. '상계주공7(고층)' → 괄호 부분이 혼자 다음 줄로 떨어지지 않게,
    괄호가 없으면 끝 두 글자를 묶어 '마포래미안푸르지/오'처럼 한 글자만 남지 않게 해요."""
    m = re.match(r"(.*?)(\([^()]*\))$", name)
    if m and m[1]: return f'{E(m[1])}<span class="nw">{E(m[2])}</span>'
    if len(name) > 4 and " " not in name[-2:]: return f'{E(name[:-2])}<span class="nw">{E(name[-2:])}</span>'
    return E(name)

def vol_cell(a):
    """비교표 거래 수. 중개가 더 적으면 「1건(중개 0)」처럼 시세에 쓴 수를 같이 보여요."""
    v = a.get("volume") or {}
    if v.get("last6m") is None: return "-"
    b = broker_6m(v, a.get("monthly"))
    return f'{v["last6m"]}건' + (f' <span class="sub">(중개 {b})</span>' if b is not None else "")

def area_cell(a):
    """비교표 면적 칸 → '84㎡ (34평형)'. 후보끼리 평형이 다를 때만 써요."""
    p = a.get("pyeong_hint")
    return f'{a["area_m2"]:g}㎡' + (f' <span class="sub nw">({p}평형)</span>' if p else "")

def compare(cands):
    """후보 2개 이상일 때 맨 위 한눈에 비교 표. 숫자는 analysis 그대로."""
    if len(cands) < 2: return ""
    rows = [("최근 시세", price_cell),
            ("1년 전 대비", lambda a: sgn(a["price"].get("yoy_pct"))),
            ("최고가 대비", lambda a: peak_gap(a["price"].get("from_peak_pct"))),
            ("전세가율", lambda a: sgn((a.get("jeonse") or {}).get("ratio_pct"), "%").lstrip("+")),
            ('최근 <span class="nw">6개월 거래</span>', vol_cell),   # 좁은 칸에서 「거래」만 혼자 내려가지 않게
            ("준공", lambda a: f'{a["build_year"]}년' if a.get("build_year") else "-")]
    if len({c["analysis"].get("area_m2") for c in cands}) > 1:   # 평형이 다르면 시세만 보고 비교하지 않게 맨 위에
        rows.insert(0, ("전용 면적", area_cell))
    head = "".join(f'<th>{keep_paren(short_name(c["analysis"]["apt"]))}</th>' for c in cands)
    body = "".join(f'<tr><td>{k}</td>' + "".join(f"<td>{f(c['analysis'])}</td>" for c in cands) + "</tr>" for k, f in rows)
    body += '<tr class="vd"><td>판단</td>' + "".join(
        f'<td><span class="verdict {norm_tone(c.get("verdict_tone"), c.get("verdict"))}">{E(c.get("verdict", "") or "-")}</span></td>' for c in cands) + "</tr>"
    return f'<table class="cmp{" n3" if len(cands) >= 3 else ""}"><caption>한눈에 비교</caption><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table>'

def basis(dates):
    """최근 시세 근거 거래 날짜들 → '2026.08~2026.11 중개 2건'"""
    if not dates: return "중개거래 기준"
    d = sorted(dates)
    when = d[0] if d[0] == d[-1] else f"{d[0]}~{d[-1]}"
    return f'{E(when)} <span class="nw">중개 {len(d)}건</span>'

def deals(rows, n=5):
    """최근 실거래 n건 표. 직거래는 흐리게 두고 시세 계산에서 빠진다고 알려요."""
    rows = [r for r in (rows or []) if r.get("price")][:n]
    if not rows: return ""
    kind = lambda r: "직거래" if r.get("direct") else "특이" if r.get("unusual") else "중개"
    tr = "".join(f'<tr{" class=direct" if kind(r) != "중개" else ""}><td>{E(str(r.get("when") or "-"))}</td>'
                 f'<td>{E(str(r.get("floor") or "-"))}층</td><td>{kind(r)}</td><td>{eok(r["price"])}</td></tr>'
                 for r in rows)
    notes = ["직거래는 가족 간 거래 등이 섞여 시세 계산에서 빠져요"] * any(r.get("direct") for r in rows)
    notes += ["특이는 시세와 20% 넘게 차이 나는 거래예요(지분·가족 간·하자 등일 수 있어요)"] * any(r.get("unusual") for r in rows)
    foot = "".join(f'<p class="foot">{n}</p>' for n in notes)
    return f'<table class="deals"><caption>최근 실거래</caption>{tr}</table>{foot}'

TONE = {"통과": "ok", "주의": "warn", "미달": "bad"}
# 판단 배지 색(verdict_tone)은 ok·warn·bad 셋뿐인데 spec을 쓰는 쪽이 good·caution 같은 말을 넣으면 색 없는 검은 배지가 됐어요
TONE_ALIASES = {"ok": ("ok", "good", "positive", "green", "pass", "yes", "추천", "통과", "좋음"),
                "warn": ("warn", "warning", "caution", "neutral", "yellow", "hold", "보류", "주의", "중립"),
                "bad": ("bad", "danger", "negative", "red", "no", "fail", "비추천", "미달", "위험")}
VERDICT_WORDS = (("비추천", "bad"), ("제외", "bad"), ("무리", "bad"), ("보류", "warn"), ("지켜", "warn"), ("주의", "warn"),
                 ("추천", "ok"), ("관심", "ok"), ("매수", "ok"))

def norm_tone(tone, verdict=""):
    """verdict_tone을 ok·warn·bad로. 모르는 값이나 빈칸이면 verdict 말(추천·보류·비추천·관심 유지·지켜보기)로 짐작, 그래도 모르면 빈칸."""
    t = (tone or "").strip().lower()
    for k, words in TONE_ALIASES.items():
        if t in words: return k
    return next((k for w, k in VERDICT_WORDS if w in (verdict or "")), "")

def peak_gap(pct):
    """최고가 대비 칸: -0.5%보다 덜 빠졌으면 「최고가 수준」(감시 표와 같은 기준 - 0.0%와 최고가 수준이 한 리포트에 같이 안 보이게)."""
    return "최고가 수준" if pct is not None and pct > -0.5 else sgn(pct)

def cand_notes(a, p, stale):
    """숫자칸 아래 안내 줄들(거래 적음·토지임대·최고가·저층·직거래만·평형·짧은 조회) → HTML."""
    # 중개거래가 몇 달째 끊겼으면 그래프 밑 「N개월째 중개거래가 없어요」가 더 정확한 경고라 「3건 미만」은 겹쳐 띄우지 않아요
    lines = ["최근 6개월 거래가 3건 미만이라 시세가 흔들릴 수 있어요"] if p.get("thin") and not stale and not p.get("no_broker_note") else []
    lines += [a.get("land_lease"), p.get("yoy_note"), p.get("peak_note"), p.get("low_floor_note"), p.get("no_broker_note")]
    if a.get("area_note"):   # 「areas를 보고」는 대화용 키 이름이라 리포트에선 뺀다
        lines.append(a["area_note"].replace(" 다른 평형은 areas를 보고 다시 골라 주세요", ""))
    if a.get("months_note") and p.get("yoy_pct") is None:   # 명령어 안내(--months) 대신 읽는 사람 말로
        lines.append(f'{a.get("months") or "짧은"}개월만 조회해서 1년 전 대비는 비워 뒀어요')
    return "".join(f'<p class="note">{E(t)}</p>' for t in lines if t)

def candidate(c, rng=None):
    a = c["analysis"]; p = a["price"]
    j, v, rg = a.get("jeonse") or {}, a.get("volume") or {}, a.get("region_trend") or {}
    checks = "".join(f'<li><span class="tag {TONE.get(k["result"], "")}">{E(k["result"])}</span>'
                     f'<b>{E(k["principle"])}</b><span class="why">{E(k["why"])}</span></li>' for k in c.get("checks", []))
    stale = idle_months(a.get("monthly")) >= STALE_MONTHS
    thin = cand_notes(a, p, stale)
    return f'''<section class="cand">
  <header><div><p class="eyebrow">{E(a["region"])}{" · " + E(str(a["dong"])) if a.get("dong") else ""}</p>
  <h2>{E(short_name(a["apt"]))}{f' <span class="merged">{E(a["apt"][len(short_name(a["apt"])):].strip())}</span>' if short_name(a["apt"]) != a["apt"] else ""}<small>전용 {a["area_m2"]:g}㎡{f" ({a['pyeong_hint']}평형)" if a.get("pyeong_hint") else ""} · {a.get("build_year") or "-"}년 준공{(' · <span class="nw">' + E(a["rebuild"]["flag"]) + "</span>") if a.get("rebuild", {}).get("flag") else ""}</small></h2></div>
  <p class="verdict {norm_tone(c.get("verdict_tone"), c.get("verdict"))}">{E(c.get("verdict", ""))}</p></header>
  <p class="lead">{money_nw(E(c.get("summary", "")))}</p>
  <div class="nums">
    <div><span>{"마지막 시세" if stale else "최근 시세"}</span><b>{eok(p["recent_median"])}</b><em>{basis(p.get("recent_basis"))}</em></div>
    <div><span>1년 전 대비</span><b>{sgn(p["yoy_pct"])}</b><em>지역 전체 {sgn(rg.get("yoy_pct"))}</em></div>
    <div><span>최고가 대비</span><b>{peak_gap(p["from_peak_pct"])}</b><em>최고 거래 <span class="nw">{eok(p.get("peak"))}</span> <span class="nw">({p.get("peak_when") or "-"})</span></em></div>
    <div><span>전세가율</span><b>{sgn(j.get("ratio_pct"), "%").lstrip("+")}</b><em>{f'전세 <span class="nw">{eok(j["jeonse_median"])}</span> · {j.get("n", 0)}건' if j.get("n") else ("전세 자료를 못 받음" if j.get("error") else "최근 6개월 전세 거래 없음")}</em></div>
    <div><span>최근 6개월 거래</span><b>{"-" if v.get("last6m") is None else f'{v["last6m"]}건'}</b><em>{vol_sub(v, a.get("monthly"))}</em></div>
  </div>{thin}
  {spark(a.get("monthly") or [], rng=rng, jeonse=j.get("monthly"), jtrend=j.get("trend"), pending=v.get("pending_months"), peak=p.get("peak"))}
  {deals(p.get("last_deals"))}
  {f'<h3>판단 원칙에 비춰 보기</h3><ul class="checks">{checks}</ul>' if checks else ""}
</section>'''

def broker_6m(v, monthly=None):
    """최근 6개월 거래 중 시세 계산에 쓴 중개거래 수. 직거래 등이 섞여 중개가 더 적을 때만 숫자, 아니면 None."""
    recent = (monthly or [])[-6:]
    if v.get("last6m") is None or len(recent) != 6 or not all("n" in m for m in recent): return None
    broker = sum(m["n"] for m in recent)
    return broker if broker < v["last6m"] else None

def vol_sub(v, monthly=None):
    """거래량 칸 아랫줄: 직전 6개월 건수, 최근 달이 신고 기한 안이면 신고 끝난 달끼리 비교한 증감도.
    거래 수엔 직거래도 들어 있어서, 시세 계산에 쓴 중개거래가 더 적으면 그 수를 앞에 붙여요."""
    lines = ["직전 6개월 자료 없음" if v.get("prev6m") is None else f'직전 6개월 {v["prev6m"]}건']
    broker = broker_6m(v, monthly)
    if broker is not None: lines.insert(0, f'중개 {broker}건 · 직거래 등 {v["last6m"] - broker}건')
    st = v.get("settled") or {}
    if st.get("change_pct") is not None:
        pct = st["change_pct"]
        pct = f"{pct:+.0f}%" if abs(pct) >= 100 else sgn(pct)   # +260.0%보다 +260%
        span = settled_span(st.get("months"))
        a, b = st.get("last6m"), st.get("prev6m")
        if span and isinstance(a, int) and isinstance(b, int):
            # 건수 없이 「+60%」만 두면 바로 위 「6건 · 직전 7건」과 어긋나 보여요. 비교한 건수를 같이 둬요
            lines += [f'신고 끝난 {span} {a}건', f'<span class="nw">그 전 6개월 {b}건</span> <span class="nw">대비 {pct}</span>']   # 줄이 바뀌어도 「6개월 / 5건」으로 갈리거나 「+60.0%」만 혼자 남지 않게
        else:
            lines.append(f'신고 끝난 {span}: 직전보다 {pct}' if span else f'신고 끝난 달끼리 {pct}')
    # 줄마다 따로 둬요. 한 줄에 「 · 」로 이으면 좁은 칸에서 점만 혼자 다음 줄로 떨어져요
    return "".join(f'<span class="ln">{x}</span>' for x in lines)

def title_html(title):
    """제목 낱말을 통째로 묶어요. 그냥 두면 「84 / ㎡」「대림e- / 편한세상」처럼 낱말 안에서 줄이 바뀌어요.
    아주 긴 낱말(13자 이상)은 좁은 화면에서 넘치지 않게 그대로 둬요."""
    return " ".join(f'<span class="nw">{E(w)}</span>' if len(w) <= 12 else E(w) for w in str(title).split())

def settled_span(months):
    """「2026.05~2026.10」 → 「5~10월」, 해를 넘으면 「25.12~26.05」. 거래량 칸이 좁아 길면 오른쪽이 잘려요."""
    m = re.fullmatch(r"(\d{4})\.(\d\d)~(\d{4})\.(\d\d)", str(months or ""))
    if not m: return ""
    return f"{int(m[2])}~{int(m[4])}월" if m[1] == m[3] else f"{m[1][2:]}.{m[2]}~{m[3][2:]}.{m[4]}"

COUNT = {2: "둘", 3: "셋", 4: "넷", 5: "다섯"}

def budget_notes(b, over85=True):
    """budget 결과의 안내 문장들을 이름표와 함께 목록으로. 문장은 스크립트 그대로 써요."""
    sale = b.get("sale") or {}
    items = [("규칙", b.get("rules_note")), ("단위", b.get("unit_note")), ("대출", b.get("dsr_note")), ("금리", b.get("rate_note")), ("금리", b.get("stress_type_note")), ("만기", b.get("years_note")), ("지역", b.get("region_note")), ("현금", b.get("note")),
             ("매도", sale.get("note")), ("양도세", sale.get("tax_note")), ("은행", b.get("bank_note")),
             ("취득세", b.get("acq_relief_note")),
             ("취득세", f"전용 85㎡가 넘는 집이면 농어촌특별세 {b['acq_over_85_extra']:,}만 원이 더 붙어요("
              + ("감면받은 취득세의 20% 포함, " if (b.get("acq_breakdown") or {}).get("생애최초_감면") else "") + "위 금액엔 빠져 있어요)"
              if b.get("acq_over_85_extra") and over85 else None),
             ("토지거래허가", b.get("land_permit"))]
    groups = {}   # 같은 이름표(취득세 감면 + 85㎡ 초과 농특세, 금리 둘)는 한 칸에 모아요. 이름표가 두 번 나란히 서지 않게
    for k, v in items:
        if v: groups.setdefault(k, []).append(str(v))
    li = "".join(f'<li><b>{k}</b><span>{note_lines(vs)}</span></li>' for k, vs in groups.items())
    return f'<ul class="bnotes">{li}</ul>' if li else ""

def sentences(text):
    """괄호 밖의 「. 」에서만 문장을 나눠요. 괄호 안(「…2년 거주. 이때 …」)은 한 문장으로 둬요."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += (ch in "(「") - (ch in ")」")
        if ch == "." and depth == 0 and text[i + 1:i + 2] == " ":
            out.append(text[start:i + 1].strip()); start = i + 1
    return out + [text[start:].strip()] * bool(text[start:].strip())

MONEY = re.compile(r"\d[\d,]*억(?: \d[\d,]*만)?(?:원|만원)?")

def money_nw(t):
    """이미 이스케이프한 글 속 금액(「6억 3,483만」)을 통째로 묶어요. 좁은 화면에서 「6억 / 3,483만을」로 갈라지지 않게."""
    return MONEY.sub(lambda m: f'<span class="nw">{m[0]}</span>', t)

def note_lines(text):
    """안내 문장을 한 줄에 한 문장씩(토허 안내처럼 긴 글이 한 덩어리로 안 보이게), 날짜는 줄바꿈 없이."""
    keep = lambda t: money_nw(re.sub(r"(20\d\d)-(\d\d)-(\d\d)", r'<span class="nw">\1.\2.\3</span>', E(t)))   # 리포트 날짜는 점 표기
    texts = text if isinstance(text, list) else [str(text)]
    parts = [t for x in texts for t in sentences(x)]
    if len(parts) > 1:   # 줄마다 끝을 맞춰요. 문단 끝 문장만 마침표가 없으면 「해요.」「해요」가 섞여 보여요
        parts = [t + "." if re.search(r"요\)?$", t) else t for t in parts]
    parts = [re.sub(r" (\S{1,3})$", "\u00a0\\1", t) for t in parts]   # 「안 됨.」의 「됨.」이 혼자 줄에 남지 않게
    return keep(parts[0]) if len(parts) == 1 else "".join(f'<span class="ln">{keep(t)}</span>' for t in parts)

def budget_block(b, over85=True):
    if not b: return ""
    bind = b.get("binding")
    lim = b.get("limits", {})
    rows = "".join(f'<tr{" class=bind" if k == bind else ""}><td>{E(k)}{" <small>적용</small>" if k == bind else ""}</td><td>{eok(v)}</td></tr>'
                   for k, v in lim.items())
    table = (f'<table><caption>대출 한도 계산 - {COUNT.get(len(lim), f"{len(lim)}개")} 중 가장 낮은 값이 적용돼요</caption>{rows}</table>'
             if len(lim) > 1 else f'<table><caption>대출 한도 계산</caption>{rows}</table>' if rows else "")
    pay = b.get("monthly_payment")
    term = f' · {b["years"]}년' if b.get("years") else ""
    # 칸 설명은 줄마다 따로(.ln). 「 · 」로 이으면 좁은 칸에서 줄 끝에 점만 남아요
    ln = lambda *xs: "".join(f'<span class="ln">{x}</span>' for x in xs if x)
    rate = (f'<span class="nw">금리 {b["rate_pct"]}%{term}</span>', tail_nw(E(ym_dot(b.get("rate_source", ""))))) if b.get("rate_pct") is not None else ("금리 정보 없음",)
    wrap = lambda body: f'<section class="budget"><h2>우리 예산</h2>\n  {body}{budget_notes(b, over85)}</section>'
    if b.get("price") is None:   # 집값 없이 돌린 예산: 대출·월 상환·모자란 돈은 계산 전이라 「-」·「없음」 대신 한 줄로
        return wrap(f'''<div class="nums one">
    <div><span>살 수 있는 최대 가격</span><b>{eok(b.get("max_price"))}</b><em>{ln("세금·중개비 포함 역산", *rate)}</em></div>
  </div><p class="muted">집값을 정하지 않고 계산해서 대출 한도·월 상환·모자란 돈은 비어 있어요</p>''')
    return wrap(f'''<div class="nums">
    <div><span>살 수 있는 최대 가격</span><b>{eok(b.get("max_price"))}</b><em>세금·중개비 포함 역산</em></div>
    <div><span>대출 가능액</span><b>{eok(b.get("loan_limit"))}</b><em>막히는 곳: {f'<span class="nw">{E(bind)}</span>' if bind else "-"}</em></div>
    <div><span>월 상환</span><b>{f"{pay:,}만" if pay is not None else "-"}</b><em>{ln(borrow_text(b), *rate)}</em></div>
    <div><span>모자란 돈</span><b>{eok(b.get("shortfall")) if b.get("shortfall") else "없음"}</b><em>{ln(f"{eok(b['price'])}에 살 때", f'필요한 현금 <span class="nw">{eok(b["cash_used"])}</span>' if b.get("cash_used") is not None else "", f'취득세·부대비 <span class="nw">{eok(b.get("acq_cost"))} 포함</span>')}</em></div>
  </div>{table}''')

def days_text(n):
    """기한까지 남은 날 → 「290일 남음」·「오늘까지」·「12일 지남」"""
    if n is None: return "-"
    return f"{n:,}일 남음" if n > 0 else "오늘까지" if n == 0 else f"{-n:,}일 지남"

def switch_block(s):
    """switch.py 결과(갈아타기 기한 달력)를 한 칸으로: 맨 위 한 줄, 기한 표(매도 잔금일을 넣었으면 지키는지), 두 채 기간·메울 돈, 안내.
    문장과 날짜는 스크립트 그대로 써요."""
    if not s: return ""
    b = s.get("bridge") or {}
    check = {c["name"]: c for c in b.get("checks", [])}
    head = '<tr><th>기한</th><th>날짜</th><th>' + ("매도 잔금일" if check else "남은 날") + '</th></tr>'
    def state(d):
        c = check.get(d["name"])
        if not c: return days_text(d.get("days_left"))
        return "안에 팔아요" if c["ok"] else f'<b class="over">{c["over_days"]:,}일 늦어요</b>'
    rows = "".join(f'<tr{" class=bind" if i == 0 else ""}><td>{E(d["name"])} <small>{E(d["rule"])}</small></td>'
                   f'<td class="nw">{E(date_dot(d["date"]))}</td><td>{state(d)}</td></tr>' for i, d in enumerate(s.get("deadlines", [])))
    table = f'<table class="dl"><caption>새 집 잔금 {E(date_dot(s.get("new_date", "")))}부터 센 기한 - 빠른 순</caption>{head}{rows}</table>' if rows else ""
    nums = ""
    if b.get("order"):
        gap = {"먼저 팔기": f'{b["days"]}일 먼저 팔아요', "같은 날": "같은 날 팔고 사요"}.get(b["order"], f'두 채 {b["days"]:,}일')
        cells = [f'<div><span>팔고 사는 순서</span><b>{E(b["order"])}</b><em>{E(gap)}</em></div>']
        if b.get("bridge_amount") is not None:
            cells.append(f'<div><span>그동안 메울 돈</span><b>{eok(b["bridge_amount"]) if b["bridge_amount"] else "없음"}</b><em>매도가 - 남은 대출·보증금 <span class="nw">- 중개보수</span></em></div>')
        nums = f'<div class="nums{" one" if len(cells) == 1 else ""}">{"".join(cells)}</div>'
    items = [("두 채", b.get("note")), ("메울 돈", b.get("bridge_note")), ("확인", s.get("notes")), ("가정", s.get("assumptions"))]
    li = "".join(f'<li><b>{k}</b><span>{note_lines(v)}</span></li>' for k, v in items if v)
    return (f'<section class="switch"><h2>갈아타기 기한</h2><p class="lead">{note_lines(s.get("summary", ""))}</p>'
            f'{nums}{table}{f"<ul class=bnotes>{li}</ul>" if li else ""}</section>')

def watch_row(w, span=""):
    """감시 단지 한 줄(watch.py summary --json의 items 하나). 못 본 단지는 이유를 한 칸으로.
    span = 새 전세 흐름 기간(summary --jeonse-months로 늘렸을 때만 「3년 」처럼, 기본 1년이면 빈 문자열)."""
    head = f'<td>{tail_nw(E(w["label"]), 1)}'   # 「84㎡」만 혼자 다음 줄로 떨어지지 않게
    if w.get("error") or w.get("no_broker"):
        why = w.get("error") or "지난 24개월 중개거래가 없어요" + (f' (직거래 {w["direct_24m"]}건만 있음)' if w.get("direct_24m") else "")
        return f'<tr class="miss">{head}</td><td colspan="3">{E(why)}</td></tr>'
    n = w.get("price_n") or 0
    when = f'{E(w.get("price_basis") or "")} <span class="nw">거래 {n}건' + (" 중위" if n > 1 else "") + "</span>"
    gap = w.get("from_peak_pct")
    gap_text = peak_gap(gap)
    peak_sub = f'최고 {eok(w.get("peak"))}'
    if gap is None and w.get("trades_24m") == 1:   # 거래 1건이면 시세와 최고가가 같은 거래(watch summary가 비교를 비움)
        gap_text, peak_sub = "비교 없음", "거래 1건뿐"
    j = w.get("jeonse") or {}
    t = (j.get("trend") or {}).get("change_pct")
    jt = sgn(j.get("ratio_pct"), "%").lstrip("+") if j.get("ratio_pct") is not None else "-"
    jsub = " · ".join(([f'새 전세 {span}{"그대로" if abs(t) < 0.5 else sgn(t)}'] if t is not None else []) + (["갱신 섞임"] if j.get("mixed_renewals") else []))
    return (f'<tr>{head}<small>마지막 거래 {E(w.get("last_date", "-"))} · 24개월 {w.get("trades_24m", 0)}건</small></td>'
            f'<td><b class="nw">{eok(w.get("price"))}</b><small>{when.strip()}</small></td>'
            f'<td><b class="nw">{E(gap_text)}</b><small class="nw">{peak_sub}</small></td>'
            f'<td><b>{E(jt)}</b>{f"<small>{E(jsub)}</small>" if jsub else ""}</td></tr>')

def watch_block(w):
    """watch.py summary --json 결과를 「감시 중인 단지」 표로. 숫자는 스크립트 그대로(금액 만원 → 억 표기만)."""
    if not w or not w.get("items"): return ""
    jm = w.get("jeonse_months")
    span = (f"{jm // 12}년 " if jm % 12 == 0 else f"{jm}개월 ") if isinstance(jm, int) and jm > 12 else ""
    rows = "".join(watch_row(x, span) for x in w["items"])
    note = f'<p class="wnote">{E(w["note"])}</p>' if w.get("note") else ""
    when = f'<small>{E(date_dot(w["date"]))} 기준 · 지난 24개월 중개거래</small>' if w.get("date") else ""
    return (f'<section class="watch"><h2>감시 중인 단지{when}</h2><table class="wt"><thead><tr><th>단지</th><th>최근 시세</th>'
            f'<th>최고가 대비</th><th>전세가율</th></tr></thead><tbody>{rows}</tbody></table>{note}</section>')

def tail_nw(text, n=2):
    """긴 설명 줄은 마지막 낱말 n개만 붙여 두고 앞에서는 줄을 바꿀 수 있게(「한국은행 주담대 평균금리 2026.10」이
    통째로 안 끊기면 390폭 휴대폰에서 옆 칸 경계를 넘어요)."""
    words = (text or "").split(" ")
    if len(words) <= n: return f'<span class="nw">{text}</span>' if text else ""
    return " ".join(words[:-n]) + f' <span class="nw">{" ".join(words[-n:])}</span>'

def borrow_text(b):
    """월 상환 칸 설명 앞부분: 한도가 아니라 실제로 빌리는 돈(현금으로 모자란 만큼) 기준이라는 것."""
    if b.get("borrow") is None: return ""
    return "현금으로 충분해 대출 없이 사요" if b["borrow"] == 0 else f"{eok(b['borrow'])} 빌릴 때"

def source_line(spec, has_subs):
    """출처 한 줄. 좁은 화면(CSS .src)에선 항목마다 한 줄로 세우고 구분점은 숨겨 줄 앞뒤에 「·」가 남지 않게."""
    items = ["실거래가·전월세: 국토교통부"]
    if (spec.get("budget") or {}).get("rate_pct") is not None:
        items.append("금리: 한국은행")
    if has_subs:
        items.append("청약: 한국부동산원 청약홈")
    items.append(f"대출 규제 기준일 {date_dot(spec.get('rules_as_of', ''))}")
    return " ".join(f'<span class="nw src">{"<i class=sep>· </i>" if i else ""}{E(t)}</span>' for i, t in enumerate(items))


def render(spec):
    css = (pathlib.Path(__file__).parent.parent / "templates" / "report.css").read_text(encoding="utf-8")
    rng = shared_range(spec["candidates"])
    cands = "".join(candidate(c, rng) for c in spec["candidates"])
    rec = spec.get("recommendation", {})
    reasons = "".join(f"<li>{money_nw(E(r))}</li>" for r in rec.get("reasons", []))
    todo = "".join(f"<li>{E(t)}</li>" for t in spec.get("checklist", []))
    subs = "".join(f'<li><b>{E(s["name"])}</b><span>{E(s.get("note", ""))}</span></li>' for s in spec.get("subscription", []))
    return f'''<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(spec["title"])}</title><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css"><style>{css}</style></head><body><main>
<p class="eyebrow">K-부동산 매매 리포트 · {E(date_dot(spec["date"]))}</p><h1>{title_html(spec["title"])}</h1>
<section class="rec">{'<p class="eyebrow">결론</p>' if rec.get("pick") or reasons else ""}{f'<p class="pick">{money_nw(E(rec["pick"]))}</p>' if rec.get("pick") else ""}{f"<ol>{reasons}</ol>" if reasons else ""}{compare(spec["candidates"])}</section>
{budget_block(spec.get("budget"), any((c["analysis"].get("area_m2") or 0) > 85 for c in spec["candidates"]))}{switch_block(spec.get("switch"))}{cands}
{watch_block(spec.get("watch"))}
{f'<section><h2>근처 청약</h2><ul class="plain">{subs}</ul></section>' if subs else ""}
{f'<section><h2>계약 전에 할 일</h2><ol class="todo">{todo}</ol></section>' if todo else ""}
<footer>{source_line(spec, bool(subs))}<br>
참고용 분석이고 투자 권유가 아니에요. 실제 대출 한도는 은행 사전심사로 확인하세요.</footer></main></body></html>'''

PICK_ALIASES = ("headline", "conclusion", "summary", "title", "text", "결론")

def _is_text(v): return isinstance(v, (str, int, float)) and not isinstance(v, bool)

def _head_problem(spec):
    for k in ("title", "date"):
        if not _is_text(spec[k]) or not str(spec[k]).strip(): return f"spec의 {k} 칸이 비어 있어요. 글자로 넣어 주세요(예: \"{'마포 두 단지 비교' if k == 'title' else '2026-12-14'}\")"
        spec[k] = str(spec[k])
    return None

def _recommendation_problem(spec):
    """recommendation(결론·이유)과 checklist를 목록 모양으로"""
    rec = spec.get("recommendation")
    if rec is None: spec["recommendation"] = {}
    elif _is_text(rec): spec["recommendation"] = {"pick": str(rec)}
    elif not isinstance(rec, dict): return 'spec의 recommendation은 {"pick": "결론 한 줄", "reasons": ["이유", ...]} 모양이어야 해요'
    rec = spec["recommendation"]
    if not rec.get("pick"):   # headline·conclusion처럼 다른 이름으로 쓴 결론도 받아요(그냥 두면 결론 칸이 빈 채로 나가요)
        alias = next((k for k in PICK_ALIASES if _is_text(rec.get(k)) and str(rec[k]).strip()), None)
        if alias: rec["pick"] = str(rec.pop(alias))
    if rec.get("pick") is None: rec["pick"] = ""
    elif not _is_text(rec["pick"]): return "spec의 recommendation.pick은 결론 한 줄(글자)이어야 해요"
    for owner, k in ((rec, "reasons"), (spec, "checklist")):
        v = owner.get(k)
        if v is None: owner[k] = []
        elif _is_text(v): owner[k] = [str(v)]
        elif not isinstance(v, list) or not all(_is_text(x) for x in v):
            return f"spec의 {'recommendation.' if owner is rec else ''}{k}는 글자 목록이어야 해요(예: [\"은행 2곳 사전심사\", \"등기부 확인\"])"
    return None

def _extras_problem(spec):
    """budget·switch·watch·subscription 칸(없어도 되는 칸)"""
    b = spec.get("budget")
    if b is not None and not isinstance(b, dict):
        return "spec의 budget은 budget.py 결과 묶음({ ... }) 그대로여야 해요(예산 칸이 필요 없으면 빼도 돼요)"
    if isinstance(b, dict) and "error" in b:
        return f"spec의 budget이 오류 결과예요({b['error']}). budget.py를 고쳐 다시 돌린 결과를 넣거나 budget을 빼 주세요"
    sw = spec.get("switch")
    if sw is not None and not (isinstance(sw, dict) and isinstance(sw.get("deadlines"), list) and _is_text(sw.get("summary"))
                               and all(isinstance(d, dict) and all(_is_text(d.get(f)) for f in ("name", "date", "rule")) for d in sw["deadlines"])):
        return "spec의 switch는 switch.py 결과 묶음({ ... }) 그대로여야 해요(갈아타기 기한 칸이 필요 없으면 빼도 돼요)"
    w = spec.get("watch")
    if w is not None and not (isinstance(w, dict) and isinstance(w.get("items"), list)
                              and all(isinstance(x, dict) and _is_text(x.get("label")) for x in w["items"])):
        return "spec의 watch는 watch.py summary --json 결과 묶음({ ... }) 그대로여야 해요(감시 단지 칸이 필요 없으면 빼도 돼요)"
    subs = spec.get("subscription")
    if subs is None: spec["subscription"] = []
    elif not isinstance(subs, list) or not all(isinstance(s, dict) and _is_text(s.get("name")) for s in subs):
        return 'spec의 subscription은 [{"name": "단지 이름", "note": "분양 시기·경쟁률 한 줄"}, ...] 모양이어야 해요(없으면 빼도 돼요)'
    return None

def _candidates_problem(spec):
    """후보마다 verdict·summary·checks"""
    for i, c in enumerate(spec["candidates"], 1):
        for k in ("verdict", "verdict_tone", "summary"):
            if c.get(k) is None: c[k] = ""
            elif not _is_text(c[k]): return f"{i}번째 후보의 {k}는 글자여야 해요"
            else: c[k] = str(c[k])   # 숫자로 써도 글자로(그냥 두면 그리다 멈춰 엉뚱한 안내가 나가요)
        checks = c.get("checks")
        if checks is None: c["checks"] = []
        elif not isinstance(checks, list) or not all(isinstance(x, dict) and all(_is_text(x.get(f)) for f in ("principle", "result", "why")) for x in checks):
            return (f'{i}번째 후보의 checks는 [{{"principle": "원칙 한 줄", "result": "통과·주의·미달 중 하나", "why": "숫자 근거"}}, ...] 모양이어야 해요'
                    "(세 칸 모두 글자로)")
    return None

def written_problem(spec):
    """스크립트 결과가 아니라 직접 써 넣는 칸(title·date·recommendation·checklist·subscription·checks·verdict·summary)의
    모양을 고친다. 뜻이 분명하면 바로 고치고(글자 하나 → 목록 하나, null → 빈 글자), 아니면 고칠 곳 한 줄을 돌려준다.
    그냥 두면 render가 「analyze·budget 결과가 손으로 고쳐졌어요」로 엉뚱한 곳을 가리키거나, checklist 글자가 한 글자씩 줄이 된다."""
    return (_head_problem(spec) or _recommendation_problem(spec) or _extras_problem(spec)
            or _candidates_problem(spec))

SPEC_HELP = ". 형식은 templates/spec_example.json을 보세요"

def load_spec(src):
    """spec 파일 → dict. 없음·폴더·인코딩·JSON 문법·묶음이 아닌 꼴은 고칠 곳 한 줄로 멈춘다."""
    if not src.exists(): raise SystemExit(f"spec 파일이 없어요: {src}{SPEC_HELP}")
    if src.is_dir(): raise SystemExit(f"spec 자리에 폴더를 넣었어요: {src}. spec JSON 파일 경로를 넣어 주세요")
    try: text = src.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError: raise SystemExit(f"spec 파일을 글자로 읽지 못했어요: {src}. UTF-8로 저장한 JSON 파일인지 확인해 주세요")
    if not text.strip(): raise SystemExit(f"spec 파일이 비어 있어요: {src}. analyze.py 결과를 넣어 다시 저장해 주세요{SPEC_HELP}")
    try: spec = json.loads(text)
    except json.JSONDecodeError as e:
        raise SystemExit(f"spec 파일이 올바른 JSON이 아니에요({e.lineno}번째 줄 {e.colno}번째 글자 근처). "
                         "쉼표 빠짐·따옴표 짝·마지막 쉼표를 확인해 주세요")
    if not isinstance(spec, dict):
        raise SystemExit("spec 파일은 { 로 시작하는 묶음 하나여야 해요(지금은 " + ("[ ]로 시작하는 목록" if isinstance(spec, list) else "글자나 숫자 하나") + ")" + SPEC_HELP)
    return spec

def candidates_problem(spec):
    """필수 칸(title·date·candidates)과 후보마다 analyze 결과가 온전한지. 문제면 고칠 곳 한 줄, 괜찮으면 None."""
    miss = [k for k in ("title", "date", "candidates") if k not in spec]
    if miss: return f"spec에 꼭 있어야 할 항목이 빠졌어요: {', '.join(miss)}{SPEC_HELP}"
    cands = spec["candidates"]
    if not isinstance(cands, list): return "spec의 candidates는 후보 목록([ ... ])이어야 해요" + SPEC_HELP
    if not cands: return "spec의 candidates가 비어 있어요. analyze.py로 본 후보를 1곳 이상 넣어 주세요"
    for i, c in enumerate(cands, 1):
        if not isinstance(c, dict):   # ["마포"]처럼 이름만 넣은 경우: analysis를 찾기 전에 모양부터
            return (f"{i}번째 후보가 {{ ... }} 묶음이 아니에요({json.dumps(c, ensure_ascii=False)[:30]}). "
                    '{"analysis": analyze.py 결과, "verdict": "한 줄 결론", ...} 모양으로 넣어 주세요. 형식은 templates/spec_example.json을 보세요')
        a = c.get("analysis")
        if isinstance(a, dict) and "error" in a:
            return f"{i}번째 후보의 analysis가 오류 결과예요({a['error']}). 그 단지는 빼거나 이름·지역을 고쳐 analyze.py를 다시 돌려 주세요"
        if not isinstance(a, dict) or not all(k in a for k in ("region", "apt", "area_m2", "price")):
            return f"{i}번째 후보의 analysis가 비었거나 일부만 있어요. analyze.py가 error 없이 낸 결과를 그대로 넣어 주세요"
    return None

def save_page(page, src, dst):
    """리포트 저장 → 실제 저장한 경로와 .html을 붙였는지. 폴더·spec 덮어쓰기·권한 문제는 한 줄로 멈춘다."""
    if dst.is_dir():
        raise SystemExit(f"출력 자리에 폴더를 넣었어요: {dst}. 파일 이름까지 넣어 주세요(예: {dst / '리포트.html'})")
    renamed = dst.suffix.lower() not in (".html", ".htm")
    if renamed: dst = dst.with_name(dst.name + ".html")   # 리포트.txt·확장자 없음 → 브라우저가 바로 여는 .html로
    if dst.exists() and dst.resolve() == src.resolve():
        raise SystemExit(f"출력 파일이 spec 파일과 같아요: {dst}. spec을 덮어쓰지 않게 다른 이름(예: {dst.with_name('리포트.html')})으로 넣어 주세요")
    try:
        write_atomic(dst, page)
    except OSError:
        raise SystemExit(f"리포트 파일을 저장하지 못했어요: {dst}. 권한이 없거나 없는 위치예요. 쓸 수 있는 폴더(예: ~/Desktop/리포트.html)로 다시 넣어 주세요")
    return dst, renamed

# PDF를 뽑을 브라우저(크롬 계열은 headless --print-to-pdf가 된다). K_REALESTATE_BROWSER로 직접 지정할 수 있다
BROWSER_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                 "/Applications/Chromium.app/Contents/MacOS/Chromium")
BROWSER_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge")
WIN_BROWSERS = (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")

def find_browser():
    """PDF용 브라우저 실행 파일 경로 또는 None. 지정(K_REALESTATE_BROWSER) → 맥 앱 → PATH → 윈도우 설치 폴더 순."""
    env = os.environ.get("K_REALESTATE_BROWSER", "").strip()
    if env: return env if pathlib.Path(env).expanduser().is_file() else None
    for p in BROWSER_PATHS:
        if pathlib.Path(p).is_file(): return p
    for n in BROWSER_NAMES:
        if (w := shutil.which(n)): return w
    for root in filter(None, (os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"))):
        for rel in WIN_BROWSERS:
            if (pathlib.Path(root) / rel).is_file(): return str(pathlib.Path(root) / rel)
    return None

PDF_FALLBACK = "HTML을 브라우저로 열고 인쇄 → 「PDF로 저장」을 누르면 같은 PDF가 나와요"

def make_pdf(html_path):
    """리포트 HTML 옆에 같은 이름 .pdf를 만든다 → (pdf 경로 또는 None, 안내 한 줄). 실패해도 HTML은 그대로 둔다."""
    exe = find_browser()
    if not exe:
        return None, "크롬이나 엣지를 못 찾아서 PDF는 못 만들었어요. " + PDF_FALLBACK
    pdf = html_path.with_suffix(".pdf")
    with tempfile.TemporaryDirectory() as prof:   # 따로 프로필을 써야 열려 있는 크롬 창과 부딪히지 않는다
        cmd = [exe, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}",
               "--no-pdf-header-footer", "--print-to-pdf-no-header",   # 날짜·파일 경로 머리말 빼기(새·옛 크롬 이름 둘 다)
               "--virtual-time-budget=8000",   # 웹 글꼴(Pretendard)을 받은 뒤 인쇄
               f"--print-to-pdf={pdf}", html_path.resolve().as_uri()]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        except (OSError, subprocess.SubprocessError):
            return None, "브라우저로 PDF를 만들다 멈췄어요. " + PDF_FALLBACK
    if not pdf.is_file() or pdf.stat().st_size == 0:
        return None, "브라우저가 PDF를 만들지 못했어요. " + PDF_FALLBACK
    return pdf, f"PDF도 만들었어요: {pdf}"

USAGE = ("사용법: python3 report.py <spec.json> <출력.html> [--pdf]\n"
         "  예: python3 report.py ../templates/spec_example.json ~/리포트-예시.html --pdf\n"
         "  --pdf: 같은 이름 .pdf도 만들기(A4, 크롬·엣지 필요. 못 찾으면 HTML만 만들고 안내)")

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a.strip().lower() not in ("--pdf", "-pdf")]
    want_pdf = len(args) < len(sys.argv) - 1
    if len(args) == 3 and args[2].strip().lower() == "pdf": args, want_pdf = args[:2], True   # 「… 리포트.html pdf」도
    sys.argv[1:] = args
    if len(sys.argv) != 3 or sys.argv[1] in ("-h", "--help"):
        usage(USAGE)
    for what, arg in (("spec JSON 파일", sys.argv[1]), ("출력 HTML 파일", sys.argv[2])):
        if not arg.strip():   # Path("")는 현재 폴더(.)가 돼서 「폴더를 넣었어요: .」로 헷갈리게 나온다
            raise SystemExit(f"{what} 경로가 비어 있어요. 예: python3 report.py ../templates/spec_example.json ~/리포트-예시.html")
    src, dst = pathlib.Path(sys.argv[1].strip()).expanduser(), pathlib.Path(sys.argv[2].strip()).expanduser()
    spec = load_spec(src)
    msg = candidates_problem(spec)
    if msg: raise SystemExit(msg)
    msg = written_problem(spec)
    if msg: raise SystemExit(msg + SPEC_HELP)
    try: page = render(spec)
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as e:
        what = f"(빠지거나 모양이 다른 항목: {e.args[0]})" if isinstance(e, KeyError) else ""
        raise SystemExit(f"spec 안의 analyze·budget 결과가 일부 빠졌거나 손으로 고쳐져서 리포트를 못 그렸어요{what}. "
                         "스크립트 결과를 손대지 말고 통째로 다시 넣어 주세요")
    dst, renamed = save_page(page, src, dst)
    print(f"리포트를 만들었어요: {dst}  (브라우저로 열면 돼요. " + ("PDF는 아래 줄)" if want_pdf else "PDF는 --pdf를 붙이거나 브라우저 인쇄 → PDF로 저장)")
          + ("\n브라우저로 바로 열리게 이름 끝에 .html을 붙였어요" if renamed else ""))
    if want_pdf: print(make_pdf(dst)[1])
