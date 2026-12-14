"""단지 하나(+평형)를 숫자로 진단 → JSON.
usage: python3 analyze.py "분당구" "파크뷰" [전용㎡ 예: 84, 84㎡, 34평] [--dong 정자동] [--months 36] [--jeonse-months 36]
이름이 부분일치로도 안 잡히면 다른 단지를 대신 진단하지 않고 error + did_you_mean(비슷한 이름)을 돌려준다.
같은 이름 단지가 여러 동에 있으면(송파 '현대' 등) 거래 많은 동을 쓰고 same_name_other_dongs로 알린다."""
import collections, json, sys, statistics, datetime, re
from common import eok, josa, usage, int_opt, unknown_opts, positionals, split_lumped, apt_word, ro
from rt import (typo_names, month_index, SUFFIX, SUFFIX_TAIL, suggest_names, several_names, several_names_msg, load_sgg, busy_complexes, collect, match_complex, prefixed_dong, name_key, months_back, to_num, locate_complex, resolve_sgg, province_name, AmbiguousRegion,
                apt_name, dong_name, area_type, is_direct, sale_rows, broker_rows, deal_price, deal_ym, deal_date, deal_order, ym_label,
                SAME_SIZE_M2, is_land_lease, LAND_LEASE_NOTE, is_unusual, peak_deal, pending_months, is_generic_name, find_sgg, find_sgg_addr)

REBUILD_AGE = 30   # 재건축 검토가 시작되는 통상 연한(find.py도 같은 기준)
NEAR_AGE = 25
PYEONG_M2 = 3.3058        # 1평 = 3.3058㎡
SUPPLY_PER_EXCLUSIVE = 1.33   # 공급면적 ≈ 전용 × 1.33 (34평형 ≈ 전용 84㎡)
YOY_MIN_MONTHS = 15   # 1년 전 대비는 10~14개월 전 거래와 비교하니 15개월 이상 모아야 한다

def med(xs): return statistics.median(xs) if xs else None
def med_won(xs):
    """금액(만원) 중위: 짝수 개면 두 값 평균이 69750.0처럼 찍히니 정수로 반올림한다."""
    m = med(xs)
    return None if m is None else int(round(m))
def med_price(rows):
    """거래들의 거래금액 중위(만원, 정수). 거래가 없으면 None."""
    return med_won([deal_price(r) for r in rows])
def med_deposit(rows):
    """전월세 거래들의 보증금 중위(만원, 정수). 없으면 None."""
    return med_won([to_num(r["deposit"]) for r in rows])
def pct(a, b): return round((a / b - 1) * 100, 1) if a and b else None
def building_age(build_year): return datetime.date.today().year - int(build_year) if build_year else None

def age_stage(build_year):
    """재건축 연한 단계: 'due'(30년+) · 'near'(25년+) · None. analyze·find가 같은 기준을 쓴다."""
    age = building_age(build_year)
    return "due" if age and age >= REBUILD_AGE else "near" if age and age >= NEAR_AGE else None

AGE_LABEL = {"due": "재건축 연한 도래", "near": "연한 임박"}   # find.py age_flag도 같은 이름표

def pick_area(rows, want):
    by = {}
    for r in rows: by.setdefault(area_type(r), []).append(r)
    if want and int(want + 1e-9) in by:
        best = int(want + 1e-9)   # 물은 평형 거래가 있으면 그 평형(상계주공7 41㎡를 물었는데 거래 많은 45㎡로 바꾸지 않게, watch와 같은 평형)
    elif want:
        near = [a for a in by if abs(a - want) <= SAME_SIZE_M2]   # find.py와 같은 기준: ±5㎡ 안에서 거래 많은 평형
        best = max(near, key=lambda a: (len(by[a]), -abs(a - want))) if near else min(by, key=lambda a: abs(a - want))
    else:
        best = max(by, key=lambda a: len(by[a]))
    return best, sorted(by.items(), key=lambda x: -len(x[1]))

def window(rows, months):
    keep = set(months)
    return [r for r in rows if r["ym"] in keep]

def newest(rows): return sorted(rows, key=deal_order, reverse=True)

def recent_price(brk, ms):
    """중개거래 → (시세, 쓴 거래들): 최근 6개월 최신 3건 중위, 6개월 안에 없으면 마지막 거래부터 6개월 안 최신 3건.
    watch summary도 이 기준을 써서 같은 단지 시세가 analyze·summary에서 다르게 나오지 않게 한다.
    마지막 거래 둘레로 묶는 건 해가 다른 거래를 섞지 않으려고(해운대 I PARK 205㎡ 2026-12: 2025.11 57억과 2024.11 39억의
    중위 48억이 시세가 돼, 마지막 거래가 최고가인데 「최고가 대비 -15.8%」로 보였음)"""
    rows = newest(window(brk, ms[:6]))[:3]
    if not rows and brk:
        last = month_index(newest(brk)[0])
        rows = [r for r in newest(brk) if last - month_index(r) < 6][:3]
    return med_price(rows), rows

LOW_FLOOR = 3   # 1~3층은 보통 몇 % 싸게 거래돼, 최근 3건이 다 여기면 시세가 낮게 잡힌다

def low_floor_note(recent_rows, brk6):
    """시세에 쓴 최근 거래(2건+)가 모두 1~3층이고 최근 6개월 4층 이상 거래가 3건+이면서 그 중위가 시세보다 높으면, 그 중위와 같이 보라는 한 줄.
    (양평역한라비발디 84㎡ 2026-12: 최근 3건이 2·2·3층이라 시세 4.77억, 4층 이상 6개월 중위 4.95억)"""
    fl = lambda r: to_num(r.get("floor") or 0)
    if len(recent_rows) < 2 or any(fl(r) > LOW_FLOOR for r in recent_rows): return None
    high = [r for r in brk6 if fl(r) > LOW_FLOOR]
    # 4층 이상이 오히려 싸면 「낮게 잡혔다」가 틀린 말(창원 무학 56㎡ 5층짜리: 최근 1·3·3층 4.95억, 4층 이상 4.65억)
    if len(high) < 3 or med_price(high) <= med_price(recent_rows): return None
    floors = "·".join(str(int(fl(r))) for r in recent_rows)
    return (f"최근 거래 {len(recent_rows)}건이 모두 저층({floors}층)이라 시세가 낮게 잡혔을 수 있어요. "
            f"최근 6개월 4층 이상 {len(high)}건 중위는 {eok(med_price(high))}이에요")   # 억·만 모두 받침이라 「이에요」

