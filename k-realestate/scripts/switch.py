"""갈아타기 기한 달력: 새 집 잔금일을 넣으면 지금 집을 언제까지 팔아야 하는지(대출 처분 조건·양도세·취득세 일시적 2주택)와
지금 집 매도 잔금일과의 차이(두 채를 같이 갖는 기간·브릿지 자금)를 날짜로 보여줘요. 금액 단위 만원.
usage: python3 switch.py --new-date 2027-03-31 --new-region 성동구 --old-region 노원구
                         [--sell-date 2027-06-30] [--old-date 2019-05-20] [--new-contract 2026-12-20]
                         [--sell-price 90000 --sell-loan 30000] [--no-loan] [--today 2026-12-14]
날짜는 2027-03-31, 2027.03.31, 20270331, 2027년 3월 31일 모두 돼요(일까지 넣어 주세요)."""
import argparse, datetime, json, re, sys
from common import KoParser, eok, man, month_end
from score import day, add_years
from budget import R, resolve_region, is_regulated, is_capital, sale_plan

EXAMPLE = "python3 switch.py --new-date 2027-03-31 --new-region 성동구 --old-region 노원구 --sell-date 2027-06-30"
CGT_2Y_FROM = datetime.date(2026, 8, 4)    # 양도세: 조정→조정 새 집을 이날 이후 사면 2년(2026-10-01 시행)
CGT_OLD_CONTRACT = datetime.date(2026, 8, 3)   # 이날까지 계약하고 계약금을 냈으면 3년 그대로
ACQ_2Y_FROM = datetime.date(2026, 10, 1)   # 취득세: 기존·새 집 모두 조정대상지역이면 이날 이후 취득분부터 2년(지방세법 시행령 28조의5)
ACQ_OLD_CONTRACT = datetime.date(2026, 8, 26)  # 취득세: 이날까지 계약하고 계약금을 냈으면 3년 그대로(양도세 8-03과 다름)

def full_day(s):
    """일까지 있는 날짜만 받는다(기한 계산이라 1일로 짐작하지 않는다)."""
    t = re.sub(r"\s+", "", str(s))
    if not (re.search(r"일$", t) or len(re.findall(r"\d+", t)) >= 3 or re.fullmatch(r"\d{8}", t)):
        raise argparse.ArgumentTypeError(f"일까지 넣어 주세요('{s}'). 예: 2027-03-31")
    try: return day(s)
    except argparse.ArgumentTypeError:   # score.day 안내는 월까지(2016-03) 예시라 여기선 일까지 예시로
        raise argparse.ArgumentTypeError(f"없는 날짜예요('{s}'). 2027-03-31처럼 년-월-일로 넣어 주세요")

def add_months(d, n):
    """d에서 n개월 뒤(그달에 같은 날이 없으면 말일)."""
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return datetime.date(y, m, min(d.day, month_end(y, m).day))

def ds(d): return d.isoformat()

def two_home_rule(name, new_date, both, short_from, old_contract, contract, short_why, tail):
    """일시적 2주택 기한 한 줄(양도세·취득세 공통). 지금 집·새 집 모두 조정대상지역이고 새 집을 short_from 이후 사면 2년,
    다만 old_contract까지 계약하고 계약금을 냈으면 3년 그대로(경과조치). 그 밖엔 3년."""
    short = both and new_date >= short_from and not (contract and contract <= old_contract)
    kept = both and new_date >= short_from and not short   # 경과조치로 3년이 남은 경우
    why = short_why if short else "새 집을 산 날부터 3년" + (f"({ds(old_contract)}까지 계약하고 계약금을 내서 3년 그대로)" if kept else "")
    return {"name": name, "date": ds(add_years(new_date, 2 if short else 3)), "rule": "2년" if short else "3년", "why": why + tail}

