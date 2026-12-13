"""빠른 점검(네트워크 없이 1초 안): 지역 찾기·예산 계산·단지 이름 고르기 규칙.
usage: python3 tests/smoke.py   → 실패가 있으면 종료코드 1"""
import sys, pathlib, types
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "scripts"))
from rt import resolve_sgg, AmbiguousRegion
import budget
from analyze import pick_names

fails = []
def check(name, cond):
    if not cond: fails.append(name)

def region(q):
    try: return [n for _, n in resolve_sgg(q)]
    except AmbiguousRegion as e: return ("모호", [n for _, n in e.cands])

# 지역: 단어 단위, 모호하면 후보, 구 있는 시는 펼치기, 2026 개편
check("마포", region("마포") == ["서울특별시 마포구"])
check("남구≠강남구", region("남구")[0] == "모호" and "서울특별시 강남구" not in region("남구")[1])
check("서울 강서구", region("서울 강서구") == ["서울특별시 강서구"])
check("강서구 모호", region("강서구")[0] == "모호")
check("수원 펼침", len(region("수원")) == 4 and all("구" in n for n in region("수원")))
check("동탄", region("동탄") == ["경기도 화성시 동탄구"])
check("광주광역시 남구", region("광주광역시 남구") == ["전남광주통합특별시 남구"])
check("인천 서구 개편", region("인천 서구")[0] == "모호" and "인천광역시 검단구" in region("인천 서구")[1])
check("마포구청", region("마포구청") == ["서울특별시 마포구"])
check("없는 지역", region("아틀란티스") == ("모호", []))

# 예산: 규제·생애최초 LTV, 가격별 상한, 대출≤가격
def ns(**k):
    d = dict(cash=30000, income=9000, debt_yearly=0, region="11440", first=False, price=None, rate=4.98, years=30); d.update(k)
    return types.SimpleNamespace(**d)
loan = lambda price, **k: budget.loan_limit(price, ns(**k))
check("서울 일반 LTV 40%", loan(50000, income=99999)[2]["LTV"] == 20000)
check("서울 생애최초 70%", loan(50000, income=99999, first=True)[2]["LTV"] == 35000)
check("지방 생애최초 80%", loan(50000, income=99999, first=True, region="26350")[2]["LTV"] == 40000)
check("지방 일반 70%", loan(50000, income=99999, region="26350")[2]["LTV"] == 35000)
check("15억 초과 상한 4억", loan(200000, income=99999, cash=999999)[0] == 40000)
check("25억 초과 상한 2억", loan(300000, income=99999, cash=999999)[0] == 20000)
check("소득 0이면 대출 0", loan(50000, income=0)[0] == 0)
check("최대가: 현금 0이면 0", budget.max_price(ns(cash=0)) == 0)
mp = budget.max_price(ns(cash=40000, income=11000, region="11380", first=True))
check("은평 예시 8.7억 근처", 80000 <= mp <= 95000)

# 단지 이름: 정확히 같은 이름이 있으면 그 단지만, 1~4단지는 같은 동끼리 합산
rows = [{"aptNm": "현대", "umdNm": "문정동"}, {"aptNm": "현대2", "umdNm": "문정동"}, {"aptNm": "강변현대", "umdNm": "풍납동"}]
check("현대 정확일치", pick_names(rows, "현대", [("현대", 1), ("현대2", 1), ("강변현대", 1)]) == ["현대"])
rows = [{"aptNm": f"마포래미안푸르지오{i}단지", "umdNm": "아현동"} for i in (1, 2, 3, 4)]
got = pick_names(rows, "마포래미안푸르지오", [(r["aptNm"], 1) for r in rows])
check("마래푸 4개 단지 합산", len(got) == 4)

print(f"smoke: {len(fails)}건 실패" + (" → " + ", ".join(fails) if fails else ""))
sys.exit(1 if fails else 0)