def price_block(rows, ms):
    """시세는 중개거래만(직거래는 가족 간 거래가 섞여 왜곡). 최근 6개월 최신 3건 중위, 없으면 마지막 거래부터 6개월 안 최신 3건."""
    brk = broker_rows(rows)
    brk6 = window(brk, ms[:6])
    recent, recent_rows = recent_price(brk, ms)
    # 1년 전 = 10~14개월 전(없으면 8~17개월 전). 15개월 미만으로 모았으면 그 창이 잘려 8개월 전과 비교하게 되니 비운다
    # 최근 6개월 거래가 없어 시세를 옛 거래로 잡았으면 그 거래가 1년 전 창에도 들어가니 빼고 본다
    # (헬리오시티 150㎡ 2026-12: 2026.02 한 건이 시세이자 1년 전 값이라 「1년 전 대비 0.0%」로 보였음)
    past = [r for r in brk if not any(r is x for x in recent_rows)]
    # 시세를 6개월 넘은 거래로 잡았으면 1년 전 창도 그 거래 달 기준으로 민다. 오늘 기준이면 4~8개월 차이를 「1년 전」이라 부르게 된다
    # (반포자이 194㎡ 2026-12: 시세 2026.04~06인데 2025.10~2026.02와 견줘 -2.1%, 그 거래 1년 전 2025.04~08과 견주면 +1.2%)
    k = ms.index(recent_rows[0]["ym"]) if recent_rows and recent_rows[0]["ym"] in ms[6:] else 0
    ago = ((med_price(window(past, ms[k + 10:k + 15])) or med_price(window(past, ms[k + 8:k + 18])))
           if len(ms) >= k + YOY_MIN_MONTHS else None)
    peak, lone, wait = peak_deal(brk)
    # lone·wait는 남은 최고가보다 비싼 것만 온다(수성 캐슬골드파크1단지 84㎡: 최고가 6.2억인데 「가장 비싼 6.17억은 뺐어요」로 보였음)
    # 특이 거래 판단 기준: 최근 6개월 중개거래 중위. 3건 미만이면 시세(최신 3건)와 같게 - 전체 기간 중위로 두면
    # 몇 년 전 싼 값이 기준이 돼 지금 시세 거래가 전부 「특이」로 찍힌다
    # 빠르게 오른 단지는 6개월 중위가 뒤처져 지금 시세 거래까지 「특이」로 찍히니(영통 마크원2단지 84㎡: 6개월 중위 9.3억,
    # 시세 11.4억 거래가 특이) 시세(최신 3건)와도 20% 넘게 차이 날 때만 특이로 봐요
    ref = med_price(brk6) if len(brk6) >= 3 else recent
    odd = lambda v: is_unusual(v, ref) and is_unusual(v, recent)
    return {"recent_median": recent, "recent_basis": [deal_ym(r) for r in recent_rows],
            "thin": len(brk6) < 3, "direct_count_12m": sum(is_direct(r) for r in window(rows, ms[:12])), "year_ago_median": ago, "yoy_pct": pct(recent, ago),
            "peak": deal_price(peak) if peak else None,
            "peak_when": deal_ym(peak) if peak else None,
            # 중개거래 1건뿐이면 시세와 최고가가 같은 거래라 비교가 아니다(watch summary와 같은 기준)
            "from_peak_pct": pct(recent, deal_price(peak)) if peak and len(brk) > 1 else None,
            **({"yoy_note": f"최근 6개월 중개거래가 없어 1년 전 대비는 마지막 시세({ym_label(ms[k])} 거래)와 그 1년 전 거래를 견줬어요"}
               if k and ago else {}),
            **({"peak_note": peak_note(lone, wait)} if lone or wait else {}),
            **({"low_floor_note": lf} if (lf := low_floor_note(recent_rows, brk6)) else {}),
            **({"no_broker_note": nb} if (nb := no_broker_note(rows, recent, len(ms))) else {}),
            "last_deals": [{"when": deal_date(r),
                            "price": deal_price(r), "floor": r.get("floor"), "direct": is_direct(r),
                            **({"unusual": True} if not is_direct(r) and odd(deal_price(r)) else {})}
                           for r in newest(rows)[:8]]}

def no_broker_note(rows, recent, months):
    """중개거래가 하나도 없고 직거래만 있어 시세를 비운 경우 한 줄(정선 도사곡주공 52㎡: 3년간 직거래 8건뿐인데 시세가 말없이 비었음)."""
    n = sum(is_direct(r) for r in rows)
    if recent is not None or not n: return ""
    return (f"최근 {months}개월 중개거래가 없고 직거래 {n}건만 있어서 시세를 비워 뒀어요. 직거래는 가족·지인 거래가 섞여 시세로 안 써요. "
            f"직거래 가격은 참고만 하고, 동네 중개사무소에 지금 호가를 물어보세요")

def peak_note(lone, wait):
    """최고가에서 뺀 거래 안내 한 줄: 앞뒤보다 혼자 튄 거래(lone)와 뒤 거래가 아직 없어 판단을 미룬 최근 거래(wait)."""
    top = lambda rs: max(rs, key=deal_price)
    say = lambda r: f"{eok(deal_price(r))}, {deal_ym(r)}"   # 4.685억 X → 4억 6,850만(리포트 가격과 같은 표기)
    parts = []
    if lone: parts.append(f"앞뒤 시세보다 15% 넘게 비싼 거래 {len(lone)}건(가장 비싼 {say(top(lone))})은 꼭대기층·특수 평면일 수 있어 최고가에서 뺐어요")
    if wait: parts.append(f"최근 거래 {len(wait)}건({say(top(wait))})은 둘레 시세보다 20% 넘게 비싼데 뒤 거래가 아직 적어서, "
                          "확인될 때까지 최고가에서 뺐어요. 다음 거래가 비슷하게 나오면 진짜 신고가예요")
    return ". ".join(parts)

def monthly_series(rows, ms):
    """월별 중개거래 중위가(오래된 달 → 최근). 거래 없는 달은 None."""
    by_month = {}
    for r in broker_rows(rows): by_month.setdefault(r["ym"], []).append(deal_price(r))
    return [{"ym": m, "median": med_won(by_month.get(m, [])), "n": len(by_month.get(m, []))} for m in reversed(ms)]

def six_vs_six(rows, ms, k=0):
    """ms[k:k+6] 거래 수와 그 직전 6개월 거래 수, 증감률. 모은 기간이 모자라면 None(0건 아님)."""
    a = len(window(rows, ms[k:k + 6])) if len(ms) >= k + 6 else None
    b = len(window(rows, ms[k + 6:k + 12])) if len(ms) >= k + 12 else None
    return {"last6m": a, "prev6m": b, "change_pct": round((a / b - 1) * 100, 1) if a is not None and b else None}   # 0건이면 -100%(pct는 0을 빈 값으로 봄)

def volume_block(rows, ms, today=None):
    """최근 6개월 vs 직전 6개월 거래 수. 최근 1~2달은 신고 기한(계약 후 30일) 안이라 덜 잡히니,
    그 달을 뺀 「신고 끝난 6개월」 비교(settled)도 같이 낸다. 거래량이 줄었다고 말할 땐 settled를 쓴다."""
    out = six_vs_six(rows, ms)
    if out["last6m"] is None: return out   # 6개월 미만으로 모으면 6개월 거래 수를 모름
    pend = [m for m in pending_months(today) if m in ms]
    if pend:
        k = len(pend)
        out["pending_months"] = [ym_label(m) for m in reversed(pend)]
        out["settled"] = {"months": f"{ym_label(ms[k + 5])}~{ym_label(ms[k])}" if len(ms) >= k + 6 else None, **six_vs_six(rows, ms, k)}
        span = out["settled"]["months"]
        out["note"] = (f"{'·'.join(out['pending_months'])} 거래는 아직 신고 기한(계약 후 30일) 안이라 더 늘 수 있어요"
                       + (f". 그래서 거래량 증감은 신고 기한이 지난 {span}끼리도 비교했어요" if out["settled"]["change_pct"] is not None else ""))
    return out

REGION_MIN_COMPLEXES = 5   # 비교할 단지가 이보다 적으면 지역 흐름을 내지 않는다