def deadlines(new_date, new_code, old_code, loan=True, contract=None, cgt=True):
    """지금 집을 팔아야 하는 기한 목록. 각 항목 {name, date, rule, why}. 날짜가 빠른 순.
    cgt=False면(지금 집을 산 지 1년 안에 새 집을 사서 양도세 일시적 2주택이 안 되면) 양도세 기한은 뺀다."""
    new_reg, old_reg = is_regulated(new_code), is_regulated(old_code)
    out = []
    if loan and (new_reg or is_capital(new_code)):
        out.append({"name": "주담대 처분 조건", "date": ds(add_months(new_date, 6)), "rule": "6개월",
                    "why": "수도권·규제지역 집을 1주택자가 주담대로 사면 대출 받은 날부터 6개월 안에 지금 집을 팔고(처분) 새 집에 들어가 살아야(전입) 해요. 못 지키면 대출을 회수당할 수 있어요. 정확한 날짜는 대출 약정서 기준이에요"})
    both = new_reg and old_reg
    if cgt: out.append(two_home_rule("양도세 일시적 2주택", new_date, both, CGT_2Y_FROM, CGT_OLD_CONTRACT, contract,
                                     f"지금 집·새 집 모두 조정대상지역이고 새 집을 {ds(CGT_2Y_FROM)} 이후 사서 2년이에요",
                                     ". 이 안에 지금 집 잔금까지 끝내야 지금 집을 1주택처럼 비과세로 팔 수 있어요(지금 집을 1년 넘게 가진 뒤 새 집을 샀을 때)"))
    if new_reg: out.append(two_home_rule("취득세 일시적 2주택", new_date, both, ACQ_2Y_FROM, ACQ_OLD_CONTRACT, contract,
                                         f"지금 집·새 집 모두 조정대상지역이고 새 집을 {ds(ACQ_2Y_FROM)} 이후 사서 2년",
                                         ". 이 안에 지금 집을 못 팔면 새 집 취득세를 중과세율(조정대상지역 2주택 8%)로 다시 내요"))
    return sorted(out, key=lambda x: x["date"])

def bridge(new_date, sell_date, dl, sell_price=None, sell_loan=0):
    """지금 집 매도 잔금일과 새 집 잔금일 차이. 늦게 팔면 기한마다 지키는지와 메울 돈."""
    gap = (sell_date - new_date).days
    if gap < 0:
        return {"order": "먼저 팔기", "days": -gap,
                "note": f"지금 집을 새 집 잔금보다 {-gap}일 먼저 팔아요. 그 사이 지낼 곳과 짐 보관을 미리 잡아 두세요. 판 돈은 새 집 잔금에 그대로 쓸 수 있어요"}
    if gap == 0:
        return {"order": "같은 날", "days": 0,
                "note": "같은 날 팔고 사요. 지금 집 잔금을 오전에 받아 그 돈으로 새 집 잔금을 오후에 치르는 순서로, 두 중개사무소·은행과 시간을 맞춰 두세요"}
    out = {"order": "나중에 팔기", "days": gap,
           "note": f"새 집 잔금 뒤 {gap}일 동안 집이 두 채예요. 지금 집 판 돈을 새 집 잔금에 쓰려면 그 사이 메울 돈(브릿지 대출·신용대출·가족 돈)이 있어야 해요",
           "checks": [{"name": d["name"], "date": d["date"], "ok": ds(sell_date) <= d["date"],
                       "over_days": max(0, (sell_date - datetime.date.fromisoformat(d["date"])).days)} for d in dl]}
    if sell_price:
        need = sale_plan(sell_price, sell_loan, 0)["net_from_sale"]
        out["bridge_amount"] = max(0, need)
        out["bridge_note"] = (f"지금 집을 팔면 남는 돈 약 {eok(need)}원(매도가 - 남은 대출·보증금 - 중개보수)을 새 집 잔금 때는 아직 못 받아요. "
                              f"이 돈을 {gap}일 동안 메워야 해요" if need > 0 else
                              "지금 집을 팔아도 남는 돈이 없어서 새 집 잔금 때 메울 돈은 따로 없어요" if need == 0 else
                              f"남은 대출·보증금과 중개보수가 매도가보다 {eok(-need)}원 많아서, 지금 집을 팔 때 그만큼 내 돈을 더 넣어야 갚을 수 있어요. "
                              "매도가나 남은 대출이 맞는지 다시 확인해 주세요")
    return out

