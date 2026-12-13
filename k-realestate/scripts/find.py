"""예산 안에서 살 수 있는 단지 찾기. 시군구 여러 개 가능.
usage: python3 find.py --max 90000 --areas "마포구,서대문구" [--size 84] [--min-ratio 0.75] [--top 12]
금액 단위 만원. 최근 6개월 중개거래 중위가가 예산의 min-ratio~100% 사이인 단지만."""
import json, statistics
from common import KoParser, man, num
from rt import resolve_sgg, collect, _num, AmbiguousRegion, exit_ambiguous, apt_name, dong_name, is_direct, sale_rows
from analyze import building_age, REBUILD_AGE, NEAR_AGE

def age_flag(build_year):
    age = building_age(build_year)
    if age is None: return ""
    return "재건축 연한 도래" if age >= REBUILD_AGE else "연한 임박" if age >= NEAR_AGE else ""

def scan(code, name, a):
    rows = [r for r in sale_rows(collect("trade", code, 6)) if not is_direct(r)]
    groups = {}
    for r in rows:
        if abs(_num(r["excluUseAr"]) - a.size) > 5: continue
        groups.setdefault((apt_name(r), dong_name(r)), []).append(r)   # 같은 이름 다른 동 분리
    out = []
    for (apt, _dong), rs in groups.items():
        m = statistics.median(_num(r["dealAmount"]) for r in rs)
        if (a.max * a.min_ratio <= m <= a.max) or a.any_price:
            by = rs[0].get("buildYear")
            area = statistics.mode(round(_num(r["excluUseAr"])) for r in rs)
            out.append({"region": name, "dong": rs[0].get("umdNm"), "apt": apt, "area_m2": area, "median": m, "n6m": len(rs),
                        "build_year": by, "age_flag": age_flag(by),
                        "latest": max(f'{r["dealYear"]}.{int(r["dealMonth"]):02d}' for r in rs)})
    return out

if __name__ == "__main__":
    ap = KoParser(description="예산 안 단지 찾기(금액 단위 만원, 9억처럼 써도 돼요)",
                  example='python3 find.py --max 90000 --areas "마포구,서대문구" --size 84')
    ap.add_argument("--max", type=man, required=True); ap.add_argument("--areas", required=True)
    ap.add_argument("--size", type=num, default=84); ap.add_argument("--min-ratio", type=num, default=0.75)
    ap.add_argument("--top", type=int, default=12)
    a = ap.parse_args(); a.any_price = False
    if a.max <= 0: raise SystemExit("--max(예산)는 0보다 큰 만원 단위 숫자로 넣어 주세요. 예: --max 90000 (9억)")
    if not 10 <= a.size <= 300: raise SystemExit("--size(전용㎡)는 10~300 사이로 넣어 주세요. 예: --size 84")
    if not 0 <= a.min_ratio <= 1: raise SystemExit("--min-ratio는 0~1 사이로 넣어 주세요. 예: 0.75 = 예산의 75%~100% 단지")
    if a.top < 1: raise SystemExit("--top은 1 이상으로 넣어 주세요")
    areas = [q.strip() for q in a.areas.split(",") if q.strip()]
    if not areas: raise SystemExit('--areas에 지역 이름을 넣어 주세요. 예: --areas "마포구,서대문구"')
    res, hits_all = [], []
    for q in areas:
        try: hits = resolve_sgg(q)
        except AmbiguousRegion as e: exit_ambiguous(e)
        hits_all += hits
        for code, name in hits: res += scan(code, name, a)
    res.sort(key=lambda x: (-x["n6m"], -x["median"]))
    if not res:   # 예산 안이 0곳이면 빈 답 대신 가장 가까운 단지를 보여준다
        a.any_price = True
        allr = [x for code, name in hits_all for x in scan(code, name, a)]
        above = sorted([x for x in allr if x["median"] > a.max], key=lambda x: x["median"])[:5]
        below = sorted([x for x in allr if x["median"] < a.max * a.min_ratio], key=lambda x: -x["median"])[:3]
        for x in above: x["over_budget_pct"] = round((x["median"] / a.max - 1) * 100, 1)
        note = (f"최근 6개월 전용 {a.size:g}㎡±5 중개거래 기준 예산 안 단지가 없어요" if allr else
                f"최근 6개월 이 지역에 전용 {a.size:g}㎡±5 아파트 중개거래가 한 건도 없어요. --size를 바꾸거나 이웃 지역을 넣어 보세요")
        print(json.dumps({"results": [], "note": note,
                          "closest_above": above, "cheaper_options": below}, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(res[:a.top], ensure_ascii=False, indent=1))