def region_unit(sgg_name):
    """지역 흐름 문장에 쓸 단위 말: 마포구 → 구, 삼척시·세종특별자치시 → 시, 울릉군 → 군(세종을 「구 안」이라 적지 않게)."""
    last = (sgg_name or "").split()[-1:] or [""]
    return last[0][-1] if last[0][-1:] in ("구", "시", "군") else "구"

def region_block(all_rows, ms, sgg_name=""):
    """구 전체 1년 변화: 같은 단지·같은 동·같은 평형끼리 최근 3개월 중위가 ÷ 10~14개월 전 중위가를 구하고
    그 변화율들의 중간값. 구 전체 ㎡당 중간값은 어떤 단지가 많이 팔렸는지에 따라 부호까지 뒤집혀서 쓰지 않는다
    (은평구 2026-12: ㎡당 -5.7% vs 같은 단지끼리 +11.2%)."""
    all_rows = broker_rows(all_rows)   # 단지 시세와 같은 기준: 중개거래만
    # 15개월 미만으로 모으면 1년 전 거래가 없어 비교 자체를 못 하니 complexes도 None(0이면 「비교할 단지가 없었다」로 읽힘)
    out = {"yoy_pct": None, "complexes": None, "trades_last6m": len(window(all_rows, ms[:6])) if len(ms) >= 6 else None}
    if len(ms) < YOY_MIN_MONTHS: return out
    now, ago, groups = set(ms[:3]), set(ms[10:15]), {}
    for r in all_rows:
        side = 0 if r["ym"] in now else 1 if r["ym"] in ago else None
        if side is not None:
            groups.setdefault((apt_name(r), dong_name(r), area_type(r)), ([], []))[side].append(deal_price(r))
    ratios = [med(a) / med(b) for a, b in groups.values() if a and b]
    out["complexes"] = len(ratios)
    if len(ratios) >= REGION_MIN_COMPLEXES:
        out["yoy_pct"] = round((med(ratios) - 1) * 100, 1)
        # 평형을 나눠 낸 숫자가 아니라서 「84㎡는 +1.1%」「254곳」처럼 읽지 않게 기준을 문장으로 같이 준다
        out["basis"] = f"{region_unit(sgg_name)} 안 모든 평형, 1년 전과 최근 3개월에 모두 거래된 단지·평형 {len(ratios)}묶음의 가운데값이에요"
    return out

def complex_seqs(rows):
    """거래들의 단지 번호(aptSeq) 모음. 전월세 자료에서 이름이 다르게 적힌 같은 단지를 잡을 때 쓴다."""
    return {r.get("aptSeq") for r in rows if r.get("aptSeq")}

BULK_LEASE_MIN = 3   # 같은 단지에서 끝자리까지 같은 보증금이 이만큼 신고되면 공공임대 묶음으로 본다

def bulk_deposits(rows):
    """공공임대(장기전세·매입임대) 묶음으로 보이는 보증금들. 100만 원 단위로 떨어지지 않는 금액(9억 5,940만 원)이
    같은 단지에서 BULK_LEASE_MIN번 넘게 나오면 시장 계약이 아니라 공공 기관이 정한 값이다
    (반포자이 59㎡: 시장 새 전세 13~14억 사이에 9억 5,940만 원 신규 15건이 섞여 중위가 9.59억, 흐름 -31%로 나왔다)."""
    def odd(v): return to_num(v or 0) % 100 != 0
    # 시장 갱신(직전 9억 5,000만 → 5% 올린 9억 9,750만)도 끝자리가 같아 큰 단지에선 겹친다(헬리오시티). 직전 보증금이
    # 딱 떨어지는 갱신은 세지 않고, 직전도 끝자리 금액인 갱신(공공임대 재계약 6억 9,875만 → 7억 3,368만)은 센다
    c = collections.Counter(to_num(r.get("deposit", 0)) for r in rows if odd(r.get("deposit"))
                            and not (r.get("contractType") == "갱신" and not odd(r.get("preDeposit"))))
    return {d for d, n in c.items() if n >= BULK_LEASE_MIN}

def complex_jeonse(rent_rows, names, dong=None, seqs=()):
    """같은 단지(이름이 names에 있거나 단지 번호가 seqs에 있음)·같은 동의 순수 전세(월세 0). 공공임대 묶음도 그대로."""
    return [r for r in rent_rows if (apt_name(r) in names or (r.get("aptSeq") and r.get("aptSeq") in seqs))
            and (not dong or dong_name(r) == dong) and to_num(r.get("monthlyRent", 0)) == 0]

def pure_jeonse(rent_rows, names, dong=None, seqs=()):
    """complex_jeonse에서 공공임대 묶음(bulk_deposits)을 뺀 것. 평형·계약 종류는 안 가린다."""
    same = complex_jeonse(rent_rows, names, dong, seqs)
    bulk = bulk_deposits(same)
    return [r for r in same if to_num(r.get("deposit", 0)) not in bulk]

JEONSE_LINE_MONTHS = 12   # 전세 선·흐름은 기본 최근 12개월만(전월세 자료는 매매보다 많아 36개월을 다 받으면 호출이 크게 늘어요)
JEONSE_MONTHS_MAX = 36    # --jeonse-months로 늘릴 수 있는 끝(「전세 3년 흐름」)
JEONSE_MIN_FRESH = 2   # 신규 전세가 이만큼은 있어야 신규만으로 중위를 낸다

def jeonse_block(rent_rows, names, area, sale_recent, ms, dong=None, seqs=()):
    """같은 단지의 최근 6개월 순수 전세(월세 0) 중위 보증금(신규 계약 우선). 전월세 자료는 단지 이름이 매매와 다를 수 있어
    (매매 '강남브리즈힐(토지임대부아파트)' ↔ 전월세 '강남브리즈힐') 단지 번호(aptSeq)가 같아도 같은 단지로 본다."""
    raw = complex_jeonse(window(rent_rows, ms[:6]), names, dong, seqs)
    bulk = bulk_deposits(raw)
    same = [r for r in raw if to_num(r.get("deposit", 0)) not in bulk]
    rs = [r for r in same if area_type(r) == area]
    # 갱신 계약은 5% 상한(계약갱신요구권)이라 지금 전세 시세보다 낮다(마포 84㎡ 신규 11억 vs 섞으면 10.5억).
    # 신규가 2건 이상이면 신규만, 아니면 전부 쓰고 갱신이 섞였다고 적는다
    fresh = [r for r in rs if r.get("contractType") != "갱신"]
    use = fresh if len(fresh) >= JEONSE_MIN_FRESH else rs
    dep = med_deposit(use)
    out = {"jeonse_median": dep, "n": len(use), "ratio_pct": round(dep / sale_recent * 100, 1) if dep and sale_recent else None}
    public = [to_num(r.get("deposit", 0)) for r in raw if area_type(r) == area and to_num(r.get("deposit", 0)) in bulk]
    if public:
        out["public_excluded"] = len(public)
        out["public_note"] = (f"보증금이 끝자리까지 같은 계약({', '.join(eok(d) for d in sorted(set(public)))}) {len(public)}건은 "
                              "장기전세 같은 공공임대로 보여 전세 시세에서 뺐어요")
    if len(use) < len(rs):
        out["renewals_excluded"] = len(rs) - len(use)
    elif use and len(fresh) < len(rs):
        out["basis_note"] = ((f"새 계약이 {len(fresh)}건뿐이라" if fresh else "새 계약이 없어서") + f" 5% 상한이 걸린 갱신 계약 {len(rs) - len(fresh)}건도 섞었어요. "
                             "지금 전세 시세는 이보다 조금 높을 수 있어요")
    if not rs and rent_rows:   # 전세가율이 왜 비었는지 + 같은 단지 다른 평형 전세는 있는지
        other = collections.Counter(map(area_type, same))
        out["note"] = (f"최근 6개월 이 단지 전용 {area}㎡ 순수 전세(월세 0) 신고가 없어 전세가율을 비워 뒀어요"
                       + (". 같은 단지 다른 평형 전세: " + ", ".join(f"{a}㎡ {n}건" for a, n in other.most_common(3))
                          if other else ""))
    return out

