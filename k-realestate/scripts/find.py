"""예산 안에서 살 수 있는 단지 찾기. 시군구 여러 개 가능, 시·도 이름만(부산)이면 그 안 전부(30곳까지).
usage: python3 find.py --max 90000 --areas "마포구,서대문구" [--size 84] [--min-ratio 0.75] [--top 12] [--since 2016]
금액 단위 만원. 최근 6개월 중개거래 중위가가 예산의 min-ratio~100% 사이인 단지만.
지역을 여러 개 넣으면 지역마다 거래 많은 순으로 한 곳씩 번갈아 보여준다."""
import argparse, collections, datetime, itertools, json, math, re, statistics, sys
from common import KoParser, count, eok, man, num, josa
from analyze import parse_area, pyeong_big_hint, pyeong_small_hint, age_stage, med_price, AGE_LABEL
from rt import (resolve_sgg, province_name, province_sgg, province_city_examples, PROVINCE_MAX, collect, to_num, AmbiguousRegion, exit_ambiguous, apt_name, dong_name, sale_rows, broker_rows,
                deal_ym, area_type, SAME_SIZE_M2, is_land_lease, LAND_LEASE_NOTE)

def age_flag(build_year):
    return AGE_LABEL.get(age_stage(build_year), "")

SCAN_MONTHS = 6   # find가 보는 기간(scan·size_counts 공통, 이번 실행 안에서 같은 달은 다시 안 받는다)

def window_text(size):
    """안내 문장 머리 '최근 6개월 전용 84㎡±5'(scan이 보는 기간·평형 폭과 같게)."""
    return f"최근 {SCAN_MONTHS}개월 전용 {size:g}㎡±5"

def recent_broker_deals(code):
    """한 시군구의 최근 6개월 중개거래(해제 뺌)."""
    return broker_rows(sale_rows(collect("trade", code, SCAN_MONTHS)))

def scan(code, name, size):
    """한 시군구의 최근 6개월 중개거래 중 전용 size㎡(±5)를 (단지, 동)별로 묶어 중위가를 낸다. 예산 거르기는 부르는 쪽에서."""
    groups = {}
    for r in recent_broker_deals(code):
        if abs(to_num(r["excluUseAr"]) - size) > SAME_SIZE_M2: continue
        groups.setdefault((apt_name(r), dong_name(r)), []).append(r)   # 같은 이름 다른 동 분리
    out = []
    for (apt, dong), rs in groups.items():
        by = rs[0].get("buildYear")
        out.append({"region": name, "dong": dong, "apt": apt,
                    "area_m2": statistics.mode(area_type(r) for r in rs),
                    "median": med_price(rs), "n6m": len(rs),
                    "build_year": by, "age_flag": age_flag(by), "latest": max(deal_ym(r) for r in rs),
                    **({"land_lease": LAND_LEASE_NOTE} if any(map(is_land_lease, rs)) else {})})
    return out

def size_counts(codes, top=4):
    """이 평형 거래가 0건일 때 안내용: 같은 지역 최근 6개월 중개거래가 있던 평형 [(㎡, 건수)] 많은 순(캐시라 API 추가 호출 없음)."""
    c = collections.Counter(area_type(r) for code in codes for r in recent_broker_deals(code))
    return c.most_common(top)

def size_arg(s):
    """argparse용 전용면적: analyze와 같이 84, 84㎡, 34평 모두 받는다."""
    try: return parse_area(s)
    except SystemExit as e: raise argparse.ArgumentTypeError(str(e))

class MinAmount(float):
    """--min-ratio에 비율 대신 금액(10억, 80000)을 넣은 것. check_args가 --max와 나눠 넣을 비율을 알려 준다."""

def ratio_arg(s):
    """argparse용 --min-ratio: 0.75, 75, 75% 모두 75%. 1.5처럼 1~10 사이 맨숫자는 1.5%인지 150%인지 애매해 거절한다.
    「--min 10억」처럼 최소 금액을 넣었으면(억·천·만 또는 1000 이상 맨숫자) MinAmount로 돌려준다."""
    t = str(s).replace(",", "").strip()
    if "%" not in t and (re.search(r"[억천만원₩]", t) or re.fullmatch(r"\d{4,}(\.\d+)?", t)): return MinAmount(man(s))
    v = num(s)
    if "%" in str(s) or v >= 10: v /= 100
    elif v > 1: raise argparse.ArgumentTypeError(f"비율 '{s}'{josa(s, '은', '는')} {s}%인지 {v * 100:g}%인지 헷갈려요. 0.75 또는 75%처럼 넣어 주세요(예산의 75~100% 단지)")
    return v

