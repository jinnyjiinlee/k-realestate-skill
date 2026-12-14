"""청약 가점 계산(민영주택 일반공급 1순위 가점제, 84점 만점).
기준: 주택공급에 관한 규칙 [별표 1] 가점제 적용기준(2024.12.18 개정) - 무주택기간 32 · 부양가족 35 · 청약통장 가입기간 17.
usage: python3 score.py --birth 1990-05 --dependents 2 --account-since 2016-03 [--married 2019-10] [--homeless-since 2021-03]
                        [--spouse-account-since 2018-06] [--own-home] [--date 2026-12-13]
날짜는 2016-03, 2016-03-15, 2016.03, 201603 모두 돼요(일을 빼면 그 달 1일로 셉니다)."""
import argparse, datetime, json, re
from common import KoParser, count

SOURCE = "https://www.law.go.kr/법령/주택공급에관한규칙"
MINOR_SOURCE = "https://m.korea.kr/news/policyNewsView.do?newsId=148923945"   # 미성년 가입기간 2년→5년(2024-07-01 청약부터)
MINOR_5Y_FROM = datetime.date(2024, 7, 1)
EXAMPLE = "python3 score.py --birth 1990-05 --married 2019-10 --dependents 2 --account-since 2016-03"

def day(s):
    """'2016-03' · '2016-03-15' · '2016.03' · '201603' → date. 일이 없으면 1일."""
    t = re.sub(r"\s+", "", str(s))
    yy = datetime.date.today().year % 100   # 「90년5월」「16년 3월」: 두 자리 연도는 올해 끝자리보다 크면 1900년대
    t = re.sub(r"^(\d{2})년", lambda g: f"{19 if int(g[1]) > yy else 20}{g[1]}년", t)
    t = re.sub(r"(\d{4})년(\d{1,2})월(?:(\d{1,2})일)?", lambda g: f"{g[1]}-{g[2]}" + (f"-{g[3]}" if g[3] else ""), t)   # 1990년 5월 (3일)
    if re.fullmatch(r"\d{4}년?", t):
        raise argparse.ArgumentTypeError(f"월까지 넣어 주세요('{s}'). 예: {t[:4]}-05")
    m = re.fullmatch(r"(\d{4})[-./]?(\d{1,2})(?:[-./]?(\d{1,2}))?\.?", t)
    try:
        if not m: raise ValueError
        return datetime.date(int(m[1]), int(m[2]), int(m[3] or 1))
    except ValueError:
        raise argparse.ArgumentTypeError(f"날짜를 못 읽었어요('{s}'). 2016-03 또는 2016-03-15처럼 넣어 주세요")

def add_years(d, n):
    """d에서 n년 뒤(2월 29일은 2월 28일로)."""
    try: return d.replace(year=d.year + n)
    except ValueError: return d.replace(year=d.year + n, day=28)

def months_between(a, b):
    """a부터 b까지 다 채운 개월 수(b가 앞이면 음수가 아니라 0)."""
    if b < a: return 0
    m = (b.year - a.year) * 12 + b.month - a.month
    return m - (b.day < a.day)

def homeless_score(years):
    """무주택기간: 1년 미만 2점, 1년마다 2점씩, 15년 이상 32점. 기산일 전이면 None(0점)."""
    return 0 if years is None else min(32, 2 + 2 * years)

def dependents_score(n):
    """부양가족: 0명 5점, 1명마다 5점, 6명 이상 35점."""
    return min(35, 5 + 5 * n)