REDEV_LINKS = {"11": "서울 정비사업 정보몽땅 https://cleanup.seoul.go.kr",
               "41": "경기도 부동산포털 정비사업 https://gris.gg.go.kr",
               "28": "인천 도시정비 추진현황(공공데이터포털 15055212) https://www.data.go.kr/data/15055212/fileData.do",
               "26": "부산 정비사업 정보(공공데이터포털 3069406) https://www.data.go.kr/data/3069406/openapi.do"}

def rebuild_block(build_year, code):
    stage = age_stage(build_year)
    flag = f"{AGE_LABEL[stage]}({REBUILD_AGE if stage == 'due' else NEAR_AGE}년+)" if stage else None
    return {"age": building_age(build_year), "flag": flag, "check_at": REDEV_LINKS.get(code[:2], "시·군·구청 도시정비 담당 부서")}


def pick_names(trades, q, cands):
    """같은 단지로 볼 이름만 고른다: 정확히 같은 이름이 있으면 그것 + 같은 동의 '1단지·2차' 변형만.
    '현대'처럼 흔한 이름의 부분일치(현대백조·강변현대 …)는 합치지 않는다."""
    hit = [c for c, n in cands if n]
    if not hit: return [cands[0][0]]
    qn = name_key(q)
    exact = [c for c in hit if name_key(c) == qn]
    if exact: return exact[:1]   # 정확히 같은 이름이 있으면 그 단지만('현대'와 '현대2'는 다른 단지)
    base = hit[0]
    dongs = {}   # 이름 → 거래 있는 동들(후보마다 구 전체 거래를 다시 훑지 않게 한 번에)
    for r in trades: dongs.setdefault(apt_name(r), set()).add(dong_name(r))
    dongs_of = lambda name: dongs.get(name, set())
    dong = dongs_of(base)
    bk = name_key(base)   # 줄기 = base에서 물은 말이 끝나는 데까지('래미안푸르지오' → '마포래미안푸르지오', 1~4단지를 같이 본다)
    stem = bk[:bk.index(qn) + len(qn)] if qn in bk else bk
    # 덜 친 이름('래미안푸르지'·'마포래미안')이면 줄기가 단어 중간에서 끊겨 1~4단지를 못 합치니, base가 '…4단지'처럼 번호 단지일 때만
    # 번호를 뗀 이름까지 늘린다. base에 번호가 없으면('프리빌리지') 이름을 다 친 것과 같게 그 단지만 본다
    root = SUFFIX_TAIL.sub("", bk)
    if root != bk and len(root) > len(stem) and root.startswith(stem): stem = root
    same = [c for c in hit if name_key(c).startswith(stem) and SUFFIX.match(name_key(c)[len(stem):])
            and dongs_of(c) & dong]
    return [base] + [c for c in same if c != base]

def merged_label(names, apt_q):
    """합쳐 본 단지들의 공통 이름('마포래미안푸르지오1단지'·'…4단지' → '마포래미안푸르지오'). 물은 말이 '푸르지오'·'레미안…'처럼
    일부·오타여도 실제 이름으로 적는다. 공통 부분이 물은 말보다 짧으면 물은 말 그대로."""
    first, last = min(names), max(names)   # 정렬했을 때 처음·끝의 공통 앞부분 = 모두의 공통 앞부분
    n = next((i for i, (a, b) in enumerate(zip(first, last)) if a != b), min(len(first), len(last)))
    common = first[:n].rstrip("( ")
    return common if len(name_key(common)) >= len(name_key(apt_q)) else apt_q

def pick_dong(rows, want=None):
    """같은 이름 단지가 여러 동에 있을 때 쓸 동 → (동, {동: 거래수}). want가 없으면 거래 많은 동."""
    counts = collections.Counter(map(dong_name, rows))
    return (want or max(counts, key=counts.get)), counts

def match_dong(dongs, want):
    """--dong 값을 실제 동 이름으로: '정자동' 그대로, '정자'처럼 동·읍·면을 빼고 넣어도 받는다. 없으면 None."""
    if want in dongs: return want
    return next((d for d in dongs if d in (f"{want}동", f"{want}읍", f"{want}면")), None)

def not_found(where, apt_q, months, cands, trades=()):
    """단지 이름이 부분일치로도 안 잡혔을 때의 결과: error + did_you_mean(비슷한 이름), 그것도 없으면 hint
    (이 지역 거래 많은 단지 5곳을 같이 적어 고를 거리를 준다)."""
    busy = [n for n, _ in busy_complexes(trades)]
    tip = f" 이 지역에서 거래가 많은 단지: {', '.join(busy)}." if busy else ""
    if is_generic_name(apt_q):   # '강릉 아파트'로 물으면 이름에 '아파트'가 붙은 아무 단지를 진단하지 않는다
        return {"error": f"'{apt_q}'만으로는 단지를 고를 수 없어요. 단지 이름을 넣어 주세요", "did_you_mean": [],
                "hint": f"단지 이름을 짧게(예: 래미안, 푸르지오) 넣어 주세요.{tip}"}
    parts = several_names(apt_q)
    similar = suggest_names([n for n, _ in cands], apt_q)
    if parts:   # '래미안푸르지오, 마포자이'를 한 칸에: 실제 이름에도 쉼표가 있어 못 찾았을 때만 알린다
        return {"error": f"{where}에서 '{apt_q}' 이름의 단지를 못 찾았어요",
                "did_you_mean": similar,
                "hint": several_names_msg(parts, f'python3 analyze.py "{where}" "{parts[0]}" 84') + ". 두 단지를 견주려면 각각 진단한 뒤 리포트에 같이 넣으면 돼요"}
    return {"error": f"{where}에서 최근 {months}개월 '{apt_q}' 거래를 못 찾았어요",
            "did_you_mean": similar,
            **({} if cands else {"hint": f"비슷한 이름도 없어요.{tip} 단지 이름을 짧게(예: 래미안, 푸르지오) 넣거나, 지역이 맞는지 확인해 주세요"})}