def since_arg(s):
    """argparse용 --since: 2016(준공 연도) 또는 10년(올해부터 10년 안 준공)."""
    t = str(s).strip().replace(" ", "")
    try:
        if t.endswith("년") and len(t) <= 4: return datetime.date.today().year - int(t[:-1])
        y = int(t.rstrip("년"))
    except ValueError: raise argparse.ArgumentTypeError(f"'{s}'{josa(s, '은', '는')} 준공 연도(2016) 또는 몇 년 안(10년)으로 넣어 주세요")
    if not 1960 <= y <= datetime.date.today().year: raise argparse.ArgumentTypeError(f"{y}년은 준공 연도로 맞지 않아요(1960~올해). 예: --since 2016 또는 --since 10년")
    return y

def built_since(per_area, since):
    """준공 연도가 since 이상인 단지만(준공 연도 모르면 뺀다)."""
    return [[x for x in rows if to_num(x.get("build_year") or 0) >= since] for rows in per_area]

def interleave(lists):
    """[[a1,a2],[b1]] → [a1,b1,a2]: 지역별로 정렬된 목록을 한 곳씩 번갈아 합친다."""
    return [x for tier in itertools.zip_longest(*lists) for x in tier if x is not None]

FAR_OVER_PCT = 30   # 예산 넘는 가장 가까운 단지가 이보다 더 비싸면 「거리가 멀다」고 한 줄 더
FAR_UNDER = 0.3     # 예산 안 가장 비싼 단지가 예산의 이 비율도 안 되면 금액 오타일 수 있다고 한 줄 더

def pick(per_area, budget, min_ratio, size, top, size_raw=""):
    """지역별 단지 목록 → 예산의 min_ratio~100% 단지를 지역마다 거래 많은 순으로 번갈아 top곳.
    0곳이면 빈 답 대신 {"results": [], "note", "closest_above"(예산 넘는 가장 가까운 5곳), "cheaper_options"(아래 3곳)}."""
    res = interleave(sorted((x for x in rows if budget * min_ratio <= x["median"] <= budget),
                            key=lambda x: (-x["n6m"], -x["median"])) for rows in per_area)
    if res: return res[:top]
    allr = [x for rows in per_area for x in rows]
    above = sorted([x for x in allr if x["median"] > budget], key=lambda x: x["median"])[:5]
    below = sorted([x for x in allr if x["median"] < budget * min_ratio], key=lambda x: -x["median"])[:3]
    for x in above: x["over_budget_pct"] = round((x["median"] / budget - 1) * 100, 1)
    basis = f"{window_text(size)} 중개거래 기준"
    # 예산보다 싼 단지만 있으면 「예산 안 단지가 없다」가 틀린 말: 거르는 범위(75~100%)에 없을 뿐이다(강남 200㎡ 200억 → 100억 단지만)
    note = (f"{basis} 예산의 {min_ratio * 100:g}~100% 가격대 단지가 없어요. 더 싼 단지는 cheaper_options에 있어요"
            + ("(넓은 평형이나 더 좋은 입지도 볼 수 있어요)" if not above else "") if below else
            f"{basis} 예산 안 단지가 없어요" if allr else
            f"최근 {SCAN_MONTHS}개월 이 지역에 전용 {size:g}㎡±5 아파트 중개거래가 한 건도 없어요. --size를 바꾸거나 이웃 지역을 넣어 보세요")
    note += far_note(above, below, budget, size)
    big = pyeong_big_hint(size_raw) or pyeong_small_hint(size_raw)
    if big: note += ". " + big
    if budget < 10000: note += f". 금액은 만원 단위예요({budget:g} = {budget:g}만원). 10억이면 100000 또는 10억으로 넣어 주세요"
    return {"results": [], "note": note, "closest_above": above, "cheaper_options": below}