def summary_text(dl, new_date, sell_date, sell_first):
    """맨 위 한 줄: 가장 빠른 기한(먼저 팔면 걸리지 않는다는 말)."""
    if dl:
        first = dl[0]
        text = f"지금 집은 {first['date']}까지 팔아야 해요({first['name']}, 새 집 잔금 {ds(new_date)}부터 {first['rule']})."
        if first["days_left"] < 0: text += f" 이 날짜는 이미 {-first['days_left']}일 지났어요"
    else:
        text = "날짜로 정해진 처분 기한은 없어요. 다만 두 채인 채로 지금 집을 팔면 1주택 비과세를 못 받아 양도세가 붙어요."
    if not sell_first: return text
    return (f"지금 집을 {ds(sell_date)}에 " + ("새 집 잔금과 같은 날" if sell_date == new_date else "먼저") +
            (" 팔면 두 채가 되는 기간이 없어서 아래 기한은 걸리지 않아요. 매도 잔금이 밀리면 " + text if dl else
             " 팔면 두 채가 되는 기간이 없어요."))

def plan_notes(new_date, new_code, today, dl, b, contract, old_date, cgt_ok, sell_first, sell_date, sell_price, over_cap):
    """기한 아래 덧붙일 안내(경과조치·보유 기간·기한 넘김·고가주택·비조정지역·지난 날짜)."""
    notes = []
    # 계약일 모를 때: 2026-08 전후 계약이 잔금까지 이어질 만한 기간(2027년 잔금)만 경과조치 안내
    if contract is None and new_date.year <= 2027 and any(d["rule"] == "2년" and "일시적 2주택" in d["name"] for d in dl):
        notes.append("새 집 계약금을 2026-08-03까지 냈으면 양도세, 2026-08-26까지 냈으면 취득세 기한이 2년이 아니라 3년이에요. 계약금 낸 날을 알려 주시면 다시 맞춰 볼게요")
    if old_date and not cgt_ok and not sell_first:
        held = add_years(old_date, 1)
        notes.append(f"지금 집을 산 지 1년이 안 돼서({ds(old_date)} 취득) 새 집을 사면 양도세 일시적 2주택 비과세가 안 돼요. 그래서 양도세 기한은 뺐어요"
                     + (f". 새 집 잔금을 {ds(held)} 이후로 잡으면 돼요" if new_date > today else ""))
    if old_date and sell_date and sell_date < (own2 := add_years(old_date, 2)):
        notes.append(f"{ds(sell_date)}에 팔면 지금 집 보유가 2년이 안 돼서 1주택 비과세를 못 받아요(2년 보유는 {ds(own2)}에 채워져요)")
    if late := [c for c in (b or {}).get("checks", []) if not c["ok"]]:
        notes.append("매도 잔금일이 " + ", ".join(f"{c['name']} 기한({c['date']})보다 {c['over_days']}일 늦어요" for c in late)
                     + ". 매도 잔금일을 당기거나 새 집 잔금일을 늦출 수 있는지 먼저 맞춰 보세요")
    if over_cap:   # 고가주택: 비과세여도 12억 넘는 몫은 과세
        cap = R["one_home_tax_free_cap"] // 10000
        notes.append(f"매도가 {eok(sell_price)}원이 {cap}억을 넘어서 1주택 비과세를 받아도 양도차익 중 {cap}억 넘는 몫(매도가에서 {cap}억 넘는 비율)에는 양도세가 붙어요"
                     + (". 메울 돈 계산엔 이 양도세를 안 뺐어요" if not sell_first and sell_date and sell_date > new_date else "")
                     + ". 보유·거주 기간에 따라 크게 달라지니 세무사나 국세청 홈택스 모의계산으로 확인하세요")
    if not is_regulated(new_code) and not sell_first:
        notes.append("새 집이 조정대상지역이 아니라서 잠깐 두 채가 돼도 새 집 취득세는 1~3% 그대로예요(비조정지역은 3주택부터 중과)")
    if new_date < today:   # 이미 산 집: 기한은 맞지만 규제지역은 지금 기준이라 그때와 다를 수 있다
        notes.append(f"새 집 잔금일({ds(new_date)})이 이미 지났어요. 기한은 그날부터 셌지만 조정대상지역 여부는 지금 기준이라, 산 날 지정과 다르면 기한도 달라져요")
    if sell_date and sell_date < today:
        notes.append(f"매도 잔금일({ds(sell_date)})이 오늘보다 앞이에요. 이미 팔았으면 그날 기준으로 위 기한을 지켰는지만 보면 돼요. 앞으로 팔 날이면 연도를 확인해 주세요")
    return notes