def sibling_gu_hit(code, sgg_name, apt_q, probe_months=12, typo=False):
    """'전주시 완산구'처럼 시 안의 구를 넣었는데 단지가 없으면 같은 시 다른 구에서 이름을 찾는다
    (에코시티는 덕진구). 찾으면 {"region", "region_code", "apt", "n"}, 없으면 None. 시 밑 구가 아닌 곳은 안 찾는다.
    typo면 같은 이름이 어느 구에도 없을 때 오타로 보이는 이름이 있는 구를 {"typo": [이름들], "n": 0}과 함께 돌려준다."""
    parts = sgg_name.split()
    if len(parts) != 3 or not parts[1].endswith("시"): return None
    city = " ".join(parts[:2]) + " "
    best = None
    for c, n in load_sgg().items():
        if c == code or not n.startswith(city): continue
        rows = collect("trade", c, probe_months)
        hit = next(((x, k) for x, k in match_complex(rows, apt_q) if k), None)
        if hit and (best is None or hit[1] > best["n"]): best = {"region": n, "region_code": c, "apt": hit[0], "n": hit[1], "months": probe_months}
        # 같은 이름은 없지만 한두 자모 오타로 보이는 이름('힐스테이드' → 흥덕구 힐스테이트청주센트럴2차)은 정확한 이름이 어디에도 없을 때만
        elif typo and best is None and (t := typo_names(rows, apt_q)):
            best = {"region": n, "region_code": c, "apt": t[0], "n": 0, "months": probe_months, "typo": t[:3]}
    return best

def sibling_gu_text(alt):
    """sibling_gu_hit 결과 → (시 이름, 구 이름, 안내 머리 「같은 전주시의 덕진구에 '에코시티더샵' 거래가 있어요(최근 12개월 3건)」).
    analyze 진단·watch add가 같이 쓴다."""
    city, gu = alt["region"].split()[-2:]
    if alt.get("typo"):
        names = ", ".join(f"'{t}'" for t in alt["typo"])
        return city, gu, f"같은 {city}의 {gu}에 비슷한 이름 {names}{josa(alt['typo'][-1], '이', '가')} 있어요(이름 오타일 수 있어요)"
    return city, gu, f"같은 {city}의 {gu}에 '{alt['apt']}' 거래가 있어요(최근 {alt.get('months', 12)}개월 {alt['n']}건)"

def older_hit(code, apt_q, months, probe_months=36):
    """--months를 짧게 줘서 못 찾았을 때, 36개월 안에는 그 이름 거래가 있는지 → {"apt", "last"} 또는 None.
    없는 이름처럼 「비슷한 이름도 없어요」로 안내하지 않으려고. 기본 36개월이면 다시 부르지 않는다."""
    if months >= probe_months or is_generic_name(apt_q): return None
    rows = sale_rows(collect("trade", code, probe_months))
    names = {n for n, k in match_complex(rows, apt_q) if k}
    if not names: return None
    last = max((r for r in rows if apt_name(r) in names), key=deal_order)
    return {"apt": apt_name(last), "last": deal_date(last)}

def analyze(area_q, apt_q, want_area=None, months=36, dong=None, jeonse_months=JEONSE_LINE_MONTHS):
    # 구가 여러 곳이면 단지가 있는 구를 고르려고 거래를 미리 받는다. 진단 기간보다 길게 받으면 그만큼 API만 더 부르니 맞춘다
    try: code, sgg_name = locate_complex(area_q, apt_q, probe_months=min(12, months))
    except AmbiguousRegion as e: return {"error": str(e), "candidates": e.names}
    trades = sale_rows(collect("trade", code, months))
    if not trades:
        return {"error": f"{sgg_name}에는 최근 {months}개월 아파트 매매 신고가 한 건도 없어요. --months를 늘리거나 이웃 지역을 넣어 보세요",
                "did_you_mean": []}
    cands = match_complex(trades, apt_q)
    if not any(c for _, c in cands):   # 부분일치 0건: 비슷한 이름으로 몰래 바꿔 진단하지 않는다
        out = not_found(sgg_name if province_name(area_q) or len(resolve_sgg(area_q)) == 1 else area_q, apt_q, months, cands, trades)
        # 이름이 아닌 말(아파트·래미안 같은 일반 이름)이면 옆 구를 훑지 않는다: 구마다 12번씩 API를 부르고 결과도 버리니까
        if not is_generic_name(apt_q) and (alt := sibling_gu_hit(code, sgg_name, apt_q, min(12, months), typo=not typo_names(trades, apt_q))):
            out["elsewhere"] = alt
            city, gu, head = sibling_gu_text(alt)
            if alt.get("typo"): out["did_you_mean"] = alt["typo"]
            out["hint"] = f"{head}. " + (f"그 단지라면 지역을 '{city} {gu}', 단지를 '{alt['apt']}'로 넣어 다시 진단해 주세요" if alt.get("typo")
                                         else f"지역을 '{city} {gu}'로 넣어 다시 진단해 주세요")
        elif (older := older_hit(code, apt_q, months)):
            out["error"] = f"{apt_word(apt_q, quote=True)}는 있지만 최근 {months}개월에는 매매 거래가 없어요"
            out["hint"] = f"마지막 거래는 {older['last']}({older['apt']})예요. --months를 빼거나(기본 36개월) 늘려서 다시 진단해 주세요"
            out["did_you_mean"] = []
        return out
    mine, names, use_dong, dongs_all = narrow(trades, apt_q, cands, dong)
    if use_dong is None:
        return {"error": f"{sgg_name} {dong}에서 '{apt_q}' 거래를 못 찾았어요. 이 이름의 단지는 {', '.join(dongs_all)}에 있어요",
                "dongs": list(dongs_all), "hint": "--dong을 빼거나 dongs에 있는 동 이름으로 다시 넣어 주세요"}
    return diagnosis(code, sgg_name, apt_q, trades, mine, names, use_dong, dongs_all, cands, want_area, months, jeonse_months)

def narrow(trades, apt_q, cands, dong=None):
    """구 전체 거래를 이 단지·이 동으로 좁힌다 → (거래들, 합쳐 볼 이름들, 쓴 동, {동: 거래수}).
    --dong이 이 이름의 단지가 없는 동이면 쓴 동이 None."""
    names = pick_names(trades, apt_q, cands)
    mine = [r for r in trades if apt_name(r) in names]
    want, dongs_all = pick_dong(mine, dong or prefixed_dong(trades, apt_q))   # '여의도시범'이면 여의도동 '시범'(다른 동 '시범' X)
    use_dong = match_dong(dongs_all, want)
    if use_dong is None: return mine, names, None, dongs_all
    mine = [r for r in mine if dong_name(r) == use_dong]   # 같은 이름 다른 동 단지(송파 '현대' 3곳 등) 분리
    return mine, [n for n in names if any(apt_name(r) == n for r in mine)], use_dong, dongs_all

def fresh_jeonse(rent_rows, names, area, dong=None, seqs=()):
    """같은 단지·같은 평형 순수 전세(월세 0) 새 계약. 갱신 계약은 5% 상한이라 흐름 볼 때 뺀다."""
    return [r for r in pure_jeonse(rent_rows, names, dong, seqs) if area_type(r) == area and r.get("contractType") != "갱신"]

def jeonse_monthly(rows, ms, jm=JEONSE_LINE_MONTHS):
    """fresh_jeonse 결과의 월별 중위 보증금(오래된 달 → 최근). 전월세를 받은 최근 jm개월만 낸다(그 밖의 달을 n 0으로 적으면
    「2024년엔 전세 0건」으로 읽혀서). 신고가 없는 달은 median None(그래프에서 그 구간은 점선)."""
    by = {}
    for r in rows: by.setdefault(r["ym"], []).append(to_num(r["deposit"]))
    return [{"ym": m, "median": med_won(by.get(m, [])), "n": len(by.get(m, []))} for m in reversed(ms[:jm])]