def far_note(above, below, budget, size):
    """0곳일 때 예산과 시세가 아주 멀면 덧붙이는 한 토막(없으면 ""). above·below는 pick의 closest_above·cheaper_options."""
    if above and not below and above[0]["over_budget_pct"] > FAR_OVER_PCT:   # 강남 84㎡에 3억: 가장 싼 곳도 3배라 「조금 넘는 곳」이 아니다
        x = above[0]["median"] / budget
        gap = f"예산의 {x:.1f}배라" if x >= 2 else f"예산보다 {above[0]['over_budget_pct']:g}% 비싸서"
        return (f". 가장 가까운 단지도 {gap}, 이 지역·평형은 예산과 거리가 멀어요. "
                + ("평형을 줄이거나(--size 59) 이웃 지역을 넣어 보세요" if size > 64 and x < 2 else
                   "평형을 줄여도 메우기 어려운 차이라 이웃 지역을 넣어 보세요" if size > 64 else "이웃 지역을 넣어 보세요"))
    if below and not above and below[0]["median"] < budget * FAR_UNDER:   # 강남 84㎡에 500억(50억 오타): 가장 비싼 곳도 예산의 30%가 안 된다
        return (f". 이 지역·평형에서 가장 비싼 단지도 {eok(below[0]['median'])}원으로 예산({eok(budget)}원)의 {below[0]['median'] / budget * 100:.0f}%예요. "
                "금액을 잘못 넣었다면 만원 단위로 다시 넣어 주세요(10억 = 100000 또는 10억)")
    return ""

def other_sizes_text(counts):
    """[(47, 1), (59, 3)] → '. 같은 기간 다른 평형 거래: 59㎡ 3건, 47㎡ 1건(--size 59)'. 없으면 아파트 거래 자체가 없다고."""
    if not counts: return ". 다른 평형 아파트 중개거래도 없어요"
    return ". 같은 기간 다른 평형 거래: " + ", ".join(f"{m}㎡ {n}건" for m, n in counts) + f"(예: --size {counts[0][0]})"

def split_area_words(areas):
    """쉼표 없이 띄어 쓴 여러 지역('마포구 서대문구')을 낱말로 나눈다. 통째로 한 지역이면('수원 영통') 그대로 둔다."""
    out = []
    for q in areas:
        words = q.split()
        if len(words) > 1:
            try: resolve_sgg(q)
            except AmbiguousRegion as e:
                if not e.cands:   # 통째로는 못 찾음 → 낱말마다 지역이면 나눈다
                    try:
                        for w in words: resolve_sgg(w)
                        out += words; continue
                    except AmbiguousRegion: pass
        out.append(q)
    return out


def province_hits(q):
    """'부산'·'경남'처럼 시·도 이름만 넣었으면 그 안 시군구 전부. 시·도가 아니면 None(원래 「여러 곳」 안내로).
    너무 넓으면(경기) 시 이름으로 좁혀 달라는 한 줄로 멈춘다. 처음엔 호출이 많아 오래 걸린다고 미리 알린다."""
    prov = province_name(q)
    if not prov: return None
    hits = province_sgg(prov)
    if len(hits) > PROVINCE_MAX:
        raise SystemExit(f"{prov}{josa(prov, '은', '는')} 시·군·구가 {len(hits)}곳이라 한 번에 다 훑기엔 너무 넓어요. "
                         f'시 이름 몇 개로 좁혀 주세요. 예: --areas "{",".join(province_city_examples(hits, 3))}"')
    print(f"{prov} {len(hits)}개 시·군·구를 모두 훑어요. 처음 한 번은 실거래 API를 {len(hits) * SCAN_MONTHS}번까지 불러 "
          "1~2분 걸릴 수 있어요(다음부턴 저장해 둔 자료로 빨라요)", file=sys.stderr)
    return hits

def area_hits(areas):
    """--areas 낱말마다 시군구 목록 → [[(코드, 이름)], …]. 앞에서 이미 넣은 구는 다시 넣지 않는다
    ('마포구,마포구'·'수원,수원 영통'이 같은 단지를 두 번 보여 주고 API도 두 번 부르지 않게). 다 겹친 낱말은 뺀다."""
    seen, out = set(), []
    for q in areas:
        try: hits = resolve_sgg(q)
        except AmbiguousRegion as e: hits = province_hits(q) or exit_ambiguous(e)
        hits = [h for h in hits if h[0] not in seen]
        seen.update(c for c, _ in hits)
        if hits: out.append(hits)
    return out