def assumptions(loan, over_cap):
    out = [
        "새 집을 산 날은 잔금일로 봤어요(양도세는 잔금일과 등기 접수일 중 빠른 날, 주담대는 대출 받은 날이 기준이에요)",
        "기한 안에 지금 집은 계약만이 아니라 잔금까지 끝내야 해요",
        "조정대상지역 여부는 지금 지정 기준이에요. " + R["regulated_note"],
        "양도세 비과세는 지금 집을 2년 보유(살 때 조정대상지역이었으면 2년 거주)했"
        + ("다고 가정했어요(12억 넘는 몫은 따로 양도세가 붙어요)" if over_cap else "고 12억 이하라고 가정했어요") + ". 내 경우는 세무사나 홈택스 상담으로 확인하세요",
    ]
    if not loan: out.append("주담대 없이 사는 걸로 봐서 대출 처분 조건(6개월)은 뺐어요")
    return out

def region_info(code, name):
    return {"code": code, "name": name, "regulated": is_regulated(code), "capital_area": is_capital(code)}

def plan(new_date, new_code, new_name, old_code, old_name, today, sell_date=None, old_date=None, contract=None,
         loan=True, sell_price=None, sell_loan=0):
    sell_first = bool(sell_date and sell_date <= new_date)
    cgt_ok = not (old_date and new_date < add_years(old_date, 1))   # 지금 집을 산 지 1년 지나서 새 집을 사야 일시적 2주택
    dl = deadlines(new_date, new_code, old_code, loan, contract, cgt_ok)
    for d in dl: d["days_left"] = (datetime.date.fromisoformat(d["date"]) - today).days
    over_cap = bool(sell_price and sell_price > R["one_home_tax_free_cap"])
    b = bridge(new_date, sell_date, dl, sell_price, sell_loan) if sell_date else None
    out = {"new_date": ds(new_date), "today": ds(today),
           "new_region": region_info(new_code, new_name), "old_region": region_info(old_code, old_name),
           "deadlines": dl, "summary": summary_text(dl, new_date, sell_date, sell_first)}
    if b: out["bridge"] = b
    if notes := plan_notes(new_date, new_code, today, dl, b, contract, old_date, cgt_ok, sell_first, sell_date, sell_price, over_cap):
        out["notes"] = notes
    out["assumptions"] = assumptions(loan, over_cap)
    return out