def account_score(months):
    """청약통장 가입기간: 6개월 미만 1점, 1년 미만 2점, 1년 이상은 2+햇수, 15년 이상 17점."""
    if months < 6: return 1
    if months < 12: return 2
    return min(17, 2 + months // 12)

def account_months(account_since, birth, on):
    """가점에 쓰는 통장 가입기간(개월). 만 19세 전(미성년) 기간은 5년까지만 센다(2024-07-01 전 공고는 2년). → (개월, 미성년 기간을 잘랐으면 그 한도 년수)"""
    adult = add_years(birth, 19)
    total = months_between(account_since, on)
    if account_since >= adult: return total, None
    cap = 60 if on >= MINOR_5Y_FROM else 24
    minor = months_between(account_since, min(adult, on))
    if minor <= cap: return total, None
    return total - (minor - cap), cap // 12

def homeless_start(birth, married=None, since=None):
    """무주택기간 기산일: 30세가 되는 날, 30세 전에 혼인했으면 혼인신고일. 집을 가졌다 판 적이 있으면 그 뒤 무주택이 된 날 중 늦은 날."""
    start = add_years(birth, 30)
    if married and married < start: start = married
    if since and since > start: start = since
    return start

def calc(birth, dependents, account_since, married=None, homeless_since=None, spouse_since=None, own_home=False, on=None):
    on = on or datetime.date.today()
    notes = []
    if own_home:
        return {"as_of": on.isoformat(), "total": None, "max": 84,
                "note": "세대에 집이 한 채라도 있으면 민영주택 1순위 가점제 대상이 아니에요. 추첨제로만 넣을 수 있어요",
                "source": SOURCE}
    start = homeless_start(birth, married, homeless_since)
    if start > on:
        h_years, h_score = None, 0
        notes.append(f"무주택기간은 30세가 되는 날({add_years(birth, 30).isoformat()}) 또는 혼인신고일부터 세요. 아직 시작 전이라 0점이에요")
    else:
        h_years = months_between(start, on) // 12
        h_score = homeless_score(h_years)
    acc_m, minor_cap = account_months(account_since, birth, on)
    acc = account_score(acc_m)
    dep = dependents_score(dependents)
    acc_total, sp, sp_cut = with_spouse(acc, spouse_since, on)
    total = h_score + dep + acc_total
    notes += score_notes(birth, account_since, acc_m, minor_cap, spouse_since, sp_cut, on)
    summary = f"총 {total}점 / 84점(무주택기간 {h_score} + 부양가족 {dep} + 청약통장 {acc_total})"
    return {"as_of": on.isoformat(), "total": total, "max": 84, "summary": summary,
            "items": {"무주택기간": {"score": h_score, "max": 32, "start": start.isoformat() if h_years is not None else None, "years": h_years},
                      "부양가족": {"score": dep, "max": 35, "count": dependents},
                      "청약통장": {"score": acc_total, "max": 17, "months": acc_m, "own": acc, "spouse_bonus": sp}},
            "notes": notes, "source": SOURCE + (", " + MINOR_SOURCE if minor_cap else "")}

def with_spouse(acc, spouse_since, on):
    """본인 통장 점수에 배우자 점수(가입기간의 50%로 센 점수, 3점까지)를 더함 → (합계 17점까지, 실제로 더한 배우자 점수,
    17점에 막혀 못 더한 배우자 점수). 본인 통장이 이미 17점 가까우면 배우자 점수가 다 못 들어간다."""
    sp_raw = min(3, account_score(months_between(spouse_since, on) // 2)) if spouse_since else 0
    acc_total = min(17, acc + sp_raw)
    sp = acc_total - acc
    return acc_total, sp, sp_raw - sp

def score_notes(birth, account_since, acc_m, minor_cap, spouse_since, sp_cut, on):
    """가점 아래 붙는 안내: 미성년·부양가족 범위·미성년 가입기간·배우자 점수·년-월 입력·공고일 기준."""
    notes = []
    if add_years(birth, 19) > on:   # 주택공급에 관한 규칙 제4조: 미성년자는 자녀를 키우거나 형제자매를 부양하는 세대주만 신청
        notes.append("모집공고일에 만 19세가 안 돼요. 미성년자는 자녀를 키우거나 부모가 안 계셔서 형제자매를 부양하는 세대주일 때만 청약할 수 있어요")
    notes.append("부양가족은 같은 주민등록표의 배우자·미혼 자녀, 3년 넘게 같이 올라 있는 부모(부모 중 한 분이라도 집이 있으면 제외)예요. 본인은 세지 않아요")
    if minor_cap: notes.append(f"만 19세 전에 가입한 기간은 {minor_cap}년까지만 쳐 줘서 통장 가입기간을 {acc_m // 12}년 {acc_m % 12}개월로 셌어요"
                               + ("(2024년 7월 1일 청약부터 5년). 2023년 이전 미성년 기간을 어떻게 세는지는 청약홈 계산기로 확인하세요" if minor_cap == 5 else ""))
    if spouse_since: notes.append("배우자 통장 점수는 배우자 가입기간의 절반으로 센 점수를 3점까지 더해요(특별공급에는 안 써요)"
                                  + (f". 다만 본인과 합쳐 17점까지라 배우자 점수 중 {sp_cut}점은 더해지지 않았어요" if sp_cut else ""))
    if any(x.day == 1 for x in (birth, account_since)): notes.append("날짜를 1990-03처럼 년-월까지만 넣었다면 그 달 1일로 셌어요. 기간 경계에 걸리면 정확한 날짜로 다시 계산하세요")
    notes.append("모집공고일 기준이라 공고일을 --date로 넣으면 그날 점수가 나와요. 최종 확인은 청약홈 가점 계산기로 하세요")
    return notes

def check_dates(p, a, on):
    """입력 날짜가 기준일보다 뒤거나 생년월보다 앞이면 그 옵션 이름과 함께 멈춘다."""
    for name, d in (("--birth", a.birth), ("--account-since", a.account_since), ("--married", a.married),
                    ("--homeless-since", a.homeless_since), ("--spouse-account-since", a.spouse_account_since)):
        if d and d > on: p.error(f"argument {name}: 기준일({on.isoformat()})보다 뒤 날짜예요({d.isoformat()}). 날짜를 확인해 주세요")
    for name, d in (("--married", a.married), ("--account-since", a.account_since), ("--homeless-since", a.homeless_since)):
        if d and d < a.birth.replace(day=1): p.error(f"argument {name}: 생년월({a.birth.isoformat()[:7]})보다 앞 날짜예요({d.isoformat()}). 날짜를 확인해 주세요")

def main():
    p = KoParser(description="청약 가점 계산(민영주택 일반공급 가점제, 84점 만점)", example=EXAMPLE)
    p.add_argument("--birth", type=day, required=True, metavar="년-월", help="본인 생년월(예: 1990-05)")
    p.add_argument("--dependents", type=count, required=True, metavar="명", help="부양가족 수(본인 제외: 배우자·미혼 자녀·3년 이상 같은 세대 부모)")
    p.add_argument("--account-since", type=day, required=True, metavar="년-월", help="청약통장 처음 가입한 날(예: 2016-03)")
    p.add_argument("--married", type=day, metavar="년-월", help="혼인신고일(30세 전에 했으면 그날부터 무주택기간을 세요)")
    p.add_argument("--homeless-since", type=day, metavar="년-월", help="집을 가졌다 판 적이 있으면 마지막으로 무주택이 된 날")
    p.add_argument("--spouse-account-since", type=day, metavar="년-월", help="배우자 청약통장 가입일(있으면 최대 3점 더해요)")
    p.add_argument("--own-home", action="store_true", help="지금 세대에 집이 있으면(가점제 대상 아님)")
    p.add_argument("--date", type=day, metavar="년-월-일", help="모집공고일(기본: 오늘)")
    a = p.parse_args()
    on = a.date or datetime.date.today()
    if a.dependents < 0: p.error("argument --dependents: 0명 이상으로 넣어 주세요")
    if a.dependents > 20: p.error(f"argument --dependents: {a.dependents}명이 맞나요? 부양가족은 본인을 뺀 사람 수로 0~20명 사이로 넣어 주세요")
    check_dates(p, a, on)
    print(json.dumps(calc(a.birth, a.dependents, a.account_since, a.married, a.homeless_since,
                          a.spouse_account_since, a.own_home, on), ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