def area_label(hits):
    """[(코드, '경상북도 울릉군')] → '울릉군'. 여러 구로 펼쳐진 시는 시 이름([…, '경기도 수원시 장안구', …] → '수원시')."""
    words = hits[0][1].split()
    if len(hits) == 1: return words[-1]
    return words[1] if all(n.split()[:2] == words[:2] for _, n in hits) else words[0]   # 시·도 통째면 시·도 이름

def empty_area_notice(hit_groups, per_area, size):
    """여러 지역 중 일부만 이 평형 거래 0건이면 그 지역을 알리는 한 줄(결과 JSON엔 안 보이니 stderr로). 없으면 None."""
    empty = [area_label(hits) for hits, rows in zip(hit_groups, per_area) if not rows]
    if not empty or not any(per_area): return None
    names = "·".join(empty)
    return f"{names}{josa(names, '은', '는')} {window_text(size)} 중개거래가 없어서 목록에 없어요. 나머지 지역 단지만 보여 줘요"

def out_of_range_notice(hit_groups, scanned, per_area, budget, min_ratio, since):
    """결과가 있을 때, 거래는 있는데 예산 범위 단지가 한 곳도 없는 지역을 알리는 한 줄(stderr). 없으면 None.
    분당구,수지구 12억 → 수지구 단지만 나와 분당구는 말없이 빠지던 것: 가장 가까운 단지와 얼마 넘는지 알려 준다."""
    parts = []
    for hits, raw, rows in zip(hit_groups, scanned, per_area):
        if not raw or any(budget * min_ratio <= x["median"] <= budget for x in rows): continue
        name = area_label(hits)
        pre = f"{since}년 이후 준공 단지 중 " if since else ""
        above = min((x for x in rows if x["median"] > budget), key=lambda x: x["median"], default=None)
        if not rows: parts.append(f"{name}{josa(name, '은', '는')} {since}년 이후 준공 단지가 없어요")
        elif above:
            parts.append(f"{name}{josa(name, '은', '는')} {pre}예산 안 단지가 없어요(가장 가까운 {above['apt']} {eok(above['median'])}원, "
                         f"예산보다 {(above['median'] / budget - 1) * 100:.0f}% 비싸요)")
        else:
            top = max(rows, key=lambda x: x["median"])
            parts.append(f"{name}{josa(name, '은', '는')} {pre}예산의 {min_ratio * 100:g}~100% 가격대 단지가 없어요"
                         f"(가장 비싼 {top['apt']} {eok(top['median'])}원, 더 싼 단지까지 보려면 --min-ratio를 낮춰 주세요)")
    return ". ".join(parts) + ". 나머지 지역 단지만 보여 줘요" if parts else None

def zero_note(note, scanned, per_area, since, size, hit_groups):
    """0곳일 때 pick의 안내에 --since·평형 사정을 덧붙인다. scanned = --since로 거르기 전, per_area = 거른 뒤."""
    if since and any(scanned) and not any(per_area):   # 거래는 있는데 그 뒤 준공 단지만 없다
        note = (f"{window_text(size)} 중개거래 중 {since}년 이후 준공 단지가 없어요. "
                f"--since를 낮추거나(예: --since {since - 10}) 빼서 구축까지 보세요")
    elif since and any(per_area):
        note += f"({since}년 이후 준공 단지만 봤어요)"
    if not any(scanned):   # 이 평형만 없는지, 아파트 거래 자체가 없는지 알려 준다(울릉군 84㎡ → 47㎡ 1건뿐)
        note += other_sizes_text(size_counts([code for hits in hit_groups for code, _ in hits]))
    return note

