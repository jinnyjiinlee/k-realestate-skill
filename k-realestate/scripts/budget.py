"""내 예산 진단: 대출 가능액(LTV·가격별 상한·스트레스 DSR 중 최소), 월 상환액, 살 수 있는 최대 가격.
금액 단위는 만원. usage:
  python3 budget.py --cash 30000 --income 9000 [--debt-yearly 0] [--region 41135] [--first] [--price 120000] [--rate 4.2] [--years 30]"""
import json, argparse
from common import SKILL_DIR

R = json.loads((SKILL_DIR / "rules" / "loan_rules.json").read_text())

def is_regulated(code): return code[:2] in R["regulated_codes_prefix"] or code in R["regulated_codes"]
def is_capital(code): return code[:2] in R["capital_area_prefix"]

def monthly_payment(principal, rate_pct, years):
    r, n = rate_pct / 100 / 12, years * 12
    return principal * r / (1 - (1 + r) ** -n) if r else principal / n

def max_principal_by_dsr(income, debt_yearly, rate_pct, years):
    room = income * R["dsr_limit_bank"] - debt_yearly
    if room <= 0: return 0
    unit = monthly_payment(1, rate_pct, years) * 12
    return room / unit

def acq_cost(price, area_over_85=False, first=False):
    """취득세+지방교육세(+농특세) 근사치 + 중개보수·법무 등 0.7%"""
    eok = price / 10000
    base = 0.01 if eok <= 6 else 0.03 if eok > 9 else (eok * 2 / 3 - 3) / 100
    tax = price * base * 1.1 + (price * 0.002 if area_over_85 else 0)
    if first and eok <= 12: tax = max(0, tax - R["acq_tax_first_home_relief_cap"])
    return round(tax + price * 0.007)

def loan_limit(price, a):
    code = a.region or "00000"
    reg, cap = is_regulated(code), is_capital(code)
    if a.first: ltv = R["ltv"]["first_home"] if (reg or cap) else R["ltv"]["first_home_noncapital"]
    else: ltv = R["ltv"]["regulated" if reg else "non_regulated"]
    limits = {"LTV": price * ltv}
    if reg or cap:
        limits["가격별 상한"] = next(c for lim, c in R["cap_by_price_capital_or_regulated"] if price <= lim)
        if a.first: limits["생애최초 상한"] = R["cap_first_home_capital"]
    stress = R["stress_add_pct"]["capital_or_regulated" if (reg or cap) else "other"]
    limits["DSR(스트레스 +%.2f%%p)" % stress] = max_principal_by_dsr(a.income, a.debt_yearly, a.rate + stress, a.years)
    binding = min(limits, key=limits.get)
    return round(limits[binding]), binding, {k: round(v) for k, v in limits.items()}, reg

def max_price(a):
    lo, hi = 0, 500000
    for _ in range(40):
        mid = (lo + hi) / 2
        loan = loan_limit(mid, a)[0]
        (lo, hi) = (mid, hi) if a.cash + loan >= mid + acq_cost(mid, first=a.first) else (lo, mid)
    return round(lo / 100) * 100

def report(a):
    out = {"as_of_rules": R["as_of"], "max_price": max_price(a)}
    if out["max_price"] == 0:
        out["note"] = "현금이 없으면 취득세·중개보수(집값의 약 1.7% 이상)와 대출 안 되는 부분을 낼 돈이 없어 살 수 있는 집이 없어요"
    if a.price:
        loan, binding, limits, reg = loan_limit(a.price, a)
        need = a.price + acq_cost(a.price, first=a.first)
        out.update({"price": a.price, "loan_limit": loan, "binding": binding, "limits": limits, "regulated": reg,
                    "acq_cost": acq_cost(a.price, first=a.first), "cash_needed": max(0, round(need - loan)),
                    "shortfall": max(0, round(need - loan - a.cash)),
                    "monthly_payment": round(monthly_payment(min(loan, max(0, need - a.cash)), a.rate, a.years)),
                    "land_permit": R["land_permit_note"] if reg else None})
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cash", type=float, required=True); ap.add_argument("--income", type=float, required=True)
    ap.add_argument("--debt-yearly", type=float, default=0); ap.add_argument("--region", default="")
    ap.add_argument("--first", action="store_true"); ap.add_argument("--price", type=float)
    ap.add_argument("--rate", type=float, default=None); ap.add_argument("--years", type=int, default=R["default_term_years"])
    a = ap.parse_args()
    if a.rate is None:
        try:
            from rates import get_rates
            m = get_rates()["mortgage"]; a.rate = m["value"]; src = f"한국은행 주담대 평균금리 {m['month']}"
        except Exception:
            a.rate, src = R["default_rate_pct"], "기본값(한국은행 조회 실패)"
    else:
        src = "직접 입력"
    out = report(a); out["rate_pct"] = a.rate; out["rate_source"] = src
    print(json.dumps(out, ensure_ascii=False, indent=1))