JEONSE_TREND_MIN = 2   # 앞 3달·최근 3달에 새 전세가 이만큼은 있어야 흐름을 낸다

def jeonse_trend(rows, ms12):
    """받은 기간(기본 12개월, --jeonse-months면 그만큼) 중 앞 3달 새 전세 중위 → 최근 3달 중위.
    한 달 2~5건이라 달끼리 비교하면 흔들려서 3달씩 묶는다."""
    old, new = window(rows, ms12[-3:]), window(rows, ms12[:3])
    if len(ms12) < JEONSE_LINE_MONTHS or len(old) < JEONSE_TREND_MIN or len(new) < JEONSE_TREND_MIN: return None
    a, b = med_deposit(old), med_deposit(new)
    return {"from": a, "to": b, "change_pct": pct(b, a), "n_from": len(old), "n_to": len(new),
            "from_months": f"{ym_label(ms12[-1])}~{ym_label(ms12[-3])}", "to_months": f"{ym_label(ms12[2])}~{ym_label(ms12[0])}"}

def rent_rows(code, jm=JEONSE_LINE_MONTHS):
    """최근 jm개월 전월세 → (거래들, 못 받은 이유 또는 None). 전월세 API 미신청·접속 끊김이어도 매매 진단은 살린다."""
    try: return collect("rent", code, jm), None
    except SystemExit as e: return [], str(e)

def area_notes(want_area, area, areas, months=36):
    """고른 평형 안내 → (area_note, area_auto_note). 물은 평형 거래가 없어 다른 평형으로 봤으면 area_note,
    평형을 안 물었으면 거래 많은 평형으로 봤다는 area_auto_note(다른 평형 2개까지). 해당 없으면 None.
    --months를 기본(36)보다 짧게 줬으면 「최근 N개월에」 없다고, 기간을 늘리면 나올 수 있다고 덧붙인다(은마 76㎡ --months 1)."""
    if not want_area:
        others = [f"{a:g}㎡ {len(r)}건" for a, r in areas if a != area][:2]
        return None, f"평형을 정하지 않아 거래가 가장 많은 전용 {area:g}㎡로 봤어요" + (f". 다른 평형: {', '.join(others)}" if others else "")
    short = months < 36
    head = f"최근 {months}개월에 " if short else ""
    tail = ". --months를 빼면(기본 36개월) 그 평형 거래가 나올 수 있어요" if short else ""
    if abs(area - want_area) > SAME_SIZE_M2:
        return f"{head}전용 {want_area:g}㎡ 거래가 없어서 가장 가까운 {area}㎡로 봤어요. 다른 평형은 areas를 보고 다시 골라 주세요{tail}", None
    if area != int(want_area + 1e-9):
        near = [a for a, _ in areas if abs(a - want_area) <= SAME_SIZE_M2]   # 가까운 평형이 하나뿐이면 「거래가 많은」이 아니다(목동7 89㎡ 2건)
        how = "가까운 평형 중 거래가 많은" if len(near) > 1 else "가장 가까운"
        return f"{head}전용 {want_area:g}㎡ 거래가 없어서 {how} {area}㎡로 봤어요. 다른 평형은 areas를 보고 다시 골라 주세요{tail}", None
    return None, None

def other_with_area(trades, cands, names, want_area):
    """물은 평형이 고른 단지에 없을 때, 이름이 비슷한 다른 단지(cands) 중 그 평형(±5㎡) 거래가 가장 많은 곳 → (이름, 평형, 건수) 또는 None.
    대구 수성 '힐스테이트 59'가 59㎡ 없는 황금엘포레로 잡혀도 59㎡가 있는 힐스테이트황금동을 알려 주려고."""
    others = {c for c, n in cands if n and c not in names}
    if not want_area or not others: return None
    hits = collections.Counter((apt_name(r), area_type(r)) for r in trades
                               if apt_name(r) in others and abs(area_type(r) - want_area) <= SAME_SIZE_M2)
    if not hits: return None
    (name, area), n = max(hits.items(), key=lambda x: (x[0][1] == int(want_area + 1e-9), x[1]))
    return name, area, n

def diagnosis(code, sgg_name, apt_q, trades, mine, names, use_dong, dongs_all, cands, want_area, months, jm=JEONSE_LINE_MONTHS):
    """좁힌 거래로 진단 결과(dict)를 만든다: 평형 고르기 → 시세·월별·거래량·구 흐름·전세·재건축."""
    build_year = mine[0].get("buildYear")
    apt = names[0] if len(names) == 1 else f"{merged_label(names, apt_q)} ({len(names)}개 단지 합산)"
    area, areas = pick_area(mine, want_area)
    mine_a = [r for r in mine if area_type(r) == area]
    area_note, area_auto_note = area_notes(want_area, area, areas, months)
    if area_note and abs(area - want_area) > SAME_SIZE_M2 and (alt := other_with_area(trades, cands, names, want_area)):
        area_note += f". 이름이 비슷한 {alt[0]}에는 전용 {alt[1]}㎡ 거래가 {alt[2]}건 있어요. 그 단지를 물은 거면 단지 이름을 '{alt[0]}'처럼 넣어 다시 진단해 주세요"
    ms = months_back(months)
    price = price_block(mine_a, ms)
    rents, rent_err = rent_rows(code, jm)
    seqs = complex_seqs(mine)
    jeonse = jeonse_block(rents, names, area, price["recent_median"], months_back(6), use_dong, seqs)
    fresh = fresh_jeonse(rents, names, area, use_dong, seqs)
    j_line = jeonse_monthly(fresh, ms, jm)
    if sum(1 for m in j_line if m["median"]) >= 2: jeonse["monthly"] = j_line
    trend = jeonse_trend(fresh, months_back(jm))
    if trend and not rent_err: jeonse["trend"] = trend
    if jm != JEONSE_LINE_MONTHS: jeonse["months"] = jm
    if rent_err: jeonse["error"] = f"전세 자료를 못 받아 전세가율은 비워 뒀어요. 이유: {rent_err}"
    return {"region": sgg_name, "region_code": code, "apt": apt, "included_names": names, "dong_used": use_dong,
            "same_name_other_dongs": [d for d in dongs_all if d != use_dong], "other_names": [c[0] for c in cands if c[0] not in names][:4],
            "area_m2": area, "pyeong_hint": round(area / PYEONG_M2 * SUPPLY_PER_EXCLUSIVE), "areas": [(a, len(r)) for i, (a, r) in enumerate(areas) if i < 6 or a == area],
            "build_year": build_year, "rebuild": rebuild_block(build_year, code), "dong": mine[0].get("umdNm"),
            "price": price, "monthly": monthly_series(mine_a, ms), "volume": volume_block(mine_a, ms), "region_trend": region_block(trades, ms, sgg_name),
            "jeonse": jeonse,
            "as_of": datetime.date.today().isoformat(), "months": months,
            **({"area_note": area_note} if area_note else {}),
            **({"area_auto_note": area_auto_note} if area_auto_note else {}),
            **({"land_lease": LAND_LEASE_NOTE} if any(map(is_land_lease, mine)) else {}),
            **({"months_note": "1년 전 대비(yoy)를 보려면 --months 15 이상으로 넣어 주세요"} if months < YOY_MIN_MONTHS else {})}