def check_args(a, today):
    """옵션끼리 안 맞거나 말이 안 되는 날짜·금액이면 한 줄 안내로 멈춘다."""
    for opt, v in (("--new-region", a.new_region), ("--old-region", a.old_region)):
        if not v.strip(): raise SystemExit(f"{opt}이 비어 있어요. 시·군·구 이름을 넣어 주세요(예: {opt} 성동구)")
    if a.sell_loan and a.sell_price is None: raise SystemExit("--sell-loan은 --sell-price(지금 집 매도가)와 같이 넣어 주세요")
    if (a.sell_price is not None and a.sell_price <= 0) or a.sell_loan < 0:
        raise SystemExit("--sell-price는 0보다 큰, --sell-loan은 0 이상인 만원 단위 숫자로 넣어 주세요")
    if a.sell_price is not None and not a.sell_date:
        raise SystemExit("메울 돈은 지금 집 매도 잔금일을 알아야 계산해요. --sell-date 2027-06-30처럼 같이 넣어 주세요")
    if a.old_date and a.old_date > a.new_date: raise SystemExit("--old-date(지금 집 산 날)가 새 집 잔금일보다 늦어요. 날짜를 확인해 주세요")
    if a.new_contract and a.new_contract > a.new_date: raise SystemExit("--new-contract(계약금 낸 날)가 새 집 잔금일보다 늦어요. 날짜를 확인해 주세요")
    if abs((a.new_date - today).days) > 365 * 10:
        raise SystemExit(f"새 집 잔금일 {a.new_date}이 오늘과 10년 넘게 떨어져 있어요. 날짜를 확인해 주세요")
    if a.sell_date and abs((a.sell_date - a.new_date).days) > 365 * 10:
        raise SystemExit(f"매도 잔금일 {a.sell_date}이 새 집 잔금일({a.new_date})과 10년 넘게 떨어져 있어요. 날짜를 확인해 주세요")
    if a.old_date and a.old_date.year < 1960:
        raise SystemExit(f"--old-date(지금 집 산 날) {a.old_date}이 너무 옛날이에요. 년-월-일을 확인해 주세요(예: 2019-05-20)")

def main():
    p = KoParser(description="갈아타기 기한 달력(지금 집을 언제까지 팔아야 하나)", example=EXAMPLE)
    D = "년-월-일"
    p.add_argument("--new-date", type=full_day, required=True, metavar=D, help="새 집 잔금일(예정)")
    p.add_argument("--new-region", required=True, metavar="지역", help="새 집 시군구(성동구, 수원 영통, 11200)")
    p.add_argument("--old-region", required=True, metavar="지역", help="지금 집 시군구")
    p.add_argument("--sell-date", type=full_day, metavar=D, help="지금 집 매도 잔금일(예정). 넣으면 두 채 기간·기한 지키는지 봐요")
    p.add_argument("--old-date", type=full_day, metavar=D, help="지금 집을 산 날(잔금일). 넣으면 1년·2년 보유 조건을 봐요")
    p.add_argument("--new-contract", type=full_day, metavar=D, help="새 집 계약금을 낸 날(2026-08-03까지면 양도세, 2026-08-26까지면 취득세 3년 그대로)")
    p.add_argument("--sell-price", type=man, metavar="만원", help="지금 집 매도가(넣으면 나중에 팔 때 메울 돈)")
    p.add_argument("--sell-loan", type=man, default=0, metavar="만원", help="지금 집에 남은 대출+세입자 보증금")
    p.add_argument("--no-loan", action="store_true", help="새 집을 주담대 없이 사면(6개월 처분 조건 빼기)")
    p.add_argument("--today", type=full_day, metavar=D, help="오늘 날짜(기본: 오늘)")
    a = p.parse_args()
    today = a.today or datetime.date.today()
    check_args(a, today)
    new_code, new_name = resolve_region(a.new_region)
    old_code, old_name = resolve_region(a.old_region)
    print(json.dumps(plan(a.new_date, new_code, new_name, old_code, old_name, today,
                          a.sell_date, a.old_date, a.new_contract, not a.no_loan, a.sell_price, a.sell_loan),
                     ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
