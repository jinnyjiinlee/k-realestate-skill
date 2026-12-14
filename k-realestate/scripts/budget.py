"""내 예산 진단: 대출 가능액(LTV·가격별 상한·스트레스 DSR 중 최소), 월 상환액, 살 수 있는 최대 가격.
금액 단위는 만원. usage:
  python3 budget.py --cash 30000 --income 9000 [--debt-yearly 0] [--region 41135 또는 "분당구"] [--first] [--price 120000] [--rate 4.2] [--years 30]
  갈아타기(1주택): --sell-price 80000 --sell-loan 30000  (지금 집 매도가·남은 대출+세입자 보증금, --cash는 그 밖의 현금)"""
import copy, datetime, itertools, json, sys
from common import SKILL_DIR, KoParser, count, eok, josa, man, num
from rt import load_sgg, resolve_sgg, AmbiguousRegion, exit_ambiguous, exit_candidates

R = json.loads((SKILL_DIR / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
AGRI_RATE = 0.002   # 전용 85㎡ 초과 농어촌특별세(집값의 0.2%)
RELIEF_AGRI_RATE = 0.2   # 85㎡ 초과 집이 취득세를 감면받으면 감면액의 20%도 농어촌특별세(농어촌특별세법 5조 1항 1호, 85㎡ 이하 서민주택은 4조로 비과세)
RELIEF_PRICE_MAX = R["acq_tax_first_home_relief_price_max"]   # 생애최초 취득세 감면은 이 값(12억) 이하 집만
# 2027년 1분기 은행 위험가중치 상향 대상(금융위 2026-12-10): LTV 60%(15억 초과 집은 40%) 초과, 또는 대출 4억+DSR 35% 초과
RW_PRICE_SPLIT, RW_LTV_LOW, RW_LTV_HIGH, RW_DSR = 150000, 0.6, 0.4, 0.35

def is_regulated(code): return code[:2] in R["regulated_codes_prefix"] or code in R["regulated_codes"]
def is_capital(code): return code[:2] in R["capital_area_prefix"]
def same_rules(hits):
    """지역 후보들이 대출 규칙(규제지역·수도권)이 모두 같은가."""
    return len({(is_regulated(c), is_capital(c)) for c, _ in hits}) <= 1

def resolve_region(q):
    """시군구 코드(5자리) 또는 이름 → (코드, 이름). 비우면 ("", ""): 지방 비규제로 계산.
    이름이 여러 곳이고 규제 여부가 갈리면 SystemExit(후보 목록)."""
    q = (q or "").strip()
    if not q: return "", ""
    sgg = load_sgg()
    if q.isdigit():
        if len(q) == 10 and q[:5] in sgg: q = q[:5]   # 법정동코드(10자리) 앞 5자리 = 시군구 코드
        if q not in sgg:
            how = "" if len(q) == 5 else "시군구 코드는 5자리 숫자예요(예: 마포구 11440). "
            raise SystemExit(f"시군구 코드 '{q}'{josa(q, '을', '를')} 못 찾았어요. {how}지역 이름(예: 마포구)으로 넣어도 돼요")
        return q, sgg[q]
    try: hits = resolve_sgg(q)
    except AmbiguousRegion as e:
        if not e.cands or not same_rules(e.cands): exit_ambiguous(e)
        hits = e.cands   # '서울'·'부산'·'인천 서구'처럼 여러 구여도 대출 규칙이 같으면 그대로 계산
    if not same_rules(hits):
        exit_candidates(f"'{q}' 안에서 구마다 대출 규제가 달라요. 구를 하나 골라 주세요", [n for _, n in hits])
    if len(hits) == 1: return hits[0]
    same = itertools.takewhile(lambda w: len(set(w)) == 1, zip(*(n.split() for _, n in hits)))
    head = " ".join(w[0] for w in same) or q   # 앞에서부터 같은 낱말: '경상남도 창원시'
    tails = [n.split()[-1] for _, n in hits]
    if len(set(tails)) < len(tails):   # '고성' → 경남·강원 고성군: 끝 낱말만 쓰면 「고성 고성군·고성군」이 된다
        return hits[0][0], ("·".join(n for _, n in hits) if len(hits) <= 3 else f"{q} ({len(hits)}곳, 대출 규칙 같음)")
    if len(hits) <= 3: return hits[0][0], head + " " + "·".join(tails)
    return hits[0][0], f"{head} ({len(hits)}곳, 대출 규칙 같음)"

def monthly_payment(principal, rate_pct, years):
    r, n = rate_pct / 100 / 12, years * 12
    return principal * r / (1 - (1 + r) ** -n) if r else principal / n

def max_principal_by_dsr(income, debt_yearly, rate_pct, years):
    room = income * R["dsr_limit_bank"] - debt_yearly
    if room <= 0: return 0
    unit = monthly_payment(1, rate_pct, years) * 12
    return room / unit

def dsr_cap(a):
    """스트레스 금리를 빼고 넣은 금리 그대로 본 DSR 대출 한도(만원). 0이면 새 대출이 안 나온다."""
    return max_principal_by_dsr(a.income, a.debt_yearly, a.rate, a.years)

def acq_tax_rate(price):
    """1주택 취득세율: 6억 이하 1%, 9억 초과 3%, 그 사이는 (억×2/3 - 3)×1/100 직선 구간.
    그 사이 세율은 소수점 다섯째 자리에서 반올림해 넷째 자리까지(지방세법 11조 1항 8호 나목) - 7억이면 0.0167(1.67%)"""
    uk = price / 10000
    return 0.01 if uk <= 6 else 0.03 if uk > 9 else round((uk * 2 / 3 - 3) / 100, 4)

MISC_RATE = 0.007       # 부대비(중개보수+법무사·채권 할인·인지세) 어림: 집값의 0.7%
REGISTRY_RATE = 0.0015  # 그중 등기 몫(법무사 보수·국민주택채권 할인·인지세) 어림. 비싼 집은 중개보수 상한에 이만큼 더한다

def acq_detail(price, area_over_85=False, first=False):
    """취득세·지방교육세(+농특세)·생애최초 감면·중개보수 등(0.7%와 「중개보수 상한+등기 0.15%」 중 큰 값) 항목별(만원).
    누적값을 반올림해 차이로 나누므로 항목을 더하면 합계(=acq_cost)와 정확히 맞는다"""
    base = acq_tax_rate(price)
    acq, edu = price * base, price * base * 0.1
    # 생애최초 감면은 취득세에서 한도까지 빼고, 지방교육세도 같은 감면율만큼 줄어든다(지방세법 151조 1항 1호 다목).
    # 2억 집이면 취득세 200만 원이 전부 면제라 지방교육세도 0(예전엔 지방교육세 20만 원이 남는 것처럼 계산했음)
    cut = min(acq, R["acq_tax_first_home_relief_cap"]) if (first and price <= RELIEF_PRICE_MAX and acq > 0) else 0
    # 85㎡ 초과면 집값의 0.2%에 감면받은 취득세의 20%가 더 붙는다(200만 원 감면이면 40만 원)
    agri = price * AGRI_RATE + cut * RELIEF_AGRI_RATE if area_over_85 else 0
    tax = acq + edu + agri
    relief = cut + (edu * cut / acq if cut else 0)
    # 12억 넘으면 중개보수 상한(0.66%·0.77%)만으로 0.7%가 거의 다 차서 등기 비용이 0으로 빠지던 것: 등기 몫을 따로 더한다
    misc = max(price * MISC_RATE, brokerage_fee(price) + price * REGISTRY_RATE)
    steps = [acq, acq + edu, tax, tax - relief, tax - relief + misc]
    r = [round(x) for x in steps]
    return {"취득세율_pct": round(base * 100, 2), "취득세": r[0], "지방교육세": r[1] - r[0],
            "농어촌특별세": r[2] - r[1], "생애최초_감면": r[3] - r[2], "세금_합계": r[3],
            "중개보수_법무_등": r[4] - r[3], "합계": r[4]}

def acq_cost(price, area_over_85=False, first=False):
    """취득세+지방교육세(+농특세) 근사치 + 중개보수·법무 등(0.7% 또는 중개보수 상한+등기 0.15%) 합계(만원)"""
    return acq_detail(price, area_over_85, first)["합계"]

def brokerage_fee(price):
    """매매 중개보수 상한(만원, 부가세 10% 포함). 실제는 이 안에서 협의"""
    for under, rate, cap in R["brokerage_sale"]:
        if price < under:
            fee = price * rate
            return round(min(fee, cap) * 1.1 if cap else fee * 1.1)
    return round(price * R["brokerage_sale"][-1][1] * 1.1)   # 표 마지막 구간보다 비싸도 최고 요율

SELL_LOAN_ALONE = "--sell-loan은 --sell-price(지금 집 매도가)와 같이 넣어 주세요"   # budget·switch 공통

def sale_plan(sell_price, sell_loan, other_cash):
    """갈아타기: 지금 집을 팔면 손에 남는 돈과 새 집에 쓸 현금(만원)"""
    fee = brokerage_fee(sell_price)
    net = round(sell_price - sell_loan - fee)
    out = {"sell_price": round(sell_price), "sell_loan": round(sell_loan), "sell_brokerage": fee,
           "net_from_sale": net, "other_cash": round(other_cash), "cash_total": max(0, net + round(other_cash)),
           "assumptions": ["양도세는 1세대 1주택 비과세 요건(2년 보유, 살 때 조정대상지역이면 2년 거주)을 채운다고 가정했어요. 새 집을 먼저 사면 기존 집을 3년 안에(둘 다 조정대상지역이면 2년) 팔아야 비과세예요. 취득세도 둘 다 조정대상지역이면 2년 안에 못 팔면 중과세율로 다시 내요",
                           "중개보수는 법정 상한(부가세 포함)으로 잡았어요. 대출 중도상환수수료·이사비는 빠져 있어요",
                           "1주택자 대출은 기존 집을 정해진 기간 안에 파는 조건이 붙을 수 있어요. 은행 사전심사에서 확인하세요"]}
    if sell_price > R["one_home_tax_free_cap"]:
        out["tax_note"] = (f"판 값이 {R['one_home_tax_free_cap'] // 10000}억을 넘어서 넘는 부분에 양도세가 붙을 수 있어요. "
                           "보유·거주 기간에 따라 크게 달라지니 세무사나 국세청 홈택스 모의계산으로 확인하세요")
    if net < 0:
        left = net + round(other_cash)
        out["note"] = (f"남은 대출·보증금과 중개보수가 매도가보다 많아서 집을 팔아도 {eok(-net)}원이 모자라요. "
                       + ("모자란 돈은 다른 현금(--cash)에서 뺐어요. " if left >= 0 else
                          f"다른 현금 {eok(other_cash)}원으로 갚아도 {eok(-left)}원이 더 모자라서, 새 집에 쓸 현금이 0이에요. ")
                       + "매도가나 남은 대출이 맞는지 다시 확인해 주세요")
    return out

def is_tight(code):
    """수도권이거나 규제지역: 가격별 상한·스트레스 금리·30년 만기 상한이 붙는 곳."""
    return is_regulated(code) or is_capital(code)

def loan_limit(price, a):
    code = a.region or "00000"
    reg, tight = is_regulated(code), is_tight(code)
    if a.first: ltv = R["ltv"]["first_home"] if tight else R["ltv"]["first_home_noncapital"]
    else: ltv = R["ltv"]["regulated" if reg else "non_regulated"]
    limits = {"LTV": price * ltv}
    if tight:
        limits["가격별 상한"] = next(c for lim, c in R["cap_by_price_capital_or_regulated"] if price <= lim)
        if a.first: limits["생애최초 상한"] = R["cap_first_home_capital"]
    stress = R["stress_add_pct"]["capital_or_regulated" if tight else "other"]
    limits["DSR(스트레스 +%.2f%%p)" % stress] = max_principal_by_dsr(a.income, a.debt_yearly, a.rate + stress, a.years)
    binding = min(limits, key=limits.get)
    return round(limits[binding]), binding, {k: round(v) for k, v in limits.items()}, reg

def max_price(a):
    lo = 0
    hi = a.cash + dsr_cap(a) + 1   # 대출은 DSR 한도를 넘지 못한다
    for _ in range(60):
        mid = (lo + hi) / 2
        loan = loan_limit(mid, a)[0]
        (lo, hi) = (mid, hi) if a.cash + loan >= mid + acq_cost(mid, first=a.first) else (lo, mid)
    return int(lo // 100) * 100   # 내림: 반올림하면 살 수 없는 가격이 나올 수 있다

# 이보다 작으면 만원 단위를 억·천만 원으로 착각한 입력으로 본다(--cash 3 = 3만 원, --income 6 = 연 6만 원)
TINY = {"--cash": 100, "--income": 500, "--price": 3000}

# 취득세·감면·중개보수 계산 근거(답장 출처 줄에 그대로 쓴다, 지어낸 출처 방지)
ACQ_SOURCE = "지방세법·지방세특례제한법·농어촌특별세법·공인중개사법 시행규칙(법제처 law.go.kr)"

# 인구감소지역(행정안전부, 2026-10-07 재지정 92곳)이 한 곳도 없는 시·도: 서울·광주·울산·세종·제주. 여기선 300만 원 안내가 헛말이라 뺀다
NO_DEPOPULATION_SIDO = ("11", "29", "31", "36", "50")
# 생애최초 감면 추징 조건(지방세특례제한법 36조의3 4항, 2025-12-31 개정·2026-01-01 시행): 산 날부터 3년 안에 팔거나 증여(배우자 지분 제외)·임대하면 다시 낸다.
# 세 낀 집은 남은 임대차가 1년 이내일 때만 그 만료일부터 3년을 센다. 예전 「3개월 안 입주」「3개월 안 추가 취득」은 이 개정으로 빠졌다(법제처 현행 조문 확인)
RELIEF_STAY_NOTE = ("산 날부터 3년 안에 팔거나 증여하거나 세를 주면 감면받은 세금을 다시 내요"
                    "(세 끼고 사면 남은 계약이 1년 이내일 때만 그 계약이 끝난 날부터 3년을 세요).")

def price_check(a, code):
    """--price를 넣었을 때: 그 집값의 대출 한도·취득세·필요 현금·월 상환액·안내(dict, report에 합친다)."""
    loan, binding, limits, reg = loan_limit(a.price, a)
    acq = acq_detail(a.price, first=a.first)
    need = a.price + acq["합계"]
    borrow = min(loan, max(0, need - a.cash))   # 실제로 빌릴 돈: 한도 안에서 모자란 만큼만
    out = {"price": round(a.price), "loan_limit": loan, "binding": binding, "limits": limits, "regulated": reg,
           "acq_cost": acq["합계"], "acq_breakdown": acq, "acq_source": ACQ_SOURCE, "brokerage_cap": brokerage_fee(a.price),
           "acq_over_85_extra": acq_detail(a.price, True, a.first)["합계"] - acq["합계"], "cash_needed": max(0, round(need - loan)),
           "shortfall": max(0, round(need - loan - a.cash)),
           "borrow": round(borrow), "cash_used": round(need - borrow),   # 이 가격에서 내 현금으로 내는 돈(borrow와 더하면 집값+세금·복비)
           "monthly_payment": round(monthly_payment(borrow, a.rate, a.years)),
           "land_permit": R["land_permit_note"] if reg else None}
    if a.first and a.price <= RELIEF_PRICE_MAX:
        out["acq_relief_note"] = (f"생애최초 취득세 감면은 {R['acq_tax_first_home_relief_cap']}만 원 한도로, 지방교육세도 같은 비율만큼 줄여 계산했어요. "
                                  + ("" if code[:2] in NO_DEPOPULATION_SIDO else "인구감소지역 집이면 300만 원까지 깎여요. ")
                                  + "2028년 말까지 사는 집, 한국 국적인 사람만 받아요. "
                                  + RELIEF_STAY_NOTE + " 신고 전에 구청에 확인하세요")
    elif a.first:
        out["acq_relief_note"] = (f"{RELIEF_PRICE_MAX // 10000}억이 넘는 집이라 생애최초 취득세 감면은 계산에 안 넣었어요. "
                                  "대출의 생애최초 조건(LTV·상한)은 그대로 넣었어요")
    if (base := dsr_cap(a)) > 0:
        out["dsr_no_stress"] = round(base)   # 스트레스 가산 없이 본 DSR 한도: limits의 DSR과 견주면 가산으로 줄어든 만큼이 보인다
    if bank_note := risk_weight_note(a.price, borrow, a):
        out["bank_note"] = bank_note
    return out

RULES_STALE_DAYS = 30   # 규칙 기준일에서 이만큼 지나면 바뀐 대책이 있을 수 있다고 알린다(SKILL.md 「30일 넘었으면 검색」과 같은 기준)

def rules_note(today=None):
    """규칙 기준일(as_of)이 30일 넘게 지났거나 적어 둔 기한(review_by, 토허 지정기간 끝 등)이 지났으면 안내 한 줄. 아니면 None."""
    today = today or datetime.date.today()
    as_of = datetime.date.fromisoformat(R["as_of"])
    review_by = datetime.date.fromisoformat(R.get("review_by", "9999-12-31"))
    if (today - as_of).days <= RULES_STALE_DAYS and today <= review_by: return None
    why = (f"이고, {review_by.isoformat()}에 끝나는 규칙(토지거래허가 지정기간 등)은 그 뒤 바뀌었을 수 있어요. " if today > review_by
           else f"이라 {(today - as_of).days}일 지났어요. 그 뒤 바뀐 대책이 있을 수 있어요. ")
    return (f"대출·세금 규칙은 {R['as_of']} 기준{why}"
            "금융위원회·국토교통부 발표를 확인하고, 실제 한도는 은행 사전심사로 확인하세요")

def report(a, region_name=""):
    """예산 진단 결과(dict). a는 바꾸지 않는다(갈아타기면 매도 후 현금으로 계산한 사본을 쓴다)."""
    a = copy.copy(a)
    out = {"as_of_rules": R["as_of"]}
    if stale := rules_note(): out["rules_note"] = stale
    if getattr(a, "sell_price", None) is not None:
        out["sale"] = sale_plan(a.sell_price, a.sell_loan or 0, a.cash)
        a.cash = out["sale"]["cash_total"]
    out["max_price"] = max_price(a)
    out["years"] = a.years   # 계산에 쓴 대출 기간(수도권·규제지역 30년 상한 적용 뒤)
    code = a.region or ""
    out["region"] = {"code": code, "name": region_name, "regulated": bool(code) and is_regulated(code),
                     "capital_area": bool(code) and is_capital(code)}
    if not code: out["region_note"] = "지역을 안 넣어서 지방 비규제 지역 기준으로 계산했어요. 서울·경기·인천이면 한도가 더 낮아요"
    if a.cash > 0 and dsr_cap(a) <= 0:
        out["dsr_note"] = ("소득이 0이라 새 대출이 안 나와서 현금만으로 계산했어요" if a.income <= 0 else
                           f"지금 갚는 대출이 연소득의 {R['dsr_limit_bank'] * 100:g}%를 넘어서(DSR) 새 대출이 안 나와요. 현금만으로 계산했어요")
    if note := max_price_note(out["max_price"], out.get("sale")): out["note"] = note
    if a.price: out.update(price_check(a, code))
    if note := stress_type_note(a, out): out["stress_type_note"] = note
    return out

def max_price_note(mp, sale=None):
    """살 수 있는 최대 가격이 0이거나 너무 작을 때 이유 한 줄(아니면 None). sale = sale_plan 결과(갈아타기일 때)."""
    if mp == 0 and sale and sale["net_from_sale"] + sale["other_cash"] < 0:
        return "집을 팔아도 남은 대출·보증금을 다 못 갚아서 새 집에 쓸 현금이 없어요(sale.note 참고). 그래서 살 수 있는 집이 없어요"
    if mp == 0:
        return "현금이 없거나 너무 적으면 취득세·중개보수(집값의 약 1~2%)와 대출 안 되는 부분을 낼 돈이 없어 살 수 있는 집이 없어요"
    if mp < TINY["--price"]:   # --cash 100이면 「300만원 집」이 답으로 나와 숫자만 보면 말이 안 된다
        return (f"현금이 적어서 살 수 있는 최대 가격이 {mp:,}만원뿐이에요. 대출이 안 되는 부분과 "
                "취득세·중개보수(집값의 약 1~2%)는 현금으로 내야 해서, 집을 사려면 현금을 더 모아야 해요")
    return None

def stress_type_note(a, out):
    """DSR이 한도를 정했으면: 스트레스 가산은 변동금리 기준(가장 보수적)이라는 안내 한 줄. 숫자는 그대로 둔다.
    혼합형·주기형은 가산을 덜 받는다(금융위 스트레스 DSR 3단계, 2025-07-01) - 금리 유형별 비율은 확인 전이라 계산에 안 넣는다"""
    binding = out.get("binding") or (loan_limit(out["max_price"], a)[1] if out.get("max_price") else "")
    if not binding.startswith("DSR") or dsr_cap(a) <= 0: return None   # 대출이 아예 안 나오면 금리 유형 얘기는 소용없다
    return ("DSR 한도는 변동금리 기준으로 가산금리를 더해 가장 보수적으로 계산했어요. "
            "5년 혼합형·주기형 금리는 가산을 덜 받아서 한도가 조금 더 나올 수 있으니 은행 사전심사에서 금리 유형별로 확인하세요")

def unit_note(a):
    """금액이 말이 안 되게 작으면 단위 안내 한 줄. 0은 '없음'으로 본다."""
    vals = {"--cash": a.cash, "--income": a.income, "--price": a.price or 0}
    small = [(k, v) for k, v in vals.items() if 0 < v < TINY[k]]
    if not small: return None
    tiny = [f"{k} {v:g}{josa(f'{v:g}', '은', '는')} {v:g}만 원" for k, v in small]
    exs = [unit_example(k, v) for k, v in small]
    ex = ", ".join(exs) if all(exs) else "3억이면 30000 또는 3억, 연봉 6천만 원이면 6000"
    return f"{', '.join(tiny)}으로 계산했어요. 금액은 만원 단위라 {ex}{josa(ex, '으로', '로')} 넣어 주세요"

def unit_example(k, v):
    """작게 넣은 금액을 억(현금·집값 0.5 → 0.5억)이나 천만(연봉 8 → 8천만)으로 읽은 예시. 10 이상이면 짐작 안 하고 None.
    (--cash 0.5에 「3억이면 30000」만 보여 주면 자기 숫자로 바꿔 생각해야 했다)"""
    if v >= 10 or v < 0.01: return None   # 0.0001처럼 억으로 읽어도 1만 원 안 되는 값은 짐작 안 한다
    if k == "--income":
        return f"연봉 {v:g}천만 원이면 {v * 1000:g}" if v >= 1 else f"연봉 {v:g}억이면 {v * 10000:g}"
    return f"{v:g}억이면 {v * 10000:g} 또는 {v:g}억"

def risk_weight_note(price, borrow, a):
    """2027년 1분기부터 은행 위험가중치가 오르는 주담대(금융위 2026-12-10)면 안내 한 줄. 한도 계산은 그대로"""
    if borrow <= 0: return None
    high_ltv = borrow / price > (RW_LTV_LOW if price <= RW_PRICE_SPLIT else RW_LTV_HIGH)
    dsr = (a.debt_yearly + monthly_payment(borrow, a.rate, a.years) * 12) / a.income if a.income > 0 else 1
    if not high_ltv and not (borrow > R["risk_weight_loan_over"] and dsr > RW_DSR): return None
    why = "집값의 60%를 넘게 빌리는 대출은" if high_ltv and price <= RW_PRICE_SPLIT else "15억 넘는 집에서 집값의 40%를 넘게 빌리면" if high_ltv else "대출이 4억을 넘고 DSR이 35%를 넘으면"
    # 대상: 내부등급법 은행 16곳(5대·지방·국책, 한국경제·세계일보 2026-12-10)
    # 15억 이하 LTV 60% 초과(2배)는 개편 전과 같은 배수라는 보도(파이낸셜뉴스 2026-12-10)가 있어 「2027년부터 커진다」고 단정하지 않는다
    when = ("은행이 위험하게 봐서(2027년 1분기 개편에도 들어가요)" if high_ltv and price <= RW_PRICE_SPLIT
            else "2027년 1분기부터 은행 부담이 커져서")
    return (f"{why} {when} 금리가 더 붙거나 심사가 깐깐해질 수 있어요. "
            "한도 규칙은 그대로예요. 5대 은행·지방은행·국책은행 등 자체 위험 모형을 쓰는 은행 16곳이 대상이고 반영 정도는 은행마다 달라서, 사전심사를 두 곳 이상 받아 금리를 비교하세요")

# 40년 넘는 만기도 DSR은 40년으로 계산(금융위 2023-09-13, korea.kr newsId=148920212). 확인된 게 2023년 발표라 숫자는 바꾸지 않고 안내만
DSR_TERM_MAX = 40

def cap_term(a):
    """수도권·규제지역 주담대 만기는 30년까지(금융위 6·27 대책, 2025-06-28 시행). 넘게 넣으면 30년으로 줄이고 안내 한 줄."""
    cap = R["max_term_years_capital_or_regulated"]
    code = a.region or ""
    if a.years > DSR_TERM_MAX and not (code and is_tight(code)):   # 지방 50년: 계산은 넣은 대로, 은행 DSR은 40년으로 본다고 알린다
        return (f"{a.years}년 만기로 계산했지만, 은행은 {DSR_TERM_MAX}년 넘는 대출도 DSR을 {DSR_TERM_MAX}년 만기로 계산해요"
                "(2023-09 금융위, 상환 능력이 뚜렷하면 예외). 그래서 실제 한도는 이 결과보다 낮을 수 있어요. "
                f"{DSR_TERM_MAX}년 만기로도 계산해 비교하고 은행 사전심사로 확인하세요")
    if not code or a.years <= cap or not is_tight(code): return None
    asked, a.years = a.years, cap
    return (f"수도권·규제지역은 주담대 만기가 최대 {cap}년이라(2025년 6·27 대책) "
            f"넣은 대출 기간 {asked}년 대신 {cap}년으로 계산했어요")

def pick_rate():
    """금리를 안 넣었을 때: 한국은행 최신 주담대 평균(접속 실패면 지난 캐시) → (금리, 출처 한 줄). 다 안 되면 기본값."""
    from rates import get_rates, RatesError
    try:
        g = get_rates(); m = g["mortgage"]
        return m["value"], f"한국은행 주담대 평균금리 {m['month']}" + ("(접속 실패로 지난번 조회값)" if g.get("stale") else "")
    except (RatesError, OSError, KeyError, TypeError) as e:   # 조회 실패·캐시 저장 실패·캐시 모양 이상
        why = "ECOS_KEY가 맞지 않아 한국은행 조회 실패, ECOS_KEY를 빼면 키 없이 받아요" if "ECOS_KEY" in str(e) else "한국은행 조회 실패"
        basis = R.get("default_rate_basis")   # 기본값이 어느 달 공식 평균에서 왔는지(오래된 값인지 알 수 있게)
        return R["default_rate_pct"], (f"기본값 {R['default_rate_pct']:g}%({why}" + (f", {basis} 기준" if basis else "") + "). "
                                       "은행에서 들은 금리가 있으면 --rate로 넣어 다시 계산하세요")

def rate_note(rate, src):
    """직접 넣은 금리가 주담대로 드문 값(1.5% 미만·12% 초과)이면 한 줄: 0.42를 4.2로, 42를 4.2로 넣으려던 실수일 수 있다."""
    if src != "직접 입력" or 1.5 <= rate <= 12: return None
    return (f"연 {rate:g}%는 주택담보대출 금리로 드문 값이에요. 은행에서 들은 연 금리(예: 4.2)가 맞는지 확인하세요. "
            "월 상환액·DSR 한도가 이 금리로 계산됐어요")

def check_args(a):
    """말이 안 되는 입력(음수 금액·0원 집값·매도가 없는 남은 대출·갈아타기+생애최초·기간·금리 범위)은 한 줄로 끝낸다."""
    bad = [n for n, v in (("--cash", a.cash), ("--income", a.income), ("--debt-yearly", a.debt_yearly), ("--price", a.price or 0),
                          ("--sell-price", a.sell_price or 0), ("--sell-loan", a.sell_loan or 0)) if v < 0]
    if bad: raise SystemExit(f"{', '.join(bad)} 값은 0 이상으로 넣어 주세요(금액 단위 만원)")
    if a.price is not None and a.price <= 0: raise SystemExit("--price(집값)는 0보다 큰 만원 단위 숫자로 넣어 주세요. 예: --price 90000 (9억)")
    if a.sell_price is not None and a.sell_price <= 0: raise SystemExit("--sell-price(지금 집 매도가)는 0보다 큰 만원 단위 숫자로 넣어 주세요")
    if a.sell_loan is not None and a.sell_price is None:
        raise SystemExit(SELL_LOAN_ALONE)
    if a.sell_price is not None and a.first:
        raise SystemExit("지금 집을 파는 갈아타기는 생애최초가 아니에요. --first를 빼고 다시 돌려 주세요")
    if not 1 <= a.years <= 50: raise SystemExit("--years(대출 기간)는 1~50년 사이로 넣어 주세요")
    if a.rate is not None and not 0 <= a.rate <= 30: raise SystemExit("--rate(금리)는 0~30 사이 % 숫자로 넣어 주세요. 예: 4.2")

def main():
    ap = KoParser(description="내 예산 진단(금액 단위 만원, 9억·3억5000처럼 써도 돼요)",
                  example="python3 budget.py --cash 30000 --income 9000 --region 마포구")
    M = "만원"
    ap.add_argument("--cash", type=man, required=True, metavar=M, help="쓸 수 있는 현금(예금·주식·돌려받을 전세보증금 포함)")
    ap.add_argument("--income", type=man, required=True, metavar=M, help="부부 합산 세전 연소득")
    ap.add_argument("--debt-yearly", type=man, default=0, metavar=M, help="지금 갚는 대출의 1년 원리금(기본 0)")
    ap.add_argument("--region", default="", metavar="지역", help="시군구 이름이나 코드(마포구, 수원 영통, 11380). 빼면 지방 비규제로 계산")
    ap.add_argument("--first", action="store_true", help="생애최초(대출은 같은 세대 모두, 취득세 감면은 본인·배우자가 집을 가져본 적 없음)")
    ap.add_argument("--price", type=man, metavar=M, help="이 가격 집을 사면? 대출 한도·월 상환액·모자란 돈")
    ap.add_argument("--rate", type=num, default=None, metavar="금리", help="연 금리 %%(기본: 한국은행 최신 주담대 평균)")
    ap.add_argument("--years", type=count, default=R["default_term_years"], metavar="년", help=f"대출 기간(기본 {R['default_term_years']}년)")
    ap.add_argument("--sell-price", type=man, metavar=M, help="갈아타기: 지금 집 매도가")
    ap.add_argument("--sell-loan", type=man, metavar=M, help="갈아타기: 지금 집에 남은 대출(세입자 보증금 포함)")
    a = ap.parse_args()
    check_args(a)
    a.region, region_name = resolve_region(a.region)
    term_note = cap_term(a)
    a.rate, src = pick_rate() if a.rate is None else (a.rate, "직접 입력")
    out = report(a, region_name); out["rate_pct"] = a.rate; out["rate_source"] = src
    if unit := unit_note(a): out["unit_note"] = unit
    if term_note: out["years_note"] = term_note
    if note := rate_note(a.rate, src): out["rate_note"] = note
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