# 공급÷전용 비율은 단지마다 1.24(오래된 단지)~1.42(새 단지)라서 같은 전용 84㎡가 32평~36평으로 불린다.
# 그 범위에 대표 평형(전용 59·84㎡)이 들어가면 그 평형으로, 아니면 보통 비율 1.33으로 바꾼다
SUPPLY_RATIO_RANGE = (1.24, 1.42)
COMMON_TYPES = ((59.9, 59), (84.9, 84))   # (실제 전용 크기, 부르는 이름)

def pyeong_to_m2(p):
    """공급 평형 → 전용㎡. 32평·36평 → 84, 24평·25평 → 59, 그 밖은 평×3.3058÷1.33(소수 첫째 자리)."""
    lo, hi = p * PYEONG_M2 / SUPPLY_RATIO_RANGE[1], p * PYEONG_M2 / SUPPLY_RATIO_RANGE[0]
    for real, label in COMMON_TYPES:
        if lo <= real <= hi: return label
    return round(p * PYEONG_M2 / SUPPLY_PER_EXCLUSIVE, 1)

def pyeong_mixup_hint(raw, areas):
    """'84평'처럼 전용㎡ 숫자에 평을 붙인 실수 같으면 한 줄(84평은 전용 약 208㎡라 거래가 없다)."""
    n = float(re.match(r"\s*(\d+(?:\.\d+)?)", raw).group(1))
    if not any(abs(a - n) <= SAME_SIZE_M2 for a, _ in areas): return ""
    return f". 전용 {n:g}㎡를 말한 거면 '평' 없이 {n:g}로 넣어 주세요({n:g}평은 전용 약 {pyeong_to_m2(n):g}㎡예요)"

def pyeong_small_hint(raw):
    """'34'·'24'처럼 단위 없이 흔한 평형 숫자를 넣어 전용 34㎡(원룸 크기)로 읽힌 경우 한 줄. 34평·24평이 대표 평형(84·59)일 때만."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", str(raw or ""))
    if not m: return ""
    n = float(m.group(1)); m2 = pyeong_to_m2(n)
    if m2 not in (59, 84): return ""
    return f"단위 없이 넣은 {n:g}{josa(f'{n:g}', '은', '는')} 전용 {n:g}㎡(원룸 크기)로 읽었어요. {n:g}평(전용 약 {m2}㎡)을 말한 거면 {n:g}평 또는 {m2}로 넣어 주세요"

NATIONAL_SIZE = re.compile(r"\s*(?:국평|국민\s*평형|국민\s*주택\s*규모)\s*")

def parse_area(s):
    """'84', '84㎡', '84m2', '전용84', '84A'·'84B타입'(분양 타입), '34평'·'34py'(공급 평형 → 전용, pyeong_to_m2) → 전용㎡ 숫자"""
    if NATIONAL_SIZE.fullmatch(s or ""): return 84.0   # 국민평형 = 전용 84㎡(85㎡ 이하)
    m = re.match(r"^\s*(?:전용\s*)?(\d+(?:\.\d+)?)\s*(평형|평|py|㎡|m2|제곱미터)?\s*(?:[A-Za-z]?\s*(?:타입|형)?)\s*$", s or "", re.I)
    if not m and re.match(r"^\s*(?:전용\s*)?-\s*\d", s or ""): raise SystemExit(f"전용면적은 0보다 큰 숫자로 넣어 주세요('{s}'). 예: 84 또는 34평")
    if not m: raise SystemExit(f"전용면적 '{s}'{josa(s, '을', '를')} 못 읽었어요. 84 또는 84㎡ 또는 34평처럼 넣어 주세요")
    v = float(m.group(1))
    if (m.group(2) or "").lower() in ("평", "평형", "py"): v = pyeong_to_m2(v)
    if not 10 <= v <= 300:
        seen = f"전용 약 {v:.0f}㎡로 " if (m.group(2) or "").lower() in ("평", "평형", "py") else ""
        raise SystemExit(f"전용면적 값('{s}')이 {seen}너무 {'작아요' if v < 10 else '커요'}. 아파트 전용면적은 10~300㎡ 안에서 넣어 주세요(예: 59, 84 또는 34평)")
    return v

def pyeong_big_hint(raw):
    """'84평'처럼 흔한 전용㎡ 숫자(49~135)에 평을 붙여 아주 큰 집(전용 135㎡ 넘음)이 된 경우 한 줄. 거래 목록 없이도 쓴다(find·watch)."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*평", str(raw))
    if not m: return ""
    n = float(m.group(1))
    if not 49 <= n <= 135 or pyeong_to_m2(n) <= 135: return ""
    return f"{n:g}평은 전용 약 {pyeong_to_m2(n):g}㎡인 아주 큰 집이에요. 전용 {n:g}㎡(약 {round(n / PYEONG_M2 * SUPPLY_PER_EXCLUSIVE)}평)를 말한 거면 '평'을 빼고 {n:g}만 넣어 주세요"

SIZE_WORD = re.compile(r"\s*(?:전용\s*)?-?\d+(?:\.\d+)?\s*(?:평형|평|py|㎡|m2|제곱미터)?\s*(?:[A-Za-z]?\s*(?:타입|형)?)\s*", re.I)

def is_size_word(w):
    """전용면적 자리 낱말인지(84·84㎡·34평·84A·국평). '2단지'처럼 숫자로 시작하는 이름은 아니다."""
    return bool(SIZE_WORD.fullmatch(w) or NATIONAL_SIZE.fullmatch(w))

def order_mixup(args, cmd):
    """지역·단지 이름·전용㎡ 순서가 뒤바뀐 입력(마포래미안푸르지오 마포구 84 · 84 마포구 래미안 · 마포구 84 래미안)이면
    바른 순서로 다시 쓴 예와 함께 한 줄, 아니면 ''. 첫 칸이 지역으로 읽히고 면적이 맨 끝이면 손대지 않는다."""
    a = [w for w in args[:3] if w.strip()]
    if len(a) < 2: return ""
    size_at = [i for i, w in enumerate(a) if is_size_word(w)]
    first_ok = not is_size_word(a[0]) and bool(find_sgg_addr(a[0]))
    if first_ok and (not size_at or size_at == [len(a) - 1]): return ""
    region = next((w for w in a if not is_size_word(w) and find_sgg_addr(w)), None)
    if not region: return ""   # 지역으로 읽히는 칸이 없으면 순서 문제가 아니라 지역 이름 문제(원래 안내로)
    size = next((a[i] for i in size_at), None)
    apt = [w for w in a if w not in (region, size)]
    if len(apt) != 1: return ""
    q = lambda w: f'"{w}"' if " " in w else w
    fixed = " ".join(q(w) for w in [region, apt[0]] + ([size] if size else []))
    return f"순서가 바뀐 것 같아요. 지역 → 단지 이름 → 전용㎡ 순서로 넣어 주세요. 예: python3 {cmd} {fixed}"