def check_args(a):
    """숫자 옵션 범위 확인(API 부르기 전). 단위 실수면 사용자용 한 줄로 멈춘다."""
    if a.max <= 0: raise SystemExit("--max(예산)는 0보다 큰 만원 단위 숫자로 넣어 주세요. 예: --max 90000 (9억)")
    if a.max < 1000:   # 1000만원 아래 아파트는 없다: 단위 실수(원·억 빠짐)로 보고 API를 부르지 않는다
        raise SystemExit(f"--max {a.max:g}(={a.max:g}만원)은 집값으로 너무 작아요. 금액은 만원 단위라 9억이면 --max 90000 또는 --max 9억으로 넣어 주세요")
    if not 10 <= a.size <= 300: raise SystemExit("--size(전용㎡)는 10~300 사이로 넣어 주세요. 예: --size 84")
    if isinstance(a.min_ratio, MinAmount):   # --min 10억: 최소 금액을 비율로 바꿔 알려 준다
        r = a.min_ratio / a.max
        if r >= 1: raise SystemExit(f"--min-ratio에 넣은 {eok(a.min_ratio)}이 예산 --max({eok(a.max)}) 이상이에요. "
                                    "--min-ratio는 금액이 아니라 예산의 몇 %부터 볼지예요. 예: --min-ratio 0.8 = 예산의 80~100% 단지")
        raise SystemExit(f"--min-ratio는 금액이 아니라 예산의 몇 %부터 볼지예요. {eok(a.min_ratio)}부터 {eok(a.max)}까지 보려면 "
                         f"--min-ratio {math.floor(r * 100)}%로 넣어 주세요")
    if not 0 <= a.min_ratio <= 1: raise SystemExit("--min-ratio는 0~1 사이(또는 75%처럼)로 넣어 주세요. 예: 0.75 = 예산의 75%~100% 단지")
    if a.top < 1: raise SystemExit("--top은 1 이상으로 넣어 주세요")

def main():
    ap = KoParser(description="예산 안 단지 찾기(금액 단위 만원, 9억처럼 써도 돼요)",
                  example='python3 find.py --max 90000 --areas "마포구,서대문구" --size 84')
    ap.add_argument("--max", type=man, required=True, metavar="만원", help="예산(살 수 있는 최대 가격). 9억처럼 써도 돼요")
    ap.add_argument("--areas", required=True, metavar="지역들", help='찾을 시군구, 쉼표로 구분. 예: "은평구,서대문구". 시·도 이름만(부산·경남) 넣으면 그 안 전부')
    ap.add_argument("--size", type=size_arg, default=84, metavar="㎡", help="전용면적(기본 84, 34평처럼 써도 돼요. ±5㎡까지 같은 평형)")
    ap.add_argument("--min-ratio", type=ratio_arg, default=0.75, metavar="비율", help="예산의 몇 %% 이상 단지만 볼지(기본 0.75 = 75~100%%, 75%%처럼 써도 돼요)")
    ap.add_argument("--top", type=count, default=12, metavar="개", help="최대 몇 곳 보여줄지(기본 12)")
    ap.add_argument("--since", type=since_arg, metavar="연도", help="이 해 이후 준공 단지만(신축·준신축). 2016 또는 10년처럼")
    a = ap.parse_args()
    size_raw = next((v for k, v in zip(sys.argv, sys.argv[1:]) if k == "--size"), "")   # 84평 실수 안내용 원래 글자
    check_args(a)
    areas = [q.strip() for q in a.areas.split(",") if q.strip()]
    if not areas: raise SystemExit('--areas에 지역 이름을 넣어 주세요. 예: --areas "마포구,서대문구"')
    # 넣은 지역마다 따로: 거래 많은 지역이 top을 다 차지하지 않게 번갈아 보여준다
    hit_groups = area_hits(split_area_words(areas))
    per_area = [[x for code, name in hits for x in scan(code, name, a.size)] for hits in hit_groups]
    scanned = per_area   # --since로 거르기 전(거래 자체가 있었는지 판단용)
    notice = empty_area_notice(hit_groups, scanned, a.size)   # 울릉군,마포구 → 마포구 단지만
    if notice: print(notice, file=sys.stderr)
    if a.since: per_area = built_since(per_area, a.since)
    out = pick(per_area, a.max, a.min_ratio, a.size, a.top, size_raw)
    if isinstance(out, dict): out["note"] = zero_note(out["note"], scanned, per_area, a.since, a.size, hit_groups)
    else:
        if gap := out_of_range_notice(hit_groups, scanned, per_area, a.max, a.min_ratio, a.since): print(gap, file=sys.stderr)
        if small := pyeong_small_hint(size_raw): print("참고: " + small, file=sys.stderr)   # --size 34 → 원룸 평형만 나온다
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