def split_words(args):
    """따옴표 없이 띄어 쓴 [지역…, 단지명…, 전용㎡] → [지역, 단지명, 전용㎡]. 앞 두 낱말을 합친 지역이 앞 낱말 하나보다 좁게 잡히면
    (창원 성산구 대동 84, 서울 중구 ...) 지역으로 합치고, 아니면 가운데를 단지 이름으로 합친다(마포구 마포 래미안 푸르지오 84).
    마지막 낱말이 면적이 아니면 면적 없이 [지역, 단지명](analyze는 면적을 빼도 된다)."""
    size = args[-1:] if len(args) >= 3 and is_size_word(args[-1]) else []
    words = args[:len(args) - len(size)]
    if len(words) > 2:
        two = find_sgg(f"{words[0]} {words[1]}")
        if two and len(two) < len(find_sgg(words[0])):
            return [f"{words[0]} {words[1]}", " ".join(words[2:])] + size
    return [words[0], " ".join(words[1:])] + size

def regroup_lumped(pos):
    """'송파구 헬리오시티 84'처럼 지역·단지·면적이 따옴표 하나로 묶였거나(1칸), 따옴표 없이 띄어 써 4칸 넘게 들어온 위치 인자를
    [지역, 단지명(, 전용㎡)]로 다시 나눈다. 고칠 게 없으면 그대로."""
    words = " ".join(pos).split()
    lumped = any(len(x.split()) > 1 for x in pos) and len(pos) < 3
    loose = len(pos) > 3 or (len(pos) == 3 and not is_size_word(pos[2]))   # 창원 의창 유니시티 84 · 창원 의창 유니시티
    if not (lumped or loose) or len(words) < 2: return pos
    out = split_words(words)
    # 세 칸인데 셋째가 면적이 아니면(마포구 래미안 abc) 앞 두 칸이 지역일 때만 나눈다. 아니면 「세 번째 칸」 안내로
    return out if len(pos) != 3 or " " in out[0] else pos

VALUE_OPTS = ("--dong", "--months", "--jeonse-months")   # 뒤 한 칸이 값인 옵션
ARG_OPTS = VALUE_OPTS + ("--size",)   # 사용자가 넣는 옵션 전부(--size는 size_to_positional이 세 번째 칸으로 바꾼다)
USAGE = '사용법: python3 analyze.py "<지역>" "<단지명>" [전용㎡ 또는 --size 84] [--dong <동>] [--months 36] [--jeonse-months 36]'

def size_to_positional(argv):
    """find.py처럼 --size 84로 넣어도 세 번째 자리(전용㎡)로 받는다 → 바꾼 argv. 단지명이 없으면 숫자를 단지명으로 읽지 않게 ['--help']."""
    if "--size" not in argv[:-1]: return argv
    i = argv.index("--size"); size = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    pos = positionals(argv, VALUE_OPTS)
    if len(pos) < 2: return ["--help"]
    if len(pos) > 2: raise SystemExit(f"전용면적이 두 번 들어갔어요({pos[2]}, --size {size}). 하나만 넣어 주세요")
    return argv + [size]   # 옵션 뒤 맨 끝에 둬도 세 번째 위치 인자가 된다

def main(raw):
    raw = split_lumped(raw, ARG_OPTS)
    pos = positionals(raw, ARG_OPTS)
    if not {"-h", "--help"} & set(raw) and (fixed := regroup_lumped(pos)) != pos:   # 지역·단지·면적을 한 덩어리로 넣음
        print(f"참고: 지역 「{fixed[0]}」, 단지 「{fixed[1]}」" + (f", 전용 {fixed[2]}" if len(fixed) > 2 else "")
              + ro(fixed[2] if len(fixed) > 2 else fixed[1]) + " 나눠 읽었어요. 이름에 띄어쓰기가 있으면 따옴표로 따로 묶어 주세요", file=sys.stderr)
        raw = fixed + [x for i, x in enumerate(raw) if x.startswith("--") or (i and raw[i - 1] in ARG_OPTS)]   # 옵션과 그 값은 그대로 뒤에
    argv = size_to_positional(raw)
    opt = lambda k: argv[argv.index(k) + 1] if k in argv[:-1] else None
    a = positionals(argv, VALUE_OPTS)
    asked_help = bool({"-h", "--help"} & set(raw))   # --size만 있고 단지명이 없을 때 넣는 '--help'는 오류(종료코드 1)로
    want_help = bool({"-h", "--help"} & set(argv))   # 위 경우까지 포함: 사용법을 보여 줄 때
    if len(a) >= 2 and not a[1].strip() and not asked_help:
        raise SystemExit("단지 이름이 비어 있어요. 예: python3 analyze.py 마포구 래미안푸르지오 84")
    if len(positionals(raw, ARG_OPTS)) == 1 and not asked_help:   # 지역만 넣음: 사용법 통째보다 빠진 칸 한 줄
        raise SystemExit(f"단지 이름이 빠졌어요. 지역 뒤에 단지 이름을 넣어 주세요. 예: python3 analyze.py {a[0] if a else '마포구'} 래미안푸르지오 84(면적은 --size 84로 넣어도 돼요)")
    if not want_help:   # --region 마포구 --apt 래미안처럼 옵션을 잘못 쓰면 사용법보다 그 안내가 먼저
        unknown_opts(argv, ARG_OPTS, "python3 analyze.py 마포구 래미안푸르지오 84 --months 24")
    if len(a) < 2 or want_help: usage(USAGE, raw)
    if "--dong" in argv and not opt("--dong"): raise SystemExit("--dong 뒤에 동 이름을 넣어 주세요. 예: --dong 정자동")
    if (mixup := order_mixup(a, "analyze.py")): raise SystemExit(mixup)
    if len(a) == 3 and not re.match(r"^\s*(?:전용\s*)?-?\d", a[2]) and not NATIONAL_SIZE.fullmatch(a[2]):   # 'abc'처럼 숫자가 아닌 세 번째 칸
        raise SystemExit(f"세 번째 칸은 전용면적 자리인데 '{a[2]}'{josa(a[2], '을', '를')} 못 읽었어요. 84 또는 34평처럼 넣어 주세요. "
                         '지역이나 단지 이름에 띄어쓰기가 있었다면 따옴표로 묶어 주세요. 예: python3 analyze.py "창원 의창" 유니시티 84')
    if len(a) > 3:   # '창원 의창 유니시티 84'처럼 따옴표 없이 띄어 쓴 이름
        raise SystemExit(f"지역·단지 이름·전용㎡ 세 가지만 넣어 주세요(지금 {len(a)}개: {' / '.join(a)}). "
                         '이름에 띄어쓰기가 있으면 따옴표로 묶어 주세요. 예: python3 analyze.py "창원 의창" 유니시티 84')
    r = analyze(a[0], a[1], parse_area(a[2]) if len(a) > 2 else None, int_opt(argv, "--months", 36, 1, 120), opt("--dong"),
                int_opt(argv, "--jeonse-months", JEONSE_LINE_MONTHS, JEONSE_LINE_MONTHS, JEONSE_MONTHS_MAX))
    if len(a) > 2 and "평" in a[2] and r.get("area_note"): r["area_note"] += pyeong_mixup_hint(a[2], r.get("areas", []))
    small = pyeong_small_hint(a[2]) if len(a) > 2 else ""
    if small and r.get("area_note"): r["area_note"] += ". " + small   # 34 → 34㎡ 거래 없음: 34평(84㎡)을 말했을 수 있다
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 2 if r.get("error") and "region" not in r else 0   # 못 찾음: rt.exit_candidates와 같은 종료코드(전세만 빈 건 정상)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
