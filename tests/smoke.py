"""빠른 점검(네트워크·키 없이 1~2분): 지역 찾기·예산 계산·단지 이름 고르기 규칙.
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

# R1: 예산 지역 이름 해석(이름을 코드처럼 넣으면 비규제로 잘못 계산되던 문제), 입력 검사
check("budget 이름→코드", budget.resolve_region("은평구") == ("11380", "서울특별시 은평구"))
check("budget 코드 그대로", budget.resolve_region("41135")[0] == "41135")
check("budget 빈 지역", budget.resolve_region("") == ("", ""))
def exits(f, *a):
    try: f(*a); return False
    except SystemExit: return True
import io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    check("budget 수원은 구 고르기", exits(budget.resolve_region, "수원"))
    check("budget 없는 코드", exits(budget.resolve_region, "99999"))
rep = budget.report(ns(region=""))
check("budget 지역 없음 안내", "region_note" in rep and rep["region"]["regulated"] is False)
# R367: 「스트레스 DSR이 왜 줄여?」 답장용 가산 없는 DSR 한도(마포 10억·연 5천·4.98%: 가산 없이 약 3.11억 > 가산 붙여 2.28억)
rep = budget.report(ns(cash=30000, income=5000, region="11440", price=100000, rate=4.98))
dkey = next(k for k in rep["limits"] if k.startswith("DSR"))
check("budget 가산 없는 DSR 한도", 31000 <= rep.get("dsr_no_stress", 0) <= 31200 and rep["limits"][dkey] == 22757)
check("budget 소득 0이면 dsr_no_stress 없음", "dsr_no_stress" not in budget.report(ns(cash=30000, income=0, price=20000)))

# R1: 면적 입력(84㎡, 34평), 청약 주택형·주소, 감시 태그
from analyze import parse_area
check("면적 84㎡", parse_area("84㎡") == 84)
check("면적 34평→전용", 83 <= parse_area("34평") <= 86)
check("면적 이상값 거절", exits(parse_area, "넓은거"))
from subscription import house_type, addr_match
check("주택형 084.9800A→84A", house_type("084.9800A") == "84A")
check("청약 주소 서울시", addr_match("서울시", "서울특별시 서초구 서초동"))
check("청약 주소 분당", addr_match("분당구", "경기도 성남시 분당구 정자동") and not addr_match("분당구", "경기도 성남시 중원구"))
from watch import tag_of
r = lambda p, d="중개거래": {"dealAmount": str(p), "dealingGbn": d}
check("감시 신고가", tag_of(r(100000), 95000, 90000) == "신고가")
check("감시 급매", tag_of(r(80000), 95000, 90000) == "급매")
check("감시 직거래", tag_of(r(50000, "직거래"), 95000, 90000) == "직거래")
check("감시 보통", tag_of(r(89000), 95000, 90000) == "거래")

# R2: 대화 규칙(SKILL.md)이 빠지지 않았는지
skill = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "SKILL.md").read_text(encoding="utf-8")
check("SKILL 질문 하나 규칙", "질문은 딱 하나" in skill)
check("SKILL 금액은 숫자로", "구간 보기를 만들지 말고" in skill)
check("SKILL 가계약 경로", "어느 단지를 계약" in skill)
check("SKILL 트리거 가계약", "가계약" in skill.split("---")[1])
check("SKILL 은행 사전심사", "은행 사전심사가 최종" in skill)
# R7: 계산 막는 질문 먼저, 갈아타기 경로
check("SKILL 질문 순서 계산 우선", "계산을 막고 있는 것부터" in skill)
for _p in (30000, 59200, 75000, 80000, 95000, 130000):
    for _f in (False, True):
        for _o in (False, True):
            _d = budget.acq_detail(_p, _o, _f)
            check(f"R7 취득세 항목 합=합계 {_p}/{_f}/{_o}", _d["합계"] == budget.acq_cost(_p, _o, _f)
                  and _d["취득세"] + _d["지방교육세"] + _d["농어촌특별세"] + _d["생애최초_감면"] == _d["세금_합계"]
                  and _d["세금_합계"] + _d["중개보수_법무_등"] == _d["합계"])
check("SKILL 취득세는 acq_breakdown 그대로", "acq_breakdown" in skill)
check("SKILL 갈아타기 남은 대출 먼저", "지금 집에 남은 대출" in skill and "(`--first` 없이)" in skill)

# R3: 결정 리포트 렌더(예시 spec·빈 값·음수)
import json as _j
from report import render, eok, basis
_root = pathlib.Path(__file__).resolve().parent.parent / "k-realestate"
_spec = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_html = render(_spec)
check("리포트 None 노출 없음", "None" not in _html)
check("리포트 해요체 꼬리말", "아닙니다" not in _html and "투자 권유가 아니에요" in _html)
check("리포트 적용 한도 표시", "<tr class=bind>" in _html)
check("리포트 거래공백 점선", 'class="gap"' in _html and "점선은" in _html)
check("eok 음수", eok(-5000) == "-5,000만" and eok(-15000) == "-1억 5,000만" and eok(153800) == "15억 3,800만")
check("시세 근거 구간", basis(["2026.11", "2026.08"]).startswith("2026.08~2026.11"))
_m = _j.loads(_j.dumps(_spec)); _b = _m["budget"]; _b.update(monthly_payment=None, rate_pct=None, shortfall=0); _b.pop("limits")
_c = _m["candidates"][0]; _c["analysis"].pop("jeonse"); _c["analysis"]["monthly"] = []; _c["checks"] = []
_h2 = render(_m)
check("리포트 빈 값 안전", "None" not in _h2 and "금리 정보 없음" in _h2 and "그래프를 그리지 않았어요" in _h2)
check("R15 최근 실거래 표·직거래 안내", 'class="deals"' in _html and "<tr class=direct>" in _html and "시세 계산에서 빠져요" in _html)
check("R15 거래 끊긴 단지 안내", "2026.07 이후 6개월째 중개거래가 없어요" in _html and _html.count("개월째 중개거래가") == 1)
check("R15 모자란 돈 기준 가격", "25억 5,000만에 살 때" in _html)
_m3 = _j.loads(_j.dumps(_spec)); _m3["budget"]["dsr_note"] = "소득이 0이라 DSR 대출이 안 나와요"; _m3["candidates"][0]["analysis"]["price"].pop("last_deals")
_h3 = render(_m3); check("R15 dsr_note 표시·거래 없으면 표 생략", "소득이 0이라" in _h3 and _h3.count('class="deals"') == 1)

# R27 결정 리포트 디자인: 한눈에 비교 표·같은 눈금·조회 기간 전체 가로축·금리 연월·꼬리말 출처
from report import spark, ym_dot, short_name
check("R27 후보 2개면 한눈에 비교 표", _html.count('class="cmp"') == 1 and '<th>마포래미안푸르<span class="nw">지오</span></th>' in _html and "<th>파크뷰</th>" in _html)
_one = _j.loads(_j.dumps(_spec)); _one["candidates"] = _one["candidates"][:1]; _h1 = render(_one)
check("R27 후보 1개면 비교 표·같은 눈금 문구 없음", 'class="cmp"' not in _h1 and "같은 눈금" not in _h1)
check("R27 후보끼리 같은 눈금", _html.count("후보끼리 같은 눈금") == 2)
check("R27 금리 연월 점 표기", "평균금리 2026.10" in _html and "202610" not in _html and ym_dot("2026.10 기준") == "2026.10 기준")
check("R27 합산 꼬리 뺀 짧은 이름", short_name("마포래미안푸르지오 (4개 단지 합산)") == "마포래미안푸르지오")
_mm = [{"ym": f"2026{k:02d}", "median": (100000 if k in (1, 2) else None), "n": 1} for k in range(1, 13)]
_sv = spark(_mm)
check("R27 가로축은 조회 기간 전체", "2026.01</span>" in _sv and "2026.12</span>" in _sv and "M594.0" not in _sv)
check("R27 거래 끊김 문구 마지막 점", "마지막 점은 최근 시세가 아니에요" in _html)
check("R27 청약 없으면 꼬리말에 청약홈 없음", "청약홈" in _html and "청약홈" not in render({**_one, "subscription": []}))

# R99 결정 리포트 디자인: 가격대가 크게 다르면 후보마다 눈금·직거래 뺀 중개 건수·빈 동·이름표 줄바꿈
from report import shared_range
_lo = [{"ym": f"2026{k:02d}", "median": 80000 + k * 300, "n": 1} for k in range(1, 13)]
_hi = [{"ym": f"2026{k:02d}", "median": 300000 + k * 9000, "n": 1} for k in range(1, 13)]
_c = lambda m: {"analysis": {"monthly": m}}
check("R99 가격대 크게 다르면 후보마다 눈금", shared_range([_c(_lo), _c(_hi)]) == "own" and "단지마다 눈금이 달라요" in spark(_lo, rng="own")
      and "8억 3,600만" in spark(_lo, rng="own"))
check("R99 비슷한 가격대는 같은 눈금 유지", isinstance(shared_range(_spec["candidates"]), tuple) and shared_range(_spec["candidates"][:1]) is None)
check("R99 직거래만 있으면 중개 0건 표시", "중개 0건 · 직거래 등 1건" in _html and "중개 2건 · 직거래" not in _html)
_nd = _j.loads(_j.dumps(_one)); _nd["candidates"][0]["analysis"]["dong"] = None
check("R99 동 없으면 꼬리 점 없음", "서울특별시 마포구</p>" in render(_nd))
_rb = _j.loads(_j.dumps(_one)); _rb["candidates"][0]["analysis"]["rebuild"] = {"flag": "재건축 연한 도래(30년+)"}
check("R99 재건축 이름표 한 덩어리", '<span class="nw">재건축 연한 도래(30년+)</span>' in render(_rb))
check("R99 예시 spec 근거가 숫자와 맞음", "중개거래 1건" not in _html and "중개거래 0건" in _html)

# R4 설치 경험: README 숫자·명령이 실제와 맞는지, 첫 실행 오류가 친절한지
import re as _re, subprocess as _sp, tempfile as _tf, os as _os, urllib.error as _ue
_repo = _root.parent; _readme = (_repo / "README.md").read_text(encoding="utf-8")
_scripts = _root / "scripts"
_gl = len(_re.findall(r"^\*\*[^*]+\*\*$", (_root / "rules" / "glossary.md").read_text(encoding="utf-8"), _re.M))
_pr = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("README 용어 수", f"용어 사전 {_gl}개" in _readme)
check("README 원칙 수", f"원칙 {len(_re.findall(r'^[*][*][0-9]+[.] ', _pr, _re.M))}개" in _readme
      and f"쟁점 {len(_re.findall(r'^[*][*][A-Z][.] ', _pr, _re.M))}개" in _readme)
check("README 스크립트 존재", all((_scripts / f).exists() for f in set(_re.findall(r"python3 (\w+\.py)", _readme))))
check("README 이미지 추적", not any(l.strip() and l.strip() in _readme for l in (_repo / ".gitignore").read_text().splitlines() if "/" in l and "." in l.split("/")[-1]))
# R232 Claude Code에게 맡기는 설치: 사람용 짧은 판 말고 1~6번 순서를 따르라는 줄·원문 주소·키 저장은 「키 복사했어」 뒤에만
_q232 = _readme.split("## 이런 분께")[0]
check("R232 README Claude Code는 1~6번 순서·원문 주소", "설치를 맡은 Claude Code에게" in _q232 and "1~6번을 그대로" in _q232
      and "raw.githubusercontent.com/jinnyjiinlee/k-realestate-skill/main/README.md" in _q232
      and _q232.index("설치를 맡은 Claude Code에게") < _q232.index("### 직접 설치하기"))
check("R232 README 키 저장은 「키 복사했어」 뒤에만", "「키 복사했어」라고 한 뒤에만" in _q232)
import common as _cm
check("키 오류 API 이름", "아파트 매매 실거래가 상세 자료" in _cm.key_error("https://x/RTMSDataSvcAptTradeDev/get"))
def _deny(*a, **k): raise _ue.HTTPError("u", 403, "Forbidden", {}, None)
_orig = _cm.urllib.request.urlopen; _cm.urllib.request.urlopen = _deny; _os.environ.setdefault("DATA_GO_KR_KEY", "x" * 64)
try: _cm._get("https://x/ApplyhomeInfoDetailSvc/v1", {}); check("403은 친절한 한 줄", False)
except SystemExit as e: check("403은 친절한 한 줄", "청약홈 분양정보" in str(e))
finally: _cm.urllib.request.urlopen = _orig
def _run(*args, home=None):
    env = dict(_os.environ, **({"HOME": home} if home else {}))
    return _sp.run([sys.executable, *args], cwd=_scripts, capture_output=True, text=True, env=env)
_r = _run("report.py"); check("report 인자 없음 → 사용법", _r.returncode != 0 and "사용법" in _r.stderr and "Traceback" not in _r.stderr)
_r = _run("rt.py", "마포"); check("rt.py 지역 찾기", '"11440"' in _r.stdout)
_r = _run("rt.py", "중구"); check("rt.py 모호 → 후보", _r.returncode == 2 and "candidates" in _r.stdout)
with _tf.TemporaryDirectory() as _h:
    _r = _run("watch.py", "list", home=_h); check("watch list 빈 목록", "없어요" in _r.stdout)
    _run("watch.py", "add", "마포구", "마포래미안푸르지오", "84", home=_h)
    _r = _run("watch.py", "remove", "마포래미안푸르지오", home=_h); check("watch remove", "해제" in _r.stdout)
    _r = _run("watch.py", "--help", home=_h); check("watch --help → 사용법", _r.returncode == 0 and "사용법" in _r.stdout)
# R57 watch remove <단지명> [전용㎡]: 같은 단지 다른 평형은 남기고, 지운 단지의 기준도 같이 지운다
import watch as _wt
_wl = [{"area": "성남시 분당구", "apt": "현대", "size": 84.9}, {"area": "성남시 분당구", "apt": "현대", "size": 59.8}, {"area": "마포구", "apt": "마포", "size": 84.5}]
_k, _g = _wt.remove_items(_wl, " 현대 ", 84); check("R57 remove 평형만", [x["size"] for x in _g] == [84.9] and len(_k) == 2)
_k, _g = _wt.remove_items(_wl, "현대"); check("R57 remove 평형 없으면 전부", len(_g) == 2 and _k == _wl[2:])
try: _wt.remove_items(_wl, "현대", 74); check("R57 remove 없는 평형 → 평형 안내", False)
except SystemExit as e: check("R57 remove 없는 평형 → 평형 안내", "84.9㎡, 59.8㎡" in str(e) and "현대은" not in str(e))
with _tf.TemporaryDirectory() as _h:
    _c = pathlib.Path(_h) / ".config" / "k-realestate"; _c.mkdir(parents=True); (_c / "watch.json").write_text(_j.dumps(_wl[:2]), encoding="utf-8")
    _s = pathlib.Path(_h) / ".cache" / "k-realestate"; _s.mkdir(parents=True)
    (_s / "watch_state.json").write_text(_j.dumps({"성남시 분당구|현대|84.9": ["a"], "성남시 분당구|현대|59.8": ["b"]}), encoding="utf-8")
    _r = _run("watch.py", "remove", "현대", "34평", home=_h)
    check("R57 remove CLI 평형만·기준 정리", "현대 84.9㎡" in _r.stdout and _j.loads((_s / "watch_state.json").read_text()) == {"성남시 분당구|현대|59.8": ["b"]}
          and "59.8" in _run("watch.py", "list", home=_h).stdout)
check("R57 문서에 remove 평형", "<단지> [전용㎡]" in (_root / "rules" / "situations.md").read_text(encoding="utf-8") and "<단지명> [전용㎡]" in _readme)
# R141 새 기능: watch remove 지역·--dong으로 좁히기, 같은 이름이 여러 곳이면 몰래 다 빼지 않고 묻기
_wl141 = [{"area": "마포구", "apt": "래미안", "size": 84}, {"area": "서울 강동구", "apt": "래미안", "size": 84},
          {"area": "마포구", "apt": "현대", "size": 84, "dong": "공덕동"}, {"area": "마포구", "apt": "현대", "size": 59, "dong": "아현동"},
          {"area": "부산 중구", "apt": "신당", "size": 59}]
try: _wt.remove_items(_wl141, "래미안"); check("R141 같은 이름 다른 지역 → 묻기", False)
except SystemExit as e: check("R141 같은 이름 다른 지역 → 묻기", "여러 곳에서" in str(e) and "remove 마포구 래미안" in str(e) and "래미안이" not in str(e).split("'")[0])
try: _wt.remove_items(_wl141, "현대"); check("R141 같은 이름 다른 동 → --dong 안내·조사 가", False)
except SystemExit as e: check("R141 같은 이름 다른 동 → --dong 안내·조사 가", "--dong 공덕동" in str(e) and "'현대'가" in str(e))
_k, _g = _wt.remove_items(_wl141, "래미안", area="서울 마포구"); check("R141 --area 이름 달라도 같은 구", _g == _wl141[:1] and len(_k) == 4)
_k, _g = _wt.remove_items(_wl141, "현대", dong="공덕"); check("R141 --dong 동 글자 없이도", [x["size"] for x in _g] == [84])
try: _wt.remove_items(_wl141, "래미안", area="송파구"); check("R141 지역에 없음 → 목록 안내", False)
except SystemExit as e: check("R141 지역에 없음 → 목록 안내", "송파구에는" in str(e) and "마포구 현대(공덕동) 84㎡" in str(e))
check("R141 split_region 두 단어 지역·단지 이름은 지역 아님", _wt.split_region(["부산", "중구", "신당", "59"], _wl141) == ("부산 중구", ["신당", "59"])
      and _wt.split_region(["마포구", "래미안"], _wl141) == ("마포구", ["래미안"]) and _wt.split_region(["래미안"], _wl141) == (None, ["래미안"]))
with _tf.TemporaryDirectory() as _h:
    _c = pathlib.Path(_h) / ".config" / "k-realestate"; _c.mkdir(parents=True); (_c / "watch.json").write_text(_j.dumps(_wl141), encoding="utf-8")
    _r = _run("watch.py", "remove", "서울", "마포구", "래미안", "84", home=_h); _r2 = _run("watch.py", "remove", "현대", "--dong", "아현동", home=_h)
    _r3 = _run("watch.py", "remove", "--area", home=_h)
    check("R141 remove CLI 지역 앞에·--dong", "감시 해제: 마포구 래미안 84㎡" in _r.stdout and "현대(아현동)" in _r2.stdout
          and "--area 뒤에" in _r3.stderr and len(_j.loads((_c / "watch.json").read_text())) == 3)
check("R141 문서에 remove [지역]", "remove [지역] <단지명>" in _readme and "remove [지역] <단지>" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))

# R6 에러·예외: 트레이스백 대신 한 줄 안내
_q22 = '{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"SERVICE ERROR","returnAuthMsg":"LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR","returnReasonCode":"22"}}}'
check("API 한도 초과 → 한도 안내", _cm.api_error("https://x/RTMSDataSvcAptTradeDev", _q22) == _cm.QUOTA_MSG)
check("API 한도 초과(XML)", _cm.api_error("u", "<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg><returnReasonCode>22</returnReasonCode>") == _cm.QUOTA_MSG)
check("API 미등록 키 → 키 안내", "활용신청" in _cm.api_error("https://x/RTMSDataSvcAptRent", '{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"SERVICE_KEY_IS_NOT_REGISTERED_ERROR"}}}'))
check("API 정상 응답은 통과", _cm.api_error("u", '{"response":{"header":{"resultCode":"000"},"body":{}}}') is None)
class _R:
    def __init__(s, t): s.t = t
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def read(s): return s.t.encode()
_cm.urllib.request.urlopen = lambda *a, **k: _R("<html>점검 중</html>")
try: _cm.call_json("https://x/y", {"a": 1}); check("HTML 응답 → 한 줄", False)
except SystemExit as e: check("HTML 응답 → 한 줄", "읽지 못했어요" in str(e))
finally: _cm.urllib.request.urlopen = _orig
check("빈 지역 이름 안내", "비어 있어요" in str(AmbiguousRegion("", [])))
for _args, _want in [(("analyze.py", "마포구", "래미안", "--months", "abc"), "1~120"),
                     (("analyze.py", "마포구", "래미안", "--dong"), "동 이름"),
                     (("subscription.py", "성남", "--months"), "1~36"),
                     (("find.py", "--max", "0", "--areas", "마포구"), "--max"),
                     (("find.py", "--max", "90000", "--areas", ","), "--areas"),
                     (("find.py", "--max", "90000", "--areas", "마포구", "--size", "-3"), "--size")]:
    _r = _run(*_args); check(f"입력 오류 한 줄: {' '.join(_args)}", _r.returncode != 0 and _want in _r.stderr and "Traceback" not in _r.stderr)
_r = _run("rt.py", "아틀란티스", "래미안"); check("입력 오류 한 줄: rt.py 아틀란티스 래미안", _r.returncode == 2 and "못 찾았어요" in _r.stdout and "Traceback" not in _r.stderr)
with _tf.TemporaryDirectory() as _d:
    _s = pathlib.Path(_d) / "s.json"; _s.write_text("{}")
    _r = _run("report.py", str(_s), str(pathlib.Path(_d) / "o.html")); check("report 빈 spec → 빠진 항목", "빠졌어요" in _r.stderr and "Traceback" not in _r.stderr)
    _s.write_text('{"title":"a","date":"b","candidates":[{"analysis":{"error":"x"}}]}')
    _r = _run("report.py", str(_s), str(pathlib.Path(_d) / "o.html")); check("report 오류 analysis 거절", "오류 결과" in _r.stderr)
    (pathlib.Path(_d) / ".config" / "k-realestate").mkdir(parents=True); (pathlib.Path(_d) / ".config" / "k-realestate" / "watch.json").write_text("[{bad")
    _r = _run("watch.py", "list", home=_d); check("watch 깨진 목록 → 안내", "깨졌어요" in _r.stderr and "Traceback" not in _r.stderr)

# R5 용어·원칙: 문서 속 예시 숫자가 계산식·loan_rules와 맞는지
_gt = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_ct = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_mw = lambda p, r: round(budget.monthly_payment(p, r, 30))   # 만원
check("용어 원리금 예시", f"월 약 {_mw(40000, 5)}만 원" in _gt)
check("원칙 금리 예시", f"4%면 월 약 {_mw(30000, 4)}만 원" in _pr and f"6%면 약 {_mw(30000, 6)}만 원" in _pr)
_caps = budget.R["cap_by_price_capital_or_regulated"]
check("용어 가격별 상한 = loan_rules", f"15억 이하 {_caps[0][1]//10000}억" in _gt and f"25억 초과 {_caps[2][1]//10000}억" in _gt)
check("용어 스트레스 = loan_rules", f"{budget.R['stress_add_pct']['capital_or_regulated']:g}%p를 더한" in _gt
      and f"+{budget.R['stress_add_pct']['other']:g}%p" in _gt)
check("용어 생애최초 감면 = loan_rules", f"최대 {budget.R['acq_tax_first_home_relief_cap']}만 원" in _gt)
check("용어 LTV 생애최초 = loan_rules", f"70%, 그 밖의 지방 {round(budget.R['ltv']['first_home_noncapital']*100)}%" in _gt)
check("용어 취득세 예시 = 계산", round(100000 * 0.03 * 1.1) == 3300 and "3,300만 원" in _gt)
# R89 용어: 취득세 주택 수(분양권·오피스텔), 갱신 5% 상한, 확정일자 우선변제
check("용어 주택 수 항목", "**주택 수 (취득세 중과 기준)**" in _gt and "분양권·입주권" in _gt and "1억 원 이하" in _gt)
check("용어 갱신 5% 상한", "직전 금액의 5%까지만" in _gt)
check("용어 확정일자 우선변제", "우선변제권" in _gt and "날짜 순서대로 보증금을 돌려받는다." not in _gt)
check("타임라인 주택 수 안내", "「주택 수」" in (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))
check("용어 형식(한 줄 있음)", all(("- 한 줄:" in b or b.count("\n- ") >= 2) for b in _gt.split("\n**")[1:]))
# R101 용어: 인지세(인지세법 제3조 금액)가 용어·타임라인에 같은 숫자로, 장기보유특별공제 개정 안내
_ct101 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R101 인지세 용어·타임라인 같은 금액", "**인지세 (계약서에 붙는 세금)**" in _gt
      and all("1억 초과~10억 이하 15만 원" in x and "10억 초과 35만 원" in x for x in (_gt, _ct101)) and "「인지세」" in _ct101)
check("R101 장기보유특별공제 개정 안내", "장기보유특별공제" in _gt and "2026-12-02" in _gt)
check("rules em dash 없음", "\u2014" not in _gt + _pr + _ct)
# R353 용어: 원금균등상환 예시 숫자가 계산과 같고, 토허 허가 처리 15일·4개월 입주가 용어·타임라인에 같이
_r353 = 0.05 / 12
_m353 = 40000 * _r353 / (1 - (1 + _r353) ** -360)
check("R353 원금균등 첫 달·마지막 달·총이자", "**원금균등상환**" in _gt and f"첫 달 약 {round(40000/360 + 40000*_r353)}만 원" in _gt
      and f"마지막 달 약 {round(40000/360*(1+_r353))}만 원" in _gt and round(40000*_r353*361/2/10000) == 3
      and round((_m353*360 - 40000) / 100) * 100 == 37300 and "3억 7,300만 원" in _gt)
_ct353 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R353 토허 허가 15일·4개월 입주", "15일 안에 허가 여부" in _gt and "15일 안팎" in _ct353 and "4개월 안에 입주" in _ct353)
# R29 용어·원칙: 스크립트가 꺼내는 말(위험가중치·중도상환수수료)이 용어 사전에 있고 숫자가 loan_rules·budget와 같음
check("R29 위험가중치 용어 = budget 기준", "**은행 위험가중치 상향 (2027년 1분기)**" in _gt and f"대출 {budget.R['risk_weight_loan_over']//10000}억 초과이면서 DSR 35% 초과" in _gt
      and "15억 이하 집 LTV 60% 초과" in _gt and "15억 초과 집 LTV 40% 초과" in _gt)
check("R29 중도상환수수료 용어", "**중도상환수수료**" in _gt and "중도상환수수료" in (_root / "scripts" / "budget.py").read_text() and round(40000 * 0.006 * 2 / 3) == 160 and "160만 원" in _gt)
check("R29 장충금 매도인 부담 오해 문장 없음", "장기수선충당금은 매도인 부담분" not in _ct and "**장기수선충당금 (장충금)**" in _gt)
check("R29 정책대출은 계산 밖이라고 적힘", "이 스킬 계산에는 넣지 않는다" in _gt)
# R17 용어·원칙: 급매 기준 = watch.py, 대출 전입·처분 조건이 세 문서에 같이 있음, 틀렸던 토허 문장 재발 방지
import watch as _wt
check("용어 급매 기준 = watch.CHEAP", f"{round((1 - _wt.CHEAP) * 100)}% 이상 싸게" in _gt)
check("전입·처분 6개월 세 문서", all("6개월 안" in s for s in (_gt, _pr, _ct)))
check("토허 일시적 2주택 과장 문장 없음", "일시적 2주택이 막혀" not in _pr)
check("용어 이상한 머리말 없음", "생기는 일 대신" not in _gt)

# R8 코드 품질: 공통 도우미가 한 곳에서 같은 규칙을 쓰는지
import ast as _ast, rt as _rt, analyze as _an, find as _fd
_rm = _rt.months_back(4)
check("R8 캐시 기간(이번 달 0.5·3개월 1·그 전 60)",
      [_rt.cache_days_for(m) for m in _rm] == [0.5, 1, 1, 60])
check("R8 해제 거래 제외", len(_rt.sale_rows([{"cdealType": "O"}, {"cdealType": " "}, {}])) == 2)
_dr = [{"umdNm": "정자동"}, {"umdNm": "수내동"}, {"umdNm": "수내동"}]
check("R8 동 고르기", _an.pick_dong(_dr) == ("수내동", {"정자동": 1, "수내동": 2}) and _an.pick_dong(_dr, "정자동")[0] == "정자동")
_y = __import__("datetime").date.today().year
check("R8 재건축 연한 analyze=find", _fd.age_flag(_y - 30) == "재건축 연한 도래" and _an.rebuild_block(_y - 30, "11440")["flag"].startswith("재건축 연한 도래")
      and _fd.age_flag(_y - 25) == "연한 임박" and _fd.age_flag(_y - 10) == "" and _fd.age_flag(None) == "")
_rt.load_sgg.cache_clear(); [_rt.find_sgg(q) for q in ("마포", "분당", "수원")]
check("R8 sgg.json 한 번만 읽기", _rt.load_sgg.cache_info().misses == 1)
_buf = io.StringIO()
with contextlib.redirect_stdout(_buf):
    try: _rt.exit_ambiguous(AmbiguousRegion("중구", [("11140", "서울특별시 중구")])); _code = None
    except SystemExit as e: _code = e.code
check("R8 모호 지역 JSON 형식", _code == 2 and _j.loads(_buf.getvalue())["candidates"] == ["서울특별시 중구"])
check("R8 취득세 합계 = 항목 합(전 구간)", all(budget.acq_cost(p, o, f) == sum(v for k, v in budget.acq_detail(p, o, f).items()
      if k not in ("취득세율_pct", "세금_합계", "합계")) for p in range(1000, 300001, 2345) for o in (0, 1) for f in (0, 1)))
_unused = []
for _f in sorted((pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "scripts").glob("*.py")):
    _t = _ast.parse(_f.read_text())
    _imp = {a.asname or a.name.split(".")[0] for n in _ast.walk(_t) if isinstance(n, (_ast.Import, _ast.ImportFrom)) for a in n.names}
    _use = {n.id for n in _ast.walk(_t) if isinstance(n, _ast.Name)}
    _unused += [f"{_f.name}:{x}" for x in _imp - _use]
check("R8 안 쓰는 import 없음 " + ",".join(_unused), not _unused)

# R9 갈아타기(--sell-price)
check("R9 중개보수 9억=0.5%+부가세", budget.brokerage_fee(90000) == 495)
check("R9 중개보수 1.8억 한도 80만+부가세", budget.brokerage_fee(18000) == 88 and budget.brokerage_fee(10000) == 55)
check("R9 중개보수 15억=0.7%", budget.brokerage_fee(150000) == 1155)
_sale = budget.sale_plan(90000, 30000, 5000)
check("R9 팔고 남는 돈", _sale["net_from_sale"] == 90000 - 30000 - 495 and _sale["cash_total"] == _sale["net_from_sale"] + 5000
      and "tax_note" not in _sale and "note" not in _sale)
check("R9 12억 초과 양도세 안내·대출>매도가", "tax_note" in budget.sale_plan(130000, 140000, 0)
      and "note" in budget.sale_plan(130000, 140000, 0) and budget.sale_plan(130000, 140000, 0)["cash_total"] == 0)
_r9 = budget.report(ns(cash=5000, sell_price=90000, sell_loan=30000), "")
check("R9 report 매도 현금으로 최대가", _r9["sale"]["cash_total"] == 64505
      and _r9["max_price"] == budget.max_price(ns(cash=64505)))
check("R9 갈아타기 문서 반영", "--sell-price" in (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text()
      and "--sell-price" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "SKILL.md").read_text())

# R10: SKILL.md가 가리키는 파일·옵션이 실제로 있는지, 문장 규칙
import re
_root = pathlib.Path(__file__).resolve().parent.parent / "k-realestate"
_refs = set(re.findall(r"(rules/[\w.]+|templates/[\w.]+)", skill))
check("R10 SKILL이 가리키는 rules/templates 파일 존재", _refs and all((_root / r).exists() for r in _refs))
_skill_scripts = set(re.findall(r"python3 (\w+\.py)", skill))
check("R10 SKILL이 가리키는 스크립트 존재", all((_root / "scripts" / s).exists() for s in _skill_scripts))
_bsrc = (_root / "scripts" / "budget.py").read_text(encoding="utf-8")
check("R10 SKILL의 budget 옵션이 코드에 있음", all(f'"{o}"' in _bsrc for o in set(re.findall(r"(--[a-z][\w-]+)", skill.split("1. **예산**")[1].split("2. **후보")[0]))))
check("R10 SKILL em dash 없음", "—" not in skill)
check("R10 SKILL 월 상환→연 환산", "× 12" in skill)
check("R10 SKILL 트리거 실사용 표현", all(w in skill.split("---")[1] for w in ("내 집 마련", "대출 얼마", "지금 사도", "청약")))
check("R10 SKILL 해요체 면책", "투자 권유가 아닙니다" not in skill)

# R11 스크립트 정확성
check("R11 최대가 50억 상한 없음", budget.max_price(ns(cash=2000000, income=50000, region="11680")) > 1000000)
check("R11 서울 전체는 규칙 같아 계산", budget.resolve_region("서울")[0][:2] == "11" and "25곳" in budget.resolve_region("서울")[1])
check("R11 인천 서구 개편 두 구 계산", budget.resolve_region("인천 서구")[1] == "인천광역시 서해구·검단구")
with contextlib.redirect_stdout(io.StringIO()):
    check("R11 경기는 규칙 달라 후보", exits(budget.resolve_region, "경기"))
check("R11 중개보수 상한 반영(25억)", budget.brokerage_fee(250000) == 1925 and budget.acq_detail(250000)["중개보수_법무_등"] == 1925 + 375)
check("R11 9억 이하는 0.7% 그대로", budget.acq_detail(90000)["중개보수_법무_등"] == 630)
from subscription import rank1_rates
_rows = [{"HOUSE_TY": "084.3558 ", "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": "01", "SUPLY_HSHLDCO": 642, "REQ_CNT": "164", "CMPET_RATE": "(△478)"},
         {"HOUSE_TY": "084.3558 ", "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": "02", "SUPLY_HSHLDCO": 642, "REQ_CNT": "10", "CMPET_RATE": "(△468)"},
         {"HOUSE_TY": "059.9445A", "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": "01", "SUPLY_HSHLDCO": 37, "REQ_CNT": "47", "CMPET_RATE": "1.27"},
         {"HOUSE_TY": "059.9445A", "SUBSCRPT_RANK_CODE": 2, "RESIDE_SECD": "01", "SUPLY_HSHLDCO": 37, "REQ_CNT": "19", "CMPET_RATE": "-"}]
check("R11 청약 미달은 음수 아닌 0.26", rank1_rates(_rows) == {"84": 0.26, "59A": 1.27})

# R12 대출·세금 규칙 최신성: 2026-07-01 규제지역 추가(동탄·기흥·구리), 문서와 규칙 일치
for _q in ("동탄", "기흥", "구리"):
    check(f"R12 {_q} 규제지역", budget.is_regulated(budget.resolve_region(_q)[0]))
check("R12 동탄 일반 LTV 40%", loan(50000, income=99999, region="41597")[2]["LTV"] == 20000)
with contextlib.redirect_stdout(io.StringIO()):
    check("R12 화성은 동탄만 규제라 구 고르기", exits(budget.resolve_region, "화성"))
_readme = (_root.parent / "README.md").read_text(encoding="utf-8")
_n_gg = sum(c.startswith("41") for c in budget.R["regulated_codes"])
check("R12 README 규제지역 경기 수 = loan_rules", f"경기 {_n_gg}곳" in _readme)
check("R12 토허 안내에 동탄·기흥·구리 기한", "2027-12-31" in budget.R["land_permit_note"])
check("R12 README 기준일 = loan_rules as_of", f"지금 들어 있는 대출 기준 ({budget.R['as_of']})" in _readme)

# R13 스크립트 정확성: 최대가 내림, 대출 0 안내, 입력 범위, 청약 대표 주소·경쟁률 빈 이유, 감시 연속 신고가
for _k in (dict(cash=300000, income=50000, region="11650"), dict(cash=40000, income=11000, region="11380", first=True), dict(cash=12345, income=4321, region="26350")):
    _a = ns(rate=4.0, **_k); _mp = budget.max_price(_a)
    check(f"R13 최대가는 실제로 살 수 있는 값 {_k['cash']}", _mp % 100 == 0 and _a.cash + budget.loan_limit(_mp, _a)[0] >= _mp + budget.acq_cost(_mp, first=_a.first))
check("R13 소득 0 → dsr_note", "소득이 0" in budget.report(ns(income=0, cash=20000)).get("dsr_note", ""))
check("R13 기존 대출 과다 → dsr_note", "DSR" in budget.report(ns(income=9000, debt_yearly=5000)).get("dsr_note", ""))
check("R13 대출 여유 있으면 dsr_note 없음", "dsr_note" not in budget.report(ns()))
_r = _run("budget.py", "--cash", "1", "--income", "1", "--price", "0", "--rate", "4"); check("R13 --price 0 거절", _r.returncode != 0 and "--price" in _r.stderr)
check("R13 면적 0 거절", exits(parse_area, "0") and exits(parse_area, "900"))
check("R13 청약 대표 주소만", not addr_match("서울", "인천광역시 계양구 귤현동, 경기도 부천시 대장동, 서울특별시 강서구 오곡동 일원"))
from subscription import competition_note
check("R13 경쟁률 빈 이유", "접수" in competition_note("2026-12-15", "2026-12-13") and "공공분양" in competition_note("2026-10-26", "2026-12-13")
      and "공공분양" in competition_note(None, "2026-12-13"))
check("R13 12개월 미만이면 직전 6개월 모름", _an.volume_block([], _rt.months_back(6))["prev6m"] is None and _an.volume_block([], _rt.months_back(12))["prev6m"] == 0)
import watch as _wt
_wt.locate_complex = lambda *a: ("11440", "x")
_mk = lambda d, p: {"aptNm": "가", "umdNm": "동", "excluUseAr": "84.9", "dealYear": "2026", "dealMonth": "11", "dealDay": str(d), "floor": "5",
                     "dealAmount": f"{p:,}", "dealingGbn": "중개거래", "cdealType": " ", "ym": "202611"}
_rows13 = [_mk(1, 100000), _mk(5, 110000), _mk(9, 105000)]
_wt.collect = lambda *a: _rows13
_msgs, _ = _wt.check({"area": "x", "apt": "가", "size": 84}, {_wt.deal_key(_rows13[0])})
check("R13 감시 새 거래끼리 신고가 순서", [m.split("]")[0] for m in _msgs] == ["[신고가", "[거래"])

# R14: 페르소나 대화 규칙(반말 사용자에게도 해요체, 동네 흐름은 스크립트 숫자로)
check("R14 SKILL 반말에도 해요체", "반말로 물어도 해요체" in skill and "반말로 맞춘다" not in skill)
_sit = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R14 SKILL 동네 흐름은 손 집계 금지", "손으로 모아 세지 않는다" in _sit and "region_trend.yoy_pct" in skill and "「동네 흐름」" in skill and "## 동네 흐름" in _sit)
check("R14 analyze 출력에 region_trend·volume 키", all(k in _an.region_block([], _rt.months_back(12)) for k in ("yoy_pct", "trades_last6m"))
      and "last6m" in _an.volume_block([], _rt.months_back(12)))

# R16 README·설치: watch add는 오타를 등록하지 않고, 키가 없어도 막히지 않음 / report 완료 문구 / README 업데이트 절차
_env_nokey = {k: v for k, v in _os.environ.items() if k not in ("DATA_GO_KR_KEY", "CLAUDE_CONFIG_DIR")}
def _run_nokey(*args, home):
    return _sp.run([sys.executable, *args], cwd=_scripts, capture_output=True, text=True, env=dict(_env_nokey, HOME=home))
with _tf.TemporaryDirectory() as _h:
    _r = _run_nokey("watch.py", "add", "없는구", "아무", "84", home=_h)
    check("R16 watch add 지역 오타 → 등록 안 함", _r.returncode != 0 and "등록하지 않았어요" in _r.stderr
          and not (pathlib.Path(_h) / ".config" / "k-realestate" / "watch.json").exists())
    _r = _run_nokey("watch.py", "add", "마포구", "마포래미안푸르지오", "84", home=_h)
    check("R16 watch add 키 없음 → 등록하고 안내", "관심 단지 추가" in _r.stdout and "처음 실행할 때" in _r.stdout)
    _r = _run("report.py", str(_root / "templates" / "spec_example.json"), str(pathlib.Path(_h) / "r.html"))
    check("R16 report 완료 문구 한국어", _r.returncode == 0 and "리포트를 만들었어요" in _r.stdout and "saved" not in _r.stdout)
check("R16 README 업데이트는 옛 폴더 지우고 복사", "rm -rf ~/.claude/skills/k-realestate" in _readme and "Remove-Item" in _readme)
check("R16 README 파이썬 확인·ZIP 안내", "python3 --version" in _readme and "Download ZIP" in _readme)
check("R16 README·SKILL 원칙 단계 이름 일치", "판단 원칙에 비춰 보기" in _readme and "판단 원칙에 비춰 보기" in skill and "원칙 대입" not in _readme + skill)

# R18 에러·예외: 한국어 금액, 영어 argparse 오류 없음, 금리 오류 한 줄, 0건 안내
check("R18 금액 9억·3억5000·5천만원", [_cm.man(x) for x in ("9억", "3억5000", "3억 5천만", "5천만원", "9,000", "90000")] == [90000, 35000, 35000, 5000, 9000, 90000])
for _bad in ("abc", "nan", "inf", "억", ""):
    try: _cm.man(_bad); check(f"R18 금액 거절 {_bad!r}", False)
    except Exception as e: check(f"R18 금액 거절 {_bad!r}", "못 읽었어요" in str(e))
for _args, _want in [(("budget.py", "--income", "9000"), "빠졌어요: --cash"),
                     (("budget.py", "--cash", "3억요", "--income", "9000"), "금액을 못 읽었어요"),
                     (("budget.py", "--cash", "1억", "--income", "9000", "--years", "abc"), "--years 값을 못 읽었어요"),
                     (("budget.py", "--cash", "1억", "--income", "9000", "--rate", "nan"), "숫자가 아니에요"),
                     (("budget.py", "--cash", "1억", "--income", "9000", "--cash"), "뒤에 값을"),
                     (("find.py", "--max", "9억", "--areas", "마포구", "--foo"), "모르는 옵션"),
                     (("find.py",), "빠졌어요")]:
    _r = _run(*_args); check(f"R18 한국어 옵션 오류: {' '.join(_args)}", _r.returncode != 0 and _want in _r.stderr and "usage:" not in _r.stderr)
_r = _run("budget.py", "--cash", "3억", "--income", "9천", "--price", "6억", "--rate", "4")
check("R18 budget 9천·6억 계산", '"price": 60000' in _r.stdout and _r.returncode == 0)
import rates as _rs
with _tf.TemporaryDirectory() as _h:
    _oc = _rs.CACHE_DIR; _rs.CACHE_DIR = pathlib.Path(_h)
    (_rs.CACHE_DIR / "rates.json").write_text("{bad")
    _ou = _rs.urllib.request.urlopen
    try:
        _rs.urllib.request.urlopen = lambda *a, **k: _R('{"RESULT":{"CODE":"INFO-100","MESSAGE":"인증키가 유효하지 않습니다."}}')
        try: _rs.get_rates(); check("R18 ECOS 키 오류 안내", False)
        except _rs.RatesError as e: check("R18 ECOS 키 오류 안내(깨진 캐시 무시)", "ECOS_KEY" in str(e))
        def _down(*a, **k): raise _ue.URLError("down")
        _rs.urllib.request.urlopen = _down
        try: _rs.get_rates(); check("R18 ECOS 접속 실패 안내", False)
        except _rs.RatesError as e: check("R18 ECOS 접속 실패 안내", "접속하지 못했어요" in str(e))
    finally: _rs.urllib.request.urlopen = _ou; _rs.CACHE_DIR = _oc
_oc = _an.collect; _an.collect = lambda *a, **k: []
_ol = _an.locate_complex; _an.locate_complex = lambda *a, **k: ("47940", "경상북도 울릉군")
try: check("R18 analyze 지역 거래 0건 안내", "한 건도 없어요" in _an.analyze("울릉군", "아파트", months=3)["error"])
finally: _an.collect, _an.locate_complex = _oc, _ol

# R19: 페르소나(갈아타기 대출·갭투자) - 지역별 조건 구분, 갭투자 첫 질문은 보유 주택 수, 답장에 HTML 태그 금지
check("R19 SKILL 갭투자 규칙", "갭투자(전세 끼고 매수)" in skill and "지금 집이 있는지" in skill)
_sit = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R19 갈아타기 조건은 수도권·규제지역만(situations)", "지방 비규제는 해당 없다" in _sit)
check("R19 SKILL 답장 HTML 태그 금지", "HTML 태그를 쓰지 않는다" in skill)
check("R19 용어 갭투자·중과", all(w in _gt for w in ("소유권 이전 조건부 전세대출", "매매가 - 전세가", "2주택이 되면 8%")))

# R20 코드 품질: 날짜 도우미·빈 페이지 멈춤·기준 파일·연한 단계·평 환산
_dd = {"dealYear": "2026", "dealMonth": "3", "dealDay": "7", "ym": "202603"}
check("R20 거래 날짜 도우미", _rt.deal_ym(_dd) == "2026.03" and _rt.deal_date(_dd) == "2026.03.07" and _rt.deal_order(_dd) == ("202603", 7))
_calls = []
def _fake_page(url, params, cache_days=None, check=None):
    _calls.append(params["pageNo"])
    items = {"item": [{"aptNm": "가"}]} if params["pageNo"] == 1 else ""
    return {"response": {"header": {}, "body": {"items": items, "totalCount": 5}}}
_orig_cj = _rt.call_json; _rt.call_json = _fake_page
try: _got = _rt.fetch("trade", "11440", "202601")
finally: _rt.call_json = _orig_cj
check("R20 빈 페이지면 멈춤(무한 호출 없음)", len(_got) == 1 and _calls == [1, 2])
_orig_st = _wt.STATE
with _tf.TemporaryDirectory() as _td:
    _wt.STATE = pathlib.Path(_td) / "s.json"; _wt.STATE.write_text("{깨짐")
    _ok_broken = _wt.load_state() == {}
    _wt.save_state({_wt.state_key({"area": "마포구", "apt": "가", "size": 84.0}): ["k"]})
    _ok_round = _wt.load_state() == {"마포구|가|84.0": ["k"]}
_wt.STATE = _orig_st
check("R20 watch 기준 파일 깨져도 빈 기준·저장 왕복", _ok_broken and _ok_round)
check("R20 연한 단계", [_an.age_stage(_y - n) for n in (31, 30, 25, 24, 0)] == ["due", "due", "near", None, None] and _an.age_stage(None) is None)
check("R20 34평 ↔ 전용 84㎡", 84 <= parse_area("34평") <= 85 and round(84.5 / _an.PYEONG_M2 * _an.SUPPLY_PER_EXCLUSIVE) == 34)
check("R20 find 예산 거르기는 한 번 스캔", "any_price" not in (pathlib.Path(_fd.__file__).read_text()))

# R21 새 기능: doctor.py 설치 점검 (네트워크 없이)
import doctor as _dr
check("R21 키 실수 잡기", _dr.key_problems("") and _dr.key_problems('"' + "a" * 60 + '"') and _dr.key_problems("a" * 30 + " " + "b" * 30)
      and _dr.key_problems("a" * 60 + "\n" + "b" * 60) and _dr.key_problems("abc") and _dr.key_problems("a" * 64) == [])
with _tf.TemporaryDirectory() as _h:
    _r = _run_nokey("doctor.py", "--offline", home=_h)
    check("R21 doctor 키 없음 → 안 됨·종료코드 1", _r.returncode == 1 and "인증키 파일이 없어요" in _r.stdout and "Traceback" not in _r.stderr)
    (pathlib.Path(_h) / ".config" / "k-realestate").mkdir(parents=True)
    (pathlib.Path(_h) / ".claude" / "skills" / "k-realestate").mkdir(parents=True)   # R124 스킬 위치 점검 통과용
    (pathlib.Path(_h) / ".claude" / "skills" / "k-realestate" / "SKILL.md").write_text("x")
    (pathlib.Path(_h) / ".config" / "k-realestate" / "data_go_kr.key").write_text("'" + "a" * 60 + "'\n")
    _r = _run_nokey("doctor.py", "--offline", home=_h)
    check("R21 doctor 키 따옴표 안내", _r.returncode == 1 and "따옴표" in _r.stdout)
    (pathlib.Path(_h) / ".config" / "k-realestate" / "data_go_kr.key").write_text("a" * 64 + "\n")
    _r = _run_nokey("doctor.py", "--offline", home=_h)
    check("R21 doctor 오프라인 통과", _r.returncode == 0 and "다 됐어요" in _r.stdout)
check("R21 doctor 모르는 옵션 → 사용법", "사용법" in _run("doctor.py", "--x").stderr)
_cm.urllib.request.urlopen = _deny
try: check("R21 doctor 403 → 활용신청 안내 짧게", _dr.try_api(_dr.api_checks()[2][2], {}) == _dr.DENIED)
finally: _cm.urllib.request.urlopen = _orig
check("R21 doctor API 이름 전부 있음", all(n in _cm.API_NAMES for _, n, _, _ in _dr.api_checks()))
check("R21 README·SKILL에 doctor 안내", "python3 doctor.py" in _readme and "doctor.py" in skill)

# R22: SKILL.md 다듬기 - 설명 길이·상황별 규칙 분리·범위 밖 안내
_desc = re.search(r"^description: (.*)$", skill, re.M).group(1)
check("R22 SKILL description 1024자 이하", len(_desc) <= 1024)
check("R22 SKILL 트리거 갭투자·재건축·빌라·키 오류", all(w in _desc for w in ("갭투자", "재건축", "빌라", "키 넣었는데")))
check("R370 SKILL 산 뒤 하자 트리거·경로", "누수" in _desc and "산 뒤 누수(「하자담보책임」)" in skill and "공용배관" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8") and "마감 날짜를 계산해 붙이지 않는다" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))
check("R22 SKILL이 situations.md로 보냄", "situations.md`를 먼저 읽고" in skill)
check("R22 situations 범위 밖(빌라·영어·외국인·예측)", all(w in _sit for w in ("빌라·오피스텔", "영어", "외국인", "예측하지 않는다")))
check("R22 situations 원칙 번호 실제 존재", all(f"**{n}." in (_root / "rules" / "principles.md").read_text() for n in map(int, re.findall(r"principles\.md` (\d+)번", _sit))))
check("R22 동네 흐름 규칙은 단지 진단 단계에", skill.index("동네가 「빠졌다·올랐다」") > skill.index("3. **단지 진단**"))
check("R22 SKILL API 개수 README와 일치", "필수 4개" in skill and _readme.count("| 필수 |") == 4)

# R23: 스크립트 정확성 - 아주 비싼 집 중개보수, 짧은 기간 거래량, 없는 평형 안내, 리포트 거래 수 빈값
check("R23 표 밖 가격도 중개보수(0.7%+부가세)", budget.brokerage_fee(20000000) == round(20000000 * 0.007 * 1.1))
check("R23 소득이 아주 커도 최대가 계산", budget.max_price(ns(cash=1, income=99999999, region="")) >= 0)
check("R23 중개보수 구간 경계 9억=0.5%", budget.brokerage_fee(90000) == round(90000 * 0.005 * 1.1))
import analyze as _an
from rt import months_back as _mb
check("R23 3개월만 모으면 6개월 거래 수 모름", _an.volume_block([], _mb(3))["last6m"] is None and _an.region_block([], _mb(3))["trades_last6m"] is None)
check("R23 6개월 이상이면 거래 수 0건", _an.volume_block([], _mb(6))["last6m"] == 0)
_ar = [{"excluUseAr": "84.9"}] * 3 + [{"excluUseAr": "59.9"}]
check("R23 없는 평형은 가까운 평형(안내용 거리 >5)", _an.pick_area(_ar, 120)[0] == 84)
check("R23 SKILL에 area_note 안내", "area_note" in skill)
_spec23 = _j.loads(_j.dumps(_spec)); _spec23["candidates"][0]["analysis"]["volume"] = {"last6m": None, "prev6m": None, "change_pct": None}
_h = render(_spec23)
check("R23 리포트 거래 수 모르면 None건 대신 -", "None" not in _h and "<b>-</b>" in _h)

# R24 대출·세금 최신성: 생애최초 감면 안내·은행 위험가중치 안내(금융위 2026-12-10)
_r = budget.report(ns(cash=20000, income=8000, region="", first=True, price=50000))
check("R24 생애최초 12억 이하면 감면 안내(300만 언급)", "300만" in _r.get("acq_relief_note", ""))
check("R24·R108 12억 넘으면 감면 없다는 안내만", "감면은 계산에 안 넣었어요" in budget.report(ns(cash=10000, income=15000, region="41135", first=True, price=140000)).get("acq_relief_note", ""))
check("R24 LTV 80%면 bank_note", "60%" in (_r.get("bank_note") or ""))
check("R24 낮은 LTV·DSR이면 bank_note 없음", "bank_note" not in budget.report(ns(cash=30000, income=20000, region="41135", price=110000)))
_rw = lambda price, borrow, **k: budget.risk_weight_note(price, borrow, ns(**k))
check("R24 4억 넘고 DSR 35% 넘으면 안내", "4억" in (_rw(200000, 45000, income=7000) or "") and _rw(200000, 45000, income=99999) is None)
check("R24 15억 초과는 LTV 40% 기준", "15억" in (_rw(160000, 70000, income=99999) or "") and _rw(160000, 60000, income=99999) is None)
check("R24 loan_rules 메모·용어집 감면 300만 일치", "300만원" in budget.R["acq_relief_note"] and "300만 원까지" in _gt)

# R25 스크립트 정확성: 평형은 소수점 버림(84.97→84), 청약 주소는 낱말 앞부분, 지역 오타 추천, 원 단위 금액 거절, 여러 구 이름
from rt import area_type as _at, resolve_sgg as _rs25, AmbiguousRegion as _AR25
check("R25 평형 버림 84.97·84.67→84, 74.71→74", [_at({"excluUseAr": x}) for x in ("84.97", "84.67", "74.71", "60.0")] == [84, 84, 74, 60])
_ar25 = [{"excluUseAr": "84.97"}] * 2 + [{"excluUseAr": "84.67"}] * 2 + [{"excluUseAr": "59.9"}] * 3
check("R25 84A·84B 한 평형으로 묶음", _an.pick_area(_ar25, 84)[0] == 84 and dict(_an.pick_area(_ar25, 84)[1])[84] == [{"excluUseAr": "84.97"}] * 2 + [{"excluUseAr": "84.67"}] * 2)
check("R25 청약 '대구'가 해운대구에 안 걸림", not addr_match("대구", "부산광역시 해운대구 반여동 668-1번지 일원")
      and addr_match("대구", "대구광역시 중구 동인동1가") and addr_match("해운대", "부산광역시 해운대구 반여동") and addr_match("서울시", "서울특별시 강남구"))
try: _rs25("강낭구"); _e25 = ""
except _AR25 as e: _e25 = str(e)
check("R25 지역 오타 → 강남구 먼저 추천(자동으로 바꾸지 않음)", "혹시 서울특별시 강남구" in _e25)
try: _rs25("없는구역xyz"); _e25 = ""
except _AR25 as e: _e25 = str(e)
check("R25 추천 없으면 기본 안내", "못 찾았어요" in _e25 and "혹시" not in _e25)
for _won in ("300000000", "80000000"):
    try: _cm.man(_won); check(f"R25 원 단위 {_won} 거절", False)
    except Exception as e: check(f"R25 원 단위 {_won} 거절", "원 단위" in str(e) and "억" in str(e))
check("R25 큰 만원 금액(999억)은 받음", _cm.man("999억") == 9990000)
check("R25 여러 구 이름은 공통 앞부분", budget.resolve_region("창원")[1].startswith("경상남도 창원시 (") and budget.resolve_region("인천 서구")[1] == "인천광역시 서해구·검단구")

# R26 대화 품질: 인구감소지역 없는 시·도(서울·제주 등)엔 300만 안내 빼기, 초급 덧붙임 2줄·손계산 비율 금지, 상황 기본값
_rs = budget.report(ns(cash=30000, income=10000, region="11110", first=True, price=70000))
check("R26 서울은 인구감소지역 300만 안내 없음", "acq_relief_note" in _rs and "300만" not in _rs["acq_relief_note"])
check("R26 제주도 300만 안내 없음", "300만" not in budget.report(ns(cash=15000, income=6000, region="50110", first=True, price=48600)).get("acq_relief_note", "x300만"))
check("R26 강화군은 300만 안내 유지", "300만" in budget.report(ns(cash=30000, income=6000, region="28710", first=True, price=30000)).get("acq_relief_note", ""))
check("R26 SKILL 초급 덧붙임 2줄·손계산 비율 금지", "합쳐 2줄까지" in skill and "손계산도 붙이지 않는다" in skill and "연 상환액÷소득" in skill)
check("R26 SKILL 상황 모르면 생애최초 기준", "모르면 `--first`로 계산" in skill)
# R115: 넓은 지역 예산(「서울은 불가능이지?」) - 구 고르지 않기·생애최초 아니면 한 줄·숫자 없으면 면책 안 붙임
_sit115 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R115 SKILL 넓은 지역은 situations로", "「넓은 지역 예산」" in skill and "## 넓은 지역 예산" in _sit115)
check("R115 서울은 --region 서울 그대로·생애최초 아니면 한 줄", "사용자가 말한 그대로" in _sit115 and "아니면 ○억까지예요" in _sit115)
check("R115 재건축 첫 답장 「사도 되지만」 금지", "「사도 되지만」으로 시작하지 않는다" in _sit115)
check("R115 숫자 없는 답장엔 면책 안 붙임", "숫자 없는 답장엔 안 붙이고" in skill and "「약」「안팎」도 X" in skill)
import budget as _b115
check("R115 budget 「서울」 넓은 지역 그대로 계산", "25곳, 대출 규칙 같음" in _b115.resolve_region("서울")[1])

# R28 README·설치 경험: --help 한국어, rates 사용법, doctor 금리 연월, README 명령·출력 예시가 코드와 같음
for _sc in ("budget.py", "find.py"):
    _r = _run(_sc, "--help")
    check(f"R28 {_sc} --help 한국어", _r.returncode == 0 and "사용법: python3 " + _sc in _r.stdout and "옵션:" in _r.stdout
          and "usage:" not in _r.stdout and "show this help" not in _r.stdout and "예: python3 " + _sc in _r.stdout)
_r = _run("budget.py", "--cash", "x", "--income", "1")
check("R28 help 바꾼 뒤에도 오류는 한 줄", _r.returncode == 2 and "금액을 못 읽었어요" in _r.stderr and "usage" not in _r.stderr)
check("R28 rates --help → 사용법(호출 안 함)", "사용법: python3 rates.py" in _run("rates.py", "--help").stdout)
import rates as _rts28, doctor as _dc28
_gr28 = _rts28.get_rates
_rts28.get_rates = lambda: {"mortgage": {"value": 4.2, "month": "202609"}}
try:
    _o28 = io.StringIO()
    with contextlib.redirect_stdout(_o28): _dc28.rates_line()
finally: _rts28.get_rates = _gr28
check("R28 doctor 금리 연월 사람 말로", "2026년 9월 신규 대출 기준" in _o28.getvalue())
_b28 = budget.report(ns(cash=30000, income=9000, region="11380", first=True))
check("R28 README 확인 예시 출력 순서 = budget 실제 키 순서", list(_b28)[:2] == ["as_of_rules", "max_price"] and '{ "as_of_rules": "' in _readme)
check("R28 README --help·--months·--offline·rt 원자료·ZIP 업데이트 안내", all(t in _readme for t in
      ("--help", "--months 60", "doctor.py --offline", "python3 rt.py 은평구 역촌센트레빌", "ZIP으로 받았다면", "SyntaxError")))

# R30 에러·예외: 모르는 옵션 거절, report 깨진/손댄 spec·저장 실패, doctor·watch 인터넷 끊김
_r = _run("analyze.py", "마포구", "래미안", "--area", "84")
check("R30 analyze 모르는 옵션 거절", _r.returncode != 0 and "모르는 옵션이에요: --area" in _r.stderr and "Traceback" not in _r.stderr)
_r = _run("analyze.py", "--help"); check("R30 analyze --help → 사용법", "사용법" in _r.stdout)
_r = _run("subscription.py", "마포", "--month", "3")
check("R30 subscription --month 오타 거절", _r.returncode != 0 and "쓸 수 있는 옵션: --months" in _r.stderr)
with _tf.TemporaryDirectory() as _d:
    _dp = pathlib.Path(_d); _ex = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
    (_dp / "b.json").write_text("{bad")
    _r = _run("report.py", str(_dp / "b.json"), str(_dp / "o.html"))
    check("R30 report 깨진 JSON → 한국어 위치 안내", "글자 근처" in _r.stderr and "Expecting" not in _r.stderr)
    (_dp / "s.json").write_text(_j.dumps({"title": "t", "date": "d", "candidates": "x"}))
    _r = _run("report.py", str(_dp / "s.json"), str(_dp / "o.html")); check("R30 report candidates가 목록 아님", "후보 목록" in _r.stderr)
    _m = _j.loads(_j.dumps(_ex)); del _m["candidates"][0]["analysis"]["price"]["recent_median"]
    (_dp / "m.json").write_text(_j.dumps(_m, ensure_ascii=False))
    _r = _run("report.py", str(_dp / "m.json"), str(_dp / "o.html"))
    check("R30 report 손댄 analysis → 한 줄", "통째로" in _r.stderr and "Traceback" not in _r.stderr)
    (_dp / "f").write_text("x")
    _r = _run("report.py", str(_root / "templates" / "spec_example.json"), str(_dp / "f" / "o.html"))
    check("R30 report 저장 실패 → 한 줄", "저장하지 못했어요" in _r.stderr and "Traceback" not in _r.stderr)
import doctor as _dr, rates as _rts
_NET = "공공데이터포털에 접속하지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요"
_orig = (_dr.try_api, _rts.get_rates, _dr.local_checks)
def _nor(): raise _rts.RatesError("한국은행에 접속하지 못했어요")
_dr.try_api, _rts.get_rates = (lambda u, p: _NET), _nor
_dr.local_checks = lambda: [(True, "파이썬"), (True, "인증키"), (True, "sgg"), (True, "캐시")]
_o = io.StringIO()
with contextlib.redirect_stdout(_o): _rc = _dr.main([])
_dr.try_api, _rts.get_rates, _dr.local_checks = _orig
check("R30 doctor 인터넷 끊김 → 나머지 API 안내·활용신청 안내 안 함",
      _rc == 1 and f"나머지 {len(_dr.api_checks()) - 1}개 API" in _o.getvalue() and "활용신청 직후" not in _o.getvalue())
import runpy, rt as _rtm, os as _os2
with _tf.TemporaryDirectory() as _h:
    (pathlib.Path(_h) / ".config" / "k-realestate").mkdir(parents=True)
    (pathlib.Path(_h) / ".config" / "k-realestate" / "watch.json").write_text(
        _j.dumps([{"area": "마포구", "apt": "가", "size": 84}, {"area": "송파구", "apt": "나", "size": 84}], ensure_ascii=False))
    def _down(*a, **k): raise SystemExit(_NET)
    _oc, _oh, _oa = _rtm.collect, _os2.environ.get("HOME"), sys.argv
    _rtm.collect, _os2.environ["HOME"], sys.argv = _down, _h, ["watch.py"]
    _o, _code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(_o): runpy.run_path(str(_scripts / "watch.py"), run_name="__main__")
    except SystemExit as e: _code = e.code
    finally: _rtm.collect, _os2.environ["HOME"], sys.argv = _oc, _oh, _oa
    check("R30 watch 인터넷 끊김 → [중단] 한 줄·종료코드 1", _code == 1 and "[중단] 확인하지 못한 단지: 가, 나" in _o.getvalue())

# R31: 대화 품질 - 숫자 되짚기 단위, 가족 의견 갈림, 금리 예측
check("R31 받은 숫자 되짚을 때 단위까지(SKILL)", "단위까지 쓴다" in skill)
check("R31 가족 의견 갈림은 편들지 않음(situations)", "어느 쪽이 맞다고 하지 않는다" in _sit and "가족 의견" in skill)
check("R31 금리 예측 안 함·rates.py·--rate(situations)", "금리 예측" in _sit and "rates.py" in _sit and "budget.py --rate" in _sit)
check("R31 트리거에 기다려야/금리/남편", all(w in skill.split("---")[1] for w in ("기다려야 돼?", "금리 내려가면", "집 사자는데")))

# R32: 코드 품질 - 파일 인코딩 명시, 공통 도우미, 중복 주소 제거
_noenc = []
for _f in sorted(_scripts.glob("*.py")):
    for _n in _ast.walk(_ast.parse(_f.read_text(encoding="utf-8"))):
        if (isinstance(_n, _ast.Call) and isinstance(_n.func, _ast.Attribute) and _n.func.attr in ("read_text", "write_text")
                and not any(k.arg == "encoding" for k in _n.keywords)):
            _noenc.append(f"{_f.name}:{_n.lineno}")
check("R32 read_text/write_text 인코딩 명시(윈도우 cp949 깨짐 방지) " + ",".join(_noenc), not _noenc)
check("R32 positionals: 값 옵션 뒤 값은 빼고 나머지",
      _cm.positionals(["마포", "--months", "24", "래미안", "--dong", "아현동", "84"], ("--dong", "--months")) == ["마포", "래미안", "84"])
_rows32 = [{"ym": "202601", "dealAmount": "10,000", "dealingGbn": "중개거래"}, {"ym": "202601", "dealAmount": "12,000", "dealingGbn": "중개거래"},
           {"ym": "202601", "dealAmount": "1,000", "dealingGbn": "직거래"}, {"ym": "202603", "dealAmount": "13,000", "dealingGbn": ""}]
check("R32 monthly_series 월별 중개 중위·거래 수·빈 달 None",
      _an.monthly_series(_rows32, ["202603", "202602", "202601"]) ==
      [{"ym": "202601", "median": 11000, "n": 2}, {"ym": "202602", "median": None, "n": 0}, {"ym": "202603", "median": 13000, "n": 1}])
check("R32 broker_rows·deal_price", [_rtm.deal_price(r) for r in _rtm.broker_rows(_rows32)] == [10000, 12000, 13000])
check("R32 doctor 주소 = 실제 스크립트 주소", {u for _, _, u, _ in _dr.api_checks()} == set(_rtm.EP.values()) | {__import__("subscription").DETAIL, __import__("subscription").CMPET})
check("R32 budget same_rules", budget.same_rules([("11110", "a"), ("11140", "b")]) and not budget.same_rules([("11110", "a"), ("26110", "b")]))

# R33 새 기능: 토지임대부 아파트 표시 (find·analyze·리포트)
import copy as _cp
check("R33 토지임대부 판단", _rtm.is_land_lease({"landLeaseholdGbn": "Y", "aptNm": "가"}) and _rtm.is_land_lease({"aptNm": "강남브리즈힐(토지임대부아파트)"})
      and not _rtm.is_land_lease({"landLeaseholdGbn": "N", "aptNm": "래미안"}) and not _rtm.is_land_lease({}))
_ll = [{"aptNm": "가", "umdNm": "세곡동", "excluUseAr": "84.9", "dealAmount": "130,000", "dealYear": "2026", "dealMonth": "9", "dealDay": "1",
        "buildYear": "2014", "dealingGbn": "중개거래", "landLeaseholdGbn": "Y"},
       {"aptNm": "나", "umdNm": "세곡동", "excluUseAr": "84.9", "dealAmount": "150,000", "dealYear": "2026", "dealMonth": "9", "dealDay": "2",
        "buildYear": "2014", "dealingGbn": "중개거래", "landLeaseholdGbn": "N"}]
_orig_col = _fd.collect; _fd.collect = lambda *a, **k: _ll
try: _scan = {x["apt"]: x for x in _fd.scan("11680", "강남구", 84)}
finally: _fd.collect = _orig_col
check("R33 find land_lease는 해당 단지에만", "land_lease" in _scan["가"] and "land_lease" not in _scan["나"])
_s33 = _cp.deepcopy(_spec); _s33["candidates"][0]["analysis"]["land_lease"] = _rtm.LAND_LEASE_NOTE
check("R33 리포트 토지임대부 안내", "토지임대료" in render(_s33) and "토지임대료" not in render(_spec))
check("R33 SKILL·README·용어에 land_lease", all("land_lease" in (_root / f).read_text(encoding="utf-8") for f in ("SKILL.md", "rules/glossary.md"))
      and "land_lease" in (_root.parent / "README.md").read_text(encoding="utf-8"))

_ms33 = _rt.months_back(6)
_rent33 = [{"aptNm": "강남브리즈힐", "aptSeq": "11680-4341", "umdNm": "자곡동", "excluUseAr": "84.29", "deposit": "80,000", "monthlyRent": "0", "ym": _ms33[0]},
           {"aptNm": "다른단지", "aptSeq": "11680-9999", "umdNm": "자곡동", "excluUseAr": "84.29", "deposit": "50,000", "monthlyRent": "0", "ym": _ms33[0]}]
_j33 = _an.jeonse_block(_rent33, ["강남브리즈힐(토지임대부아파트)"], _rt.area_type(_rent33[0]), 130000, _ms33, "자곡동", {"11680-4341"})
check("R33 전세는 이름 달라도 단지번호로 맞춤", _j33["n"] == 1 and _j33["jeonse_median"] == 80000)
_s33b = _cp.deepcopy(_spec); _s33b["candidates"][0]["analysis"]["jeonse"] = {"jeonse_median": None, "n": 0, "ratio_pct": None}
check("R33 전세 0건 문구", "최근 6개월 전세 거래 없음" in render(_s33b) and "전세 - · 0건" not in render(_s33b))

# R34: SKILL.md 다듬기 - 대출 비율은 loan_rules가 정본, 설치 경로 무관, rates·--months 안내, 트리거
check("R34 SKILL에 생애최초 LTV 숫자 박제 없음", "70%(한도 6억)" not in skill and "ltv_note" in skill
      and "ltv_note" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
check("R34 SKILL 흐름에 rates.py·analyze --months", "python3 rates.py" in skill and "[--months 36]" in skill)
check("R34 SKILL analyze --months가 코드에 있음", "--months" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "scripts" / "analyze.py").read_text(encoding="utf-8"))
check("R34 SKILL 트리거 영끌·주담대·집값 떨어질까", all(w in skill.split("---")[1] for w in ("영끌", "주담대", "집값 떨어질까")))
check("R34 SKILL description 1024자 안", len(skill.split("description:")[1].split("\n")[0].strip()) <= 1024)
check("R34 SKILL 스크립트 경로는 스킬 폴더 기준", "이 스킬 폴더의 `scripts`" in skill and "크롬으로 띄우기" not in skill)

# R35: 스크립트 정확성 - 정수 금액, 짧은 기간 yoy 비움, 특이 거래, 여러 지역 번갈아, 같은 주택형 합산
check("R35 거래금액은 정수", _rt.deal_price({"dealAmount": "84,000"}) == 84000 and isinstance(_rt.deal_price({"dealAmount": "84,000"}), int))
check("R35 budget price 정수", isinstance(budget.report(ns(price=90000.0))["price"], int))
_ms35 = _rt.months_back(12)
def _d35(i, amt, gbn="중개거래"):
    y, m = int(_ms35[i][:4]), int(_ms35[i][4:])
    return {"dealYear": y, "dealMonth": m, "dealDay": 10, "dealAmount": f"{amt:,}", "ym": _ms35[i], "floor": 5, "dealingGbn": gbn, "excluUseAr": "84.9"}
_rows35 = [_d35(0, 62750), _d35(1, 87000), _d35(2, 88000), _d35(3, 86000), _d35(11, 80000), _d35(10, 79000)]
_pb35 = _an.price_block(_rows35, _ms35)
check("R35 12개월이면 yoy 비움(8~11개월 전과 비교 안 함)", _pb35["yoy_pct"] is None and _pb35["year_ago_median"] is None
      and _an.region_block(_rows35, _ms35)["yoy_pct"] is None)
check("R35 15개월이면 yoy 나옴", _an.price_block(_rows35, _rt.months_back(15))["yoy_pct"] is not None)
check("R35 시세와 20% 넘게 다른 중개거래는 unusual", [d.get("unusual", False) for d in _pb35["last_deals"][:2]] == [True, False])
check("R35 직거래는 unusual 안 붙임", "unusual" not in _an.price_block([_d35(0, 50000, "직거래")] + _rows35[1:], _ms35)["last_deals"][0])
check("R35 감시 특이(20% 넘게 쌈)", tag_of(r(60000), 95000, 90000) == "특이" and tag_of(r(80000), 95000, 90000) == "급매")
_s35 = _cp.deepcopy(_spec); _s35["candidates"][0]["analysis"]["price"]["last_deals"] = _pb35["last_deals"]
check("R35 리포트 특이 거래 표시", "<td>특이</td>" in render(_s35) and "20% 넘게" in render(_s35))
check("R35 find 지역 번갈아", _fd.interleave([["a1", "a2", "a3"], ["b1"]]) == ["a1", "b1", "a2", "a3"])
_ty35 = lambda ty, req, sup: {"HOUSE_TY": ty, "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": "01", "SUPLY_HSHLDCO": sup, "REQ_CNT": str(req)}
check("R35 청약 짧은 이름 겹치면 신청·공급 둘 다 합산", rank1_rates([_ty35("084.9800A", 100, 10), _ty35("084.1200A", 20, 30)]) == {"84A": 3.0})
check("R35 청약 같은 줄 두 번이면 한 번만", rank1_rates([_ty35("084.9800A", 100, 10)] * 2) == {"84A": 10.0})
check("R35 문서에 특이 거래", "unusual" in skill and "특이" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
      and "특이 거래" in (_root.parent / "README.md").read_text(encoding="utf-8"))

# R36 대출·세금 최신성: 생애최초 감면 기한·국적 조건이 loan_rules·용어집·스크립트 안내에 같이 있고, 토허 메모가 '지자체에 묻는 중'(낡은 상태)이 아님
_r36 = budget.report(ns(cash=30000, income=7000, region="11440", first=True, price=90000))
check("R36 감면 안내에 2028년 말·국적", "2028년 말" in _r36.get("acq_relief_note", "") and "국적" in _r36["acq_relief_note"])
check("R36 loan_rules·용어집 감면 기한 일치", "2028-12-31" in budget.R["acq_relief_note"] and "2028-12-31" in _gt)
check("R36 토허 메모 최신(12월 결정 방침)", "지자체에 묻는 중" not in budget.R["land_permit_note"] and "12월 안에" in budget.R["land_permit_note"])
check("R36 외국인 안내에 감면 국적 조건", "국적" in (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("외국인")[1][:300])

# R37 스크립트 정확성: 지역 흐름은 같은 단지끼리 비교(구성 효과로 부호 뒤집힘 방지), 금액 중위 정수, 코드 입력, 오타 짐작, 입주 연월
_ms37 = _rt.months_back(15)
def _d37(apt, i, amt, area="84.9"):
    y, m = int(_ms37[i][:4]), int(_ms37[i][4:])
    return {"aptNm": apt, "umdNm": "가동", "dealYear": y, "dealMonth": m, "dealDay": 10, "dealAmount": f"{amt:,}",
            "ym": _ms37[i], "floor": 5, "dealingGbn": "중개거래", "excluUseAr": area}
# 1년 전엔 비싼 신축(A)이 많이 팔렸고 지금은 싼 구축(B~F)만 팔림: ㎡당 중간값은 떨어져 보이지만 단지마다는 10% 올랐다
_rows37 = [_d37("A", 12, 200000)] * 9 + [_d37("A", 1, 220000)]
for _n in "BCDEF": _rows37 += [_d37(_n, 12, 50000), _d37(_n, 1, 55000), _d37(_n, 2, 55000)]
_rg37 = _an.region_block(_rows37, _ms37)
check("R37 지역 흐름은 같은 단지끼리(구성 바뀌어도 +10%)", _rg37["yoy_pct"] == 10.0 and _rg37["complexes"] == 6)
check("R37 비교 단지 5곳 미만이면 지역 흐름 비움", _an.region_block(_rows37[:13], _ms37)["yoy_pct"] is None)
_pb37 = _an.price_block([_d37("A", 1, 70000), _d37("A", 2, 69500), _d37("A", 12, 69000), _d37("A", 12, 70500)], _ms37)
check("R37 금액 중위는 정수(69750.0 아님)", type(_pb37["year_ago_median"]) is int and _pb37["year_ago_median"] == 69750)
check("R37 시군구 코드로 지역 찾기", region("11380") == ["서울특별시 은평구"] and region("11381") == ("모호", [])
      and len(region("41130")) == 3)
check("R37 구 없이 오타도 짐작", "서울특별시 강남구" in _rt.suggest_sgg("강낭"))
import subscription as _sb
check("R37 입주 연월 2030-05", _sb.ym_dash("203005") == "2030-05" and _sb.ym_dash("") is None)
check("R37 문서 지역 흐름 설명 갱신", "㎡당" not in (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("## 동네 흐름")[1][:600]
      and "region_trend.yoy_pct" in skill)

# R38: 대화 품질 - 덧붙임 우선순위(bank_note 먼저), max_price 남는 현금 손계산 금지, 동네 모르면 find 안 돌림
_fu38 = skill.split("초급 첫 답장")[1][:400]
check("R38 덧붙임 순서 bank_note가 토허보다 먼저", _fu38.index("bank_note") < _fu38.index("토허"))
check("R38 max_price 남는 현금 손계산 금지", "○만 원 남아요" in skill and "남는 현금 없음" in skill)
check("R38 동네 모르면 첫 답장 find 안 돌림", "첫 답장 find X" in skill and "기억으로 「싼 구」" in _sit115)

# R39 결정 리포트 디자인: 같은 눈금 세로 값·최고/최저 달·합산 꼬리 작게·인쇄 쪽 나눔
check("R39 같은 눈금이면 세로 끝값 표시", _html.count('class="yt"') == 2 and "spark scaled" in _html and 'class="yt"' not in _h1)
check("R39 최고·최저 달 연월", "26억 1,000만(2026.08)" in _html and "16억 2,500만(2024.02)" in _html)
check("R39 합산 꼬리는 작은 글씨로 분리", '<span class="merged">(4개 단지 합산)</span>' in _html)
_css39 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
check("R39 인쇄 시 원칙 줄·그래프 안 잘림", ".checks li,.spark" in _css39 and "repeat(5,1fr)" in _css39)

# R40 README·설치 경험: --help가 실제 작업(API 호출·파일 덮어쓰기)을 돌리지 않음, 오프라인 doctor는 「다 됐어요」로 끝내지 않음
_r = _run("build_sgg.py", "--help"); check("R40 build_sgg --help → 사용법만", _r.returncode == 0 and "사용법" in _r.stdout and "저장" not in _r.stdout)
_r = _sp.run([sys.executable, "tests/run50.py", "--help"], cwd=_scripts.parent.parent, capture_output=True, text=True)
check("R40 run50 --help → 사용법만", _r.returncode == 0 and _r.stdout.startswith("사용법") and "시나리오" not in _r.stdout)
with _tf.TemporaryDirectory() as _h:
    (pathlib.Path(_h) / ".config" / "k-realestate").mkdir(parents=True)
    (pathlib.Path(_h) / ".config" / "k-realestate" / "data_go_kr.key").write_text("a" * 40 + "%2B%3D%3D\n")
    (pathlib.Path(_h) / ".claude" / "skills" / "k-realestate").mkdir(parents=True)
    (pathlib.Path(_h) / ".claude" / "skills" / "k-realestate" / "SKILL.md").write_text("x")
    _r = _run_nokey("doctor.py", "--offline", home=_h)
    check("R40 doctor --offline 마지막 줄은 API 확인 안내", _r.returncode == 0 and _r.stdout.strip().splitlines()[-1].startswith("여기까지는 다 됐어요") and "Claude Code를 새로 열고" not in _r.stdout)
_readme40 = (_scripts.parent.parent / "README.md").read_text(encoding="utf-8")
check("R40 README 지우기 안내", "### 지우기" in _readme40 and "rm -rf ~/.claude/skills/k-realestate" in _readme40)

# R41 용어·원칙: 계약 전 서류·세입자·금리 종류 용어, 토허 시행일
_gl41 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_ct41 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_pr41 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R41 용어 건축물대장·갱신요구권·주기형", all(f"**{w}" in _gl41 for w in ("건축물대장", "계약갱신요구권", "변동금리 / 고정금리 / 주기형")))
check("R41 타임라인 세입자 확인이 용어를 가리킴", "「계약갱신요구권」" in _ct41 and "가처분" in _gl41)
check("R41 토허 시행일 10-20", "2025-10-20부터" in _pr41 and "2025-10-15 서울 전역" not in _pr41)

# R42 에러·예외: 전월세만 실패해도 매매 진단은 살림, 관심 목록 모양 깨짐, 빈 후보 리포트, 평 단위 --size, 갈아타기 빚 초과 문구
_ym42 = _rt.months_back(1)[0]
_tr42 = [{"aptNm": "가", "umdNm": "동", "excluUseAr": "84.9", "dealYear": _ym42[:4], "dealMonth": _ym42[4:], "dealDay": str(d), "floor": "5",
          "dealAmount": "100,000", "dealingGbn": "중개거래", "cdealType": " ", "buildYear": "2010", "ym": _ym42} for d in (1, 2, 3)]
def _col42(kind, *a, **k):
    if kind == "rent": raise SystemExit("공공데이터포털이 인증키를 받아주지 않았어요")
    return _tr42
_oc, _ol = _an.collect, _an.locate_complex
_an.collect, _an.locate_complex = _col42, (lambda *a, **k: ("11440", "서울특별시 마포구"))
try:
    _a42 = _an.analyze("마포구", "가", 84, months=3)
    check("R42 전월세 실패해도 매매 진단", _a42.get("apt") == "가" and _a42["price"]["recent_median"] == 100000
          and "인증키" in _a42["jeonse"].get("error", "") and _a42["jeonse"]["n"] == 0)
finally: _an.collect, _an.locate_complex = _oc, _ol
with _tf.TemporaryDirectory() as _h:
    _cf = pathlib.Path(_h) / ".config" / "k-realestate"; _cf.mkdir(parents=True)
    for _bad in ('[{"apt": "x"}]', '{}', '"x"'):
        (_cf / "watch.json").write_text(_bad, encoding="utf-8")
        _r = _run("watch.py", "list", home=_h)
        check(f"R42 watch.json 모양 깨짐 {_bad}", _r.returncode != 0 and ("깨졌어요" in _r.stderr or "1번째 항목" in _r.stderr) and "Traceback" not in _r.stderr)
    (_cf / "watch.json").write_text("[]", encoding="utf-8")
    _r = _run("watch.py", "add", "마포구", " ", "84", home=_h)
    check("R42 watch add 빈 단지명 거절", _r.returncode != 0 and "비우지" in _r.stderr and (_cf / "watch.json").read_text() == "[]")
    _sp42 = pathlib.Path(_h) / "s.json"
    _sp42.write_text('{"title": "t", "date": "2026-12-13", "candidates": []}', encoding="utf-8")
    _r = _run("report.py", str(_sp42), str(pathlib.Path(_h) / "r.html"))
    check("R42 report 빈 후보 거절", _r.returncode != 0 and "비어 있어요" in _r.stderr)
    _sp42.write_text('{"title": "t", "date": "2026-12-13", "candidates": [{"name": "a", "analysis": {"error": "못 찾음"}}]}', encoding="utf-8")
    _r = _run("report.py", str(_sp42), str(pathlib.Path(_h) / "r.html"))
    check("R42 report 오류 후보는 오류 내용까지", _r.returncode != 0 and "(못 찾음)" in _r.stderr)
import find as _fd42
check("R42 find --size 34평", 84 <= _fd42.size_arg("34평") <= 85 and _fd42.size_arg("84㎡") == 84)
_r = _run("find.py", "--max", "9억", "--areas", "마포구", "--size", "넓은거")
check("R42 find --size 못 읽음 한 줄", _r.returncode == 2 and "34평처럼" in _r.stderr and "Traceback" not in _r.stderr)
_n42 = budget.sale_plan(50000, 70000, 30000)["note"]
check("R42 갈아타기 빚 초과 문구", "모자라요" in _n42 and "2억 220만원" in _n42 and "갚을 돈이 남아요" not in _n42)
_wt.STATE = pathlib.Path(_tf.mkdtemp()) / "st.json"; _wt.STATE.write_text("[1, 2]")
check("R42 watch_state가 목록이어도 빈 기준", _wt.load_state() == {})

# R43 대화 품질: 필요 현금은 소득·지역 질문, 증여 상황, 받은 숫자 빼기 금지, 공식 출처만, 띄어쓴 값 안내
_sit43 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R43 필요 현금이면 소득·지역부터", "cash_needed`는 가진 현금과 상관없고" in skill and "수도권·규제지역" in _sit43 and "예시라고 밝힌다" in _sit43)
check("R43 증여 상황·트리거", "부모님 도움(증여)" in _sit43 and "증여세는 계산하지 않는다" in skill and "증여세" in skill.split("---")[1])
check("R43 받은 숫자끼리 빼지 않기", "빼거나 더한 값" in skill and "cash_total" in skill)
check("R43 출처는 공식 자료만", "블로그" in skill and "블로그" in _sit43)
_r = _run("budget.py", "--cash", "0", "--income", "8000", "--region", "성남", "분당")
check("R43 띄어쓴 값은 따옴표 안내", _r.returncode == 2 and "따옴표로 묶어" in _r.stderr and "모르는 옵션" not in _r.stderr)
_r = _run("budget.py", "--cash", "0", "--income", "8000", "--region", "마포구", "--cahs", "3")
check("R43 오타 옵션은 그대로 모르는 옵션", _r.returncode == 2 and "모르는 옵션이에요: --cahs" in _r.stderr)

# R44 코드 품질: 입력을 바꾸지 않기, 모듈 이름 가리지 않기, 미리 받는 거래 기간, 감시 목록 저장 도우미
_a44 = ns(cash=5000, sell_price=90000, sell_loan=30000)
budget.report(_a44, "")
check("R44 budget.report가 a.cash를 바꾸지 않음", _a44.cash == 5000)
check("R44 감면 가격 상한은 규칙 파일 값", budget.RELIEF_PRICE_MAX == 120000
      and budget.acq_detail(120000, first=True)["생애최초_감면"] < 0 == budget.acq_detail(120001, first=True)["생애최초_감면"])
_f2, _f3 = budget.acq_detail(20000, first=True), budget.acq_detail(30000, first=True)
check("R85 생애최초 감면은 지방교육세도 같은 비율로 줄인다(2억 0원·3억 110만)",
      _f2["세금_합계"] == 0 and _f3["세금_합계"] == 110 and _f3["생애최초_감면"] == -220
      and budget.acq_detail(50000, first=True)["세금_합계"] == 330)
_rp = _ast.parse((_root / "scripts" / "report.py").read_text(encoding="utf-8"))
check("R44 report.py가 html 모듈 이름을 덮지 않음", not any(isinstance(n, _ast.Name) and n.id == "html" and isinstance(n.ctx, _ast.Store) for n in _ast.walk(_rp)))
_seen44 = {}
_oc, _ol = _an.collect, _an.locate_complex
_an.collect = lambda *a: []
_an.locate_complex = lambda *a, **k: (_seen44.update(k), ("11440", "서울특별시 마포구"))[1]
try:
    _an.analyze("마포구", "래미안", None, 6); _p6 = _seen44.get("probe_months")
    _an.analyze("마포구", "래미안", None, 36); _p36 = _seen44.get("probe_months")
finally: _an.collect, _an.locate_complex = _oc, _ol
check("R44 구 고르기용 거래는 진단 기간까지만", (_p6, _p36) == (6, 12))
import tempfile as _tf44
_ocfg = _wt.CFG
with _tf44.TemporaryDirectory() as _d44:
    _wt.CFG = pathlib.Path(_d44) / "sub" / "watch.json"
    try:
        _e44 = _wt.load_items()
        _wt.save_items([{"area": "마포구", "apt": "래미안", "size": 84}])
        _l44 = _wt.load_items()
        _wt.CFG.write_text('{"a": 1}', encoding="utf-8")
        _bad44 = exits(_wt.load_items)
    finally: _wt.CFG = _ocfg
check("R44 감시 목록 읽기·저장", _e44 == [] and _l44[0]["apt"] == "래미안" and _bad44)

# R45 새 기능: watch.py summary 한 줄 요약(최근 5건 중위·최고가 대비·마지막 거래·직거래 따로), 기준은 안 건드림, README 예약 실행
_mk45 = lambda ym, d, p, g="중개거래": {"ym": ym, "dealYear": ym[:4], "dealMonth": ym[4:], "dealDay": str(d), "dealAmount": f"{p:,}", "dealingGbn": g}
_it45 = {"area": "마포구", "apt": "래미안", "size": 84}
_rows45 = [_mk45("202501", 3, 100000), _mk45("202602", 1, 90000), _mk45("202603", 1, 91000), _mk45("202604", 1, 92000),
           _mk45("202605", 1, 93000), _mk45("202606", 9, 94000), _mk45("202606", 10, 40000, "직거래")]
_s45 = _wt.summary_line(_it45, _rows45)
check("R45 summary 최근 시세(6개월 안 거래 없으면 마지막 3건 중위)·최고가 대비·마지막 중개거래·직거래 따로",
      "최근 시세 9.30억(최근 6개월 거래가 없어 마지막 3건 중위)" in _s45 and "최고가 10.00억 대비 -7.0%" in _s45
      and "마지막 거래 2026.06.09 9.40억" in _s45 and "24개월 6건(직거래 1건 따로)" in _s45)
# R121 summary 최근 시세는 analyze recent_median과 같은 기준(최근 6개월 최신 3건 중위): 대구 수성효성해링턴 84㎡가 summary 6.41억(5건) vs analyze 6.30억(3건)으로 갈렸음
_ms121 = _wt.months_back(6)
_r121 = [_mk45(_ms121[5], 1, 70000), _mk45(_ms121[4], 1, 66000), _mk45(_ms121[3], 1, 60000), _mk45(_ms121[2], 1, 61000), _mk45(_ms121[1], 1, 62000)]
_s121 = _wt.summary_line(_it45, _r121)
_a121 = _an.price_block(_r121, _wt.months_back(36))["recent_median"]
check("R121 summary 시세 = analyze 시세(최근 3건 중위)", _a121 == 61000 and "최근 시세 6.10억(최근 거래 3건 중위)" in _s121)
check("R45 summary 최고가 수준", "지금이 최고가 수준" in _wt.summary_line(_it45, [_mk45("202606", 1, 90000), _mk45("202605", 1, 90000)]))
check("R45 summary 중개거래 없음", "중개거래가 없어요 (직거래 1건만 있음)" in _wt.summary_line(_it45, [_mk45("202606", 1, 9000, "직거래")]))
with _tf.TemporaryDirectory() as _h:
    _r = _run("watch.py", "summary", home=_h); check("R45 summary 빈 목록 안내", _r.returncode != 0 and "없어요" in _r.stderr)
    _r = _run("watch.py", "--help", home=_h); check("R45 사용법에 summary", "summary" in _r.stdout)
_rd45 = (_repo / "README.md").read_text(encoding="utf-8")
check("R45 README summary·예약 실행", "watch.py summary" in _rd45 and "crontab -e" in _rd45 and "data_go_kr.key" in _rd45)
check("R45 감시 summary 안내", "watch.py summary" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))


# R69 새 기능: watch summary에 전세 최근가·전세가율(analyze jeonse_block과 같은 기준), 전월세 못 받으면 전세만 빠짐
_j69 = {"jeonse_median": 52000, "n": 4, "ratio_pct": 56.5}
check("R69 summary 전세 토막", _wt.summary_line(_it45, _rows45, _j69).endswith(" · 전세 5.20억(전세가율 56.5%, 최근 6개월 4건)"))
check("R69 summary 이 평형 전세 없음", "전세(월세 0) 신고 없음" in _wt.summary_line(_it45, _rows45, {"jeonse_median": None, "n": 0, "ratio_pct": None}))
check("R69 summary 전세 정보 없으면 생략", "전세" not in _wt.summary_line(_it45, _rows45))
_oc69 = _wt.collect
_rent69 = lambda ym, apt, d, dep, rent=0, seq="": {"ym": ym, "aptNm": apt, "umdNm": d, "excluUseAr": "84.9", "deposit": f"{dep:,}", "monthlyRent": str(rent), "aptSeq": seq}
_ms69 = _wt.months_back(6)
_sale69 = [{"aptNm": "래미안", "umdNm": "아현동", "excluUseAr": "84.9", "aptSeq": "S1"}]
try:
    _wt.collect = lambda kind, code, n: [_rent69(_ms69[0], "래미안", "아현동", 50000), _rent69(_ms69[1], "래미안전세이름", "아현동", 54000, seq="S1"),
                                         _rent69(_ms69[1], "래미안", "아현동", 30000, 100), _rent69(_ms69[1], "래미안", "공덕동", 90000)]
    _jj = _wt.jeonse_of("11440", _sale69, _sale69, 100000)
    def _down69(*a): raise SystemExit("인터넷 연결 끊김")
    _wt.collect = _down69
    _jd = _wt.jeonse_of("11440", _sale69, _sale69, 100000)
finally: _wt.collect = _oc69
check("R69 jeonse_of 순수 전세·같은 동·단지 번호", _jj["jeonse_median"] == 52000 and _jj["n"] == 2 and _jj["ratio_pct"] == 52.0)
check("R69 jeonse_of 전월세 못 받으면 None", _jd is None and _wt.jeonse_of("11440", _sale69, _sale69, 0) is None)
check("R69 README·situations에 summary 전세가율", "전세가율(최근 6개월" in (_repo / "README.md").read_text(encoding="utf-8")
      and "마지막 거래·전세가율·새 전세 흐름 한 줄" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))



# R46: SKILL.md 다듬기 - 필요 현금 규칙 situations로, 예약 실행 모순 제거, as_of 점검을 흐름 맨 앞, 트리거
_sit46 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R46 필요 현금 상황은 situations에", "## 필요한 현금" in _sit46 and "region.regulated" in _sit46 and "(예: 노원구로 계산)" not in skill)
check("R46 감시 예약은 사용자가 직접(모순 없음)", "예약 실행" not in skill and "crontab" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
check("R46 as_of 점검이 흐름 맨 앞", "`as_of`가 30일" in skill.split("## 흐름")[1].split("1. **예산**")[0])
check("R46 트리거 추천·동네·전세가율·감시 요약", all(w in skill.split("---")[1] for w in ("아파트 추천", "어느 동네", "전세가율", "관심 단지 요즘")))
check("R46 SKILL 본문 18KB 이하", len(skill.encode("utf-8")) <= 18000)

# R47 스크립트 정확성: 평→전용(32~36평=84㎡), 감시 중위는 짝수 건 평균, 특이 마지막 거래 표시, 등록 면적 맞추기, 여러 곳 지역 안내
check("R47 평→전용 대표 평형", [parse_area(f"{p}평") for p in (23, 25, 32, 33, 36)] == [59, 59, 84, 84, 84]
      and parse_area("37평") == 92.0 and parse_area("22평") == 54.7 and parse_area("45평") == 111.9)
check("R47 감시 시세 짝수 건 = 가운데 두 값 평균", _wt.market([_mk45("202601", 1, 90000), _mk45("202602", 1, 100000)]) == (100000, 95000))
_s47 = _wt.summary_line(_it45, [_mk45("202601", 1, 90000), _mk45("202602", 1, 91000), _mk45("202603", 1, 92000), _mk45("202604", 1, 60000)])
check("R47 summary 마지막 거래가 특이면 표시", "특이 거래" in _s47 and "특이 거래" not in _s45)
_ex47 = lambda a: {"excluUseAr": a}
check("R47 등록 면적 맞추기(±3 없고 ±5 안)", _wt.snap_size([_ex47("59.9")] * 3, 63) == 59 and _wt.snap_size([_ex47("59.9")], 60) == 60
      and _wt.snap_size([_ex47("84.9")], 63) == 63 and _wt.snap_size([], 63) == 63)
_ocr47, _ost47, _ocf47 = _wt.complex_pick, _wt.STATE, _wt.CFG   # 면적을 맞춘 뒤 겹치면 '이미 감시 중'(R68: cmd_add 함수로 직접)
with _tf.TemporaryDirectory() as _d47:
    _wt.STATE, _wt.CFG = pathlib.Path(_d47) / "s.json", pathlib.Path(_d47) / "w.json"
    _wt.complex_pick = lambda it, **_k: ("11440", [{"excluUseAr": "59.9", "aptNm": "가", "dealYear": "2026", "dealMonth": "1", "dealDay": "1",
                                    "floor": "3", "dealAmount": "90,000", "dealingGbn": "중개거래", "ym": "202601"}], ["가"], [("가", 1)], [])
    _items47 = [{"area": "마포구", "apt": "가", "size": 59}]
    _o47 = io.StringIO()
    try:
        with contextlib.redirect_stdout(_o47): _rc47 = _wt.cmd_add(_items47, ["마포구", "가", "63"])
    finally: _wt.complex_pick, _wt.STATE, _wt.CFG = _ocr47, _ost47, _ocf47
check("R47 add 면적 맞춘 뒤 중복이면 추가 안 함", _rc47 == 0 and "이미 감시 중" in _o47.getvalue() and len(_items47) == 1)
try: resolve_sgg("서울"); _m47 = ""
except AmbiguousRegion as e: _m47 = str(e)
check("R47 여러 곳 지역은 남은 수·구 이름 안내", "외 17곳" in _m47 and "구·시 이름까지" in _m47)
check("R47 README 평 환산", "32~36평은 84㎡" in (_repo / "README.md").read_text(encoding="utf-8"))

_k48 = _repo / "k-realestate"
_lp48 = budget.R["land_permit_note"]
check("R48 토허 실거주 유예(무주택·2027-12-31·2029)", "실거주 유예" in _lp48 and "2027-12-31까지 신청" in _lp48 and "2029" in _lp48 and "무주택" in _lp48)
check("R48 토허 유예 출처(정책브리핑)", any("korea.kr" in u for u in budget.R["sources"]))
check("R48 용어·원칙·상황에 실거주 유예", all("실거주 유예" in (_k48 / "rules" / f).read_text(encoding="utf-8") for f in ("glossary.md", "principles.md", "situations.md")))
check("R48 트리거 세 낀 집", "세 낀 집 사도 돼?" in (_k48 / "SKILL.md").read_text(encoding="utf-8"))

# R49 스크립트 정확성: 단지 이름 영문 브랜드 표기, 감시는 평형 하나만, 청약 공급 적은 주택형, 전세 0건 이유, 감시 날짜 꼴
check("R49 단지 이름 영문 브랜드 = 한글", _rt.name_key("해운대 I PARK") == _rt.name_key("해운대아이파크")
      and _rt.name_key("센텀SKVIEW아파트").startswith(_rt.name_key("센텀SK뷰")) and _rt.name_key("e편한세상") == _rt.name_key("이편한세상"))
_r49 = [{"aptNm": "해운대 I PARK", "umdNm": "우동"}] * 3 + [{"aptNm": "해운대오션파크", "umdNm": "우동"}]
check("R49 해운대아이파크로 'I PARK' 거래 찾기", _rt.match_complex(_r49, "해운대아이파크") == [("해운대 I PARK", 3)]
      and pick_names(_r49, "해운대아이파크", _rt.match_complex(_r49, "해운대아이파크")) == ["해운대 I PARK"])
_w49 = [dict(_mk45("202601", 1, 90000), excluUseAr="83.012")] * 3 + [dict(_mk45("202602", 1, 120000), excluUseAr="85.949")] * 2
check("R49 감시는 ±3 안 평형 하나만(83·85.9 안 섞음)", len(_wt.same_size(_w49, 84)) == 3 and len(_wt.same_size(_w49, 86)) == 2
      and _wt.same_size(_w49, 90) == [] and "(거래 평형 83㎡)" in _wt.summary_line(_it45, _wt.same_size(_w49, 84)))
check("R49 감시 날짜는 analyze와 같은 꼴", "2026.01.01" in _wt.summary_line(_it45, _wt.same_size(_w49, 84)))
_c49 = lambda ty, s, q: {"HOUSE_TY": ty, "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": "01", "SUPLY_HSHLDCO": s, "REQ_CNT": str(q)}
_cr49 = [_c49("059.98", 31, 257), _c49("074.92A", 1, 111)]
check("R49 청약 공급 적은 주택형 안내", _sb.rank1_rates(_cr49) == {"59": 8.29, "74A": 111.0}
      and "74A 1세대" in _sb.small_supply_note(_cr49) and _sb.small_supply_note(_cr49[:1]) is None)
_rr49 = [{"ym": _ms33[0], "aptNm": "데시앙", "umdNm": "송천동", "excluUseAr": "84.9", "deposit": "30,000", "monthlyRent": "0"}] * 2
_j49 = _an.jeonse_block(_rr49, ["데시앙"], 59, 50000, _ms33, "송천동")
check("R49 전세 0건이면 이유와 다른 평형 건수", _j49["n"] == 0 and "84㎡ 2건" in _j49.get("note", "")
      and "note" not in _an.jeonse_block(_rr49, ["데시앙"], 84, 50000, _ms33, "송천동") and "note" not in _an.jeonse_block([], ["데시앙"], 59, 50000, _ms33))
check("R49 SKILL small_supply_note·jeonse.note", all(w in (_root / "SKILL.md").read_text(encoding="utf-8") for w in ("small_supply_note", "jeonse.note")))

# R50: 대화 품질 - 재건축 상황(총비용 4가지·확인처·첫 질문 단지), 영어 질문 첫 질문 국적·환율 링크 금지, 작업 과정 첫 문장 금지
_sit50 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_re50 = _sit50.split("## 재건축 노리고 사기")[1].split("\n## ")[0] if "## 재건축 노리고 사기" in _sit50 else ""
check("R50 재건축 상황 총비용 4가지·확인처·첫 질문", all(w in _re50 for w in ("추가분담금", "초과이익환수금", "이주 기간 주거비", "cleanup.seoul.go.kr", "첫 질문은 보고 있는 단지")))
check("R50 재건축 상황 원칙 15번이 실제 총비용 원칙", "총비용" in (_root / "rules" / "principles.md").read_text(encoding="utf-8").split("**15.")[1][:120])
check("R50 영어 질문 첫 질문 국적·환율 링크 금지", "첫 질문은 국적" in _sit50 and "링크는 붙이지 않는다" in _sit50 and "첫 질문은 **국적**" in skill)
check("R50 SKILL 작업 과정 첫 문장 금지·재건축 포인터", "작업 알림·예고 금지" in skill and "재건축 노리고 사기" in skill)

# R51 결정 리포트 디자인: 한도 개수 맞춤·budget 안내 전부·괄호 묶기·실거래 주석 분리·85㎡ 조건
from report import budget_block, keep_paren, deals as _deals51
_b51 = budget.report(ns(cash=30000, income=9000, region="11350", first=True, price=60000))
_bb51 = budget_block(_b51, over85=False)
check("R51 한도 4개면 「넷 중」", len(_b51["limits"]) == 4 and "넷 중" in _bb51 and "셋 중" not in _bb51)
check("R51 감면·토허 안내가 리포트에", 'class="bnotes"' in _bb51 and "생애최초 취득세 감면" in _bb51 and "토지거래허가" in _bb51)
check("R51 85㎡ 이하 후보면 농특세 안내 없음", "농어촌특별세" not in _bb51 and "농어촌특별세" in budget_block(_b51, over85=True))
check("R51 표 머리 괄호 묶기", keep_paren("상계주공7(고층)") == '상계주공7<span class="nw">(고층)</span>' and keep_paren("래미안") == "래미안")
_d51 = _deals51([{"when": "2026.11.01", "floor": 3, "price": 50000, "direct": True}])
check("R51 실거래 주석은 표 아래 따로", "<caption>최근 실거래</caption>" in _d51 and '<p class="foot">직거래는' in _d51)

# R52 README·설치: argparse 오타 옵션도 목록·비슷한 옵션, rt.py 옵션은 사용법, run50 숫자 아닌 값, README 예시 숫자
_r = _run("budget.py", "--cash", "3억", "--income", "9천", "--cahs", "3")
check("R52 budget 오타 옵션 → 비슷한 옵션·목록(값은 빼고)", _r.returncode == 2 and "모르는 옵션이에요: --cahs." in _r.stderr
      and "혹시 --cash인가요?" in _r.stderr and "쓸 수 있는 옵션: --cash" in _r.stderr and "--help" not in _r.stderr)
_r = _run("find.py", "--max", "9억", "--areas", "마포구", "--foo")
check("R52 닮지 않은 오타는 짐작 안 함", "모르는 옵션이에요: --foo." in _r.stderr and "혹시" not in _r.stderr and "--min-ratio" in _r.stderr)
_r = _run("analyze.py", "마포구", "래미안", "84", "--month", "6")
check("R52 손 파싱 스크립트도 비슷한 옵션", "혹시 --months인가요?" in _r.stderr)
_r = _run("rt.py", "--x"); check("R52 rt.py 옵션 → 사용법", "사용법" in _r.stderr and "지역을 못 찾았어요" not in _r.stdout)
for _a in (("--only", "a"), ("--from", "x"), ("--only", "1,")):
    _r = _sp.run([sys.executable, str(pathlib.Path(_scripts).parent.parent / "tests" / "run50.py"), *_a], capture_output=True, text=True)
    check(f"R52 run50 {' '.join(_a)} → 사용법", _r.returncode != 0 and "사용법" in _r.stderr and "Traceback" not in _r.stderr)
_rd = (pathlib.Path(_scripts).parent.parent / "README.md").read_text(encoding="utf-8")
_ex = _rd[_rd.index("> **사용자:**"):_rd.index("이렇게 말을 걸면")]
check("R52 README 대화 예시는 질문 하나·수준 안 묻기·사전심사", _ex.count("?") == 1 and "얼마나 아세요" not in _ex and "사전심사" in _ex)
_r = _run("budget.py", "--cash", "2억", "--income", "7천", "--region", "해운대구", "--first", "--rate", "4.98")
check("R52 README 대화 예시 숫자(5억 9,200만)와 budget 결과 일치", '"max_price": 59200' in _r.stdout and "5억 9,200만 원" in _ex)

# R53 용어·원칙: 등기부 수수료(2026-11-23 인상), 토허 지정기간, 새 용어
_g53 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R53 등기부 수수료 최신(열람 1,100원)", "몇백 원" not in _g53 and "열람 1,100원" in _g53)
check("R53 토허 지정기간이 loan_rules와 같음", "2026-12-31" in _g53 and "2026-12-31" in budget.R["land_permit_note"])
check("R53 새 용어(주담대·용적률·대항력)", all(f"**{t}" in _g53 for t in ("주담대 (", "용적률 / 대지지분", "전입신고 / 확정일자 / 대항력")))
check("R53 타임라인 세입자 보증금 승계", "매매대금에서 빼고" in (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))

# R54 에러·예외: 키 붙여넣기 너그럽게, 억 붙은 큰 금액, 값만 넣은 옵션, --dong 동 생략·틀린 동, 84평 실수, 작은 금액 단위, report 모양
check("R54 키 따옴표·serviceKey= 머리·빈 줄 걷기", _cm.clean_key('"abc"\n') == "abc" and _cm.clean_key("\n serviceKey=abc \n") == "abc"
      and _cm.clean_key("'abc'") == "abc" and _cm.clean_key("") == "")
try: _cm.man("99999억"); check("R54 억 붙은 큰 금액은 원 단위 안내 안 함", False)
except Exception as e: check("R54 억 붙은 큰 금액은 원 단위 안내 안 함", "1000억" in str(e) and "원 단위" not in str(e))
_r = _run("budget.py", "3억", "6000")
check("R54 값만 넣으면 옵션 이름 붙이라는 안내", _r.returncode == 2 and "옵션 이름을 붙여" in _r.stderr and "--cash 3억" in _r.stderr)
_r = _run("budget.py", "--cash", "3", "--income", "6", "--rate", "4")
check("R54 작은 금액 → unit_note", '"unit_note"' in _r.stdout and "--cash 3은 3만 원" in _r.stdout and "--income 6은 6만 원" in _r.stdout)
_r = _run("budget.py", "--cash", "3억", "--income", "6000", "--rate", "4")
check("R54 보통 금액엔 unit_note 없음", '"unit_note"' not in _r.stdout)
_tr54 = [dict(r, umdNm="정자동") for r in _tr42]
_oc, _ol = _an.collect, _an.locate_complex
_an.collect, _an.locate_complex = (lambda kind, *a, **k: _tr54 if kind == "trade" else []), (lambda *a, **k: ("41135", "경기도 성남시 분당구"))
try:
    check("R54 --dong 동 빼도 됨", _an.analyze("분당구", "가", 84, months=3, dong="정자").get("dong_used") == "정자동")
    _e54 = _an.analyze("분당구", "가", 84, months=3, dong="서현")
    check("R54 틀린 --dong → 있는 동·hint", "정자동에 있어요" in _e54.get("error", "") and _e54.get("dongs") == ["정자동"] and _e54.get("hint"))
finally: _an.collect, _an.locate_complex = _oc, _ol
check("R54 84평 실수 안내", "'평' 없이 84로" in _an.pyeong_mixup_hint("84평", [(84, 10), (114, 3)]) and _an.pyeong_mixup_hint("50평", [(84, 10)]) == "")
with _tf.TemporaryDirectory() as _d:
    _sp54 = pathlib.Path(_d) / "s.json"
    for _bad, _want in (("[]", "목록"), ('"x"', "글자나 숫자")):
        _sp54.write_text(_bad, encoding="utf-8"); _r = _run("report.py", str(_sp54), str(pathlib.Path(_d) / "o.html"))
        check(f"R54 report spec {_bad} → 묶음 안내", _r.returncode != 0 and "{ 로 시작하는 묶음" in _r.stderr and _want in _r.stderr)
    _r = _run("report.py", str(_root / "templates" / "spec_example.json"), _d)
    check("R54 report 출력에 폴더 → 파일 이름 안내", _r.returncode != 0 and "파일 이름까지" in _r.stderr)
# R55: 대화 품질 - 예고 첫 문장 금지, 현금·소득 전 대출표 금지, 외국인 토허 실거주(날짜는 공고로), 빌라 감정가 대출
_sit55 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R55 예고 첫 문장 금지", "작업 알림·예고 금지" in skill and "첫 문장부터 결론" in skill)
check("R55 후보 있어도 현금·소득 전엔 대출표 안 만듦", "대출·필요 현금 표는 답 받은 뒤" in skill and "「모르겠어요」라고 했을 때만" in skill)
check("R55 외국인 토허 4개월·2년, 날짜는 공고", "4개월 안에" in _sit55 and "2년 살아야" in _sit55 and "공고로 확인" in _sit55)
check("R55 빌라 감정평가 대출", "감정평가로 대출" in _sit55)
_ms55 = _rt.months_back(36)
def _d55(i, amt):
    return {"dealYear": int(_ms55[i][:4]), "dealMonth": int(_ms55[i][4:]), "dealDay": 10, "dealAmount": f"{amt:,}", "ym": _ms55[i], "floor": 5, "dealingGbn": "중개거래", "excluUseAr": "84.9"}
_pb55 = _an.price_block([_d55(7, 250000), _d55(8, 248000), _d55(9, 260000)] + [_d55(i, 180000) for i in range(20, 30)], _ms55)
check("R55 최근 6개월 거래 없으면 특이 기준도 시세(옛 싼 값 아님)", not any(d.get("unusual") for d in _pb55["last_deals"][:3]) and _pb55["last_deals"][3].get("unusual"))
# R56 코드 품질: 동 맞추기 도우미·감시 중복/중단 도우미·단지 이름 순위(같은 수면 먼저 나온 순)
check("R56 --dong 동 빼도 맞춤", _an.match_dong({"정자동": 3}, "정자") == "정자동" and _an.match_dong({"정자동": 3}, "정자동") == "정자동"
      and _an.match_dong({"정자동": 3}, "수내") is None and _an.match_dong({"오포읍": 1}, "오포") == "오포읍")
_it56 = {"area": "마포구", "apt": "A", "size": 84}
check("R56 감시 중복 판단", _wt.already_watching([dict(_it56)], _it56) and not _wt.already_watching([{**_it56, "size": 59}], _it56))
check("R56 중단 한 줄", _wt.stopped_line([{"apt": "A"}, {"apt": "B"}, {"apt": "C"}], 1, "한도") == "[중단] 확인하지 못한 단지: B, C. 이유: 한도")
_mc56 = [{"aptNm": n} for n in ("래미안B", "래미안A", "래미안A", "래미안C", "래미안B", "푸르지오")]
check("R56 단지 이름 거래 많은 순·같으면 먼저 나온 순", _rt.match_complex(_mc56, "래미안") == [("래미안B", 2), ("래미안A", 2), ("래미안C", 1)])
check("R56 watch 빈 목록 문구 한 곳", (_root / "scripts" / "watch.py").read_text(encoding="utf-8").count("먼저 지역·단지 이름·전용㎡로 추가해 주세요") == 1)
# R58: SKILL.md 다듬기 - 7번 질문 둘로 나누기(질문 하나 규칙), binding 위치, 감시 단락, 트리거
_s58 = (_root / "SKILL.md").read_text(encoding="utf-8")
_q58 = [l for l in _s58.splitlines() if re.match(r"^\d\. ", l) and l.count("?") + l.count("？") > 0 and "**" not in l]
check("R58 인터뷰 질문마다 물음표 하나", _q58 and all(l.count("?") == 1 for l in _q58))
check("R58 질문 순서에 8번 이사 시기", "→ 7 → 8." in _s58 and "8. 언제 이사" in _s58 and "8번 이사 시기" in _s58)
check("R58 binding 안내가 예산 첫 줄", _s58.split("1. **예산**")[1].split("\n")[1].strip().startswith("- `--price` 없이는") and "`binding`" in _s58.split("1. **예산**")[1].split("\n")[1])
check("R58 트리거 감시 빼 줘", "감시 빼 줘" in _s58.split("---")[1])
# R59 스크립트 정확성: 혼자 튄 비싼 거래(꼭대기층 등)는 최고가에서 빼고, 오르는 장의 진짜 신고가는 지킨다 · analyze --size
_mk59 = lambda ym, d, p: {"ym": ym, "dealYear": ym[:4], "dealMonth": ym[4:], "dealDay": str(d), "dealAmount": f"{p:,}", "dealingGbn": "중개거래", "excluUseAr": "84.97"}
_flat59 = [_mk59(f"2025{m:02d}", d, 60000 + d * 100) for m in range(1, 12) for d in (5, 20)]
_top59, _skip59, _ = _rt.peak_deal(_flat59 + [_mk59("202506", 25, 78000), _mk59("202506", 26, 76000)])
check("R59 꼭대기층 튀는 거래 2건은 최고가에서 뺌", _rt.deal_price(_top59) == 62000 and len(_skip59) == 2)
_rise59 = [_mk59(f"2025{m:02d}", 5, 60000 + m * 3000) for m in range(1, 13)] + [_mk59("202512", 20, 100000)]
check("R59 오르는 장·마지막 거래는 그대로 최고가", _rt.deal_price(_rt.peak_deal(_rise59)[0]) == 100000 and not _rt.peak_deal(_rise59)[1])
check("R59 거래 적으면 안 뺌", _rt.deal_price(_rt.peak_deal([_mk59("202501", 1, 60000), _mk59("202502", 1, 90000), _mk59("202503", 1, 60000)])[0]) == 90000)
_pb59 = _an.price_block(_flat59 + [_mk59("202506", 25, 78000)], [f"2025{m:02d}" for m in range(12, 0, -1)])
check("R59 analyze peak_note·최고가 대비", _pb59["peak"] == 62000 and "7억 8,000만" in _pb59.get("peak_note", "") and _pb59["from_peak_pct"] <= 0)
_s59 = _wt.summary_line({"area": "마포구", "apt": "A", "size": 84}, _flat59 + [_mk59("202506", 25, 78000)])
check("R59 watch summary도 같은 최고가", "최고가 6.20억" in _s59 and "1건 뺌" in _s59)
_r = _run("analyze.py", "수성구", "효성", "84", "--size", "59"); check("R59 analyze 면적 두 번", _r.returncode != 0 and "두 번" in _r.stderr)
_r = _run("analyze.py", "수성구", "--size", "84"); check("R59 analyze --size 사용법", "--size" in _r.stderr)
# R60 대출·세금 최신성: 2027-01-01 시행(금융위 8·13) DSR 평균소득·1주택자 전세대출 제한이 규칙·용어·상황 문서에 같은 숫자로
_st60 = open(pathlib.Path(budget.__file__).parent.parent / "rules" / "situations.md", encoding="utf-8").read()
_skill60 = open(pathlib.Path(budget.__file__).parent.parent / "SKILL.md", encoding="utf-8").read()
check("R60 DSR 평균소득 규칙·용어 일치", all(w in budget.R["dsr_income_note"] and w in _gt for w in ("2027-01-01", "20%", "2년 평균", "30%", "3년 평균")))
check("R60 전세대출 제한 규칙·용어 일치", all(w in budget.R["jeonse_loan_note"] and w in _gt for w in ("2027-01-01", "70%", "80%", "만기연장", "배우자")))
check("R60 SKILL·상황이 새 메모를 가리킴", "dsr_income_note" in _skill60 and "jeonse_loan_note" in _st60)
check("R60 위험가중치 메모 기존 잔액·출처", "기존 대출 잔액" in budget.R["bank_capital_note"] and any("fsc.go.kr" in u for u in budget.R["sources"]))
# R61 스크립트 정확성: 붙여 쓴 지역명·수도권 만기 30년·청약 미달 안내
check("R61 붙여 쓴 지역명", region("수원영통") == ["경기도 수원시 영통구"] and region("성남분당") == ["경기도 성남시 분당구"]
      and region("서울마포") == ["서울특별시 마포구"] and region("강낭구") == ("모호", []))
_a61 = ns(years=40); _n61 = budget.cap_term(_a61)
check("R61 서울 만기 40년 → 30년", _a61.years == 30 and "30년" in (_n61 or ""))
_b61 = ns(years=40, region="26350")
check("R61 지방 만기 40년 그대로", budget.cap_term(_b61) is None and _b61.years == 40 and budget.cap_term(ns(years=40, region="")) is None)
check("R61 청약 미달 안내", "모든 주택형이" in (_sb.undersubscribed_note({"84A": 0.07, "84B": 0.5}) or "")
      and "84B 주택형" in (_sb.undersubscribed_note({"84A": 3.2, "84B": 0.5}) or "") and _sb.undersubscribed_note({"84A": 1.2}) is None)
check("R61 SKILL years_note·undersubscribed_note", all(w in _skill60 for w in ("years_note", "undersubscribed_note")))
# R62 대화 품질: 단지 없는 동네 시세 질문에 손으로 만든 범위·중간값 금지, 갈아타기 지역 모호
_sit62 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
_fl62 = _sit62.split("## 동네 흐름")[1].split("\n## ")[0]
check("R62 동네 시세 질문도 동네 흐름으로", "시세 어때" in _fl62 and "동네 시세를 물으면" in _skill60)
check("R62 손으로 만든 범위·중간값 금지·초급 분량", all(w in _fl62 for w in ("단지 절반", "만들지 않는다", "초급", "analyze 숫자 하나")))
check("R62 답장 표에 <br> 금지", "`<br>`" in _skill60)
check("R62 갈아타기 지역 모호하면 6번으로 확인", "새로 살 곳인지" in _sit62.split("## 갈아타기")[1].split("\n## ")[0])
# R63 결정 리포트 디자인: 집값 없는 예산은 빈 카드 대신 한 줄, 대출 기간·만기·단위 안내, 다른 평형·짧은 기간 이유
_m63 = _j.loads(_j.dumps(_spec)); _b63 = _m63["budget"]
for _k in ("price", "loan_limit", "binding", "limits", "shortfall", "monthly_payment", "acq_cost", "land_permit"): _b63.pop(_k, None)
_h63 = render(_m63)
check("R63 집값 없는 예산은 최대 가격만", "대출 가능액" not in _h63 and "<span>모자란 돈</span>" not in _h63 and "비어 있어요" in _h63 and "막히는 곳: -" not in _h63)
_m63 = _j.loads(_j.dumps(_spec)); _m63["budget"].update(years=30, years_note="넣은 대출 기간 40년 대신 30년으로 계산했어요", unit_note="--cash 3은 3만 원으로 계산했어요")
_a63 = _m63["candidates"][1]["analysis"]; _a63["price"]["yoy_pct"] = None; _a63.update(months=12, months_note="1년 전 대비(yoy)를 보려면 --months 15 이상으로 넣어 주세요", area_note="전용 85㎡ 거래가 없어서 가장 가까운 84㎡로 봤어요")
_h63 = render(_m63)
check("R63 월 상환에 대출 기간", "금리 4.98% · 30년</span></span>" in _h63)
check("R63 만기·단위 안내 표시", "<b>만기</b>" in _h63 and "<b>단위</b>" in _h63)
check("R63 다른 평형·짧은 기간 이유(명령어 없이)", "가장 가까운 84㎡" in _h63 and "12개월만 조회해서" in _h63 and "--months" not in _h63)
check("R63 budget years 키·years_note에 옵션 이름 없음", budget.report(ns(years=30))["years"] == 30
      and "--years" not in (budget.cap_term(ns(years=40, region="11440")) or "--years"))
# R64 README·설치 경험: --help는 모든 스크립트에서 정상 종료(0, stdout), 잘못 넣으면 오류(1) / watch 추가·중복 안내에 지역·평형 / README 사전 조건·출력 예시
_bad64 = [_sc for _sc in ("analyze.py", "subscription.py", "watch.py", "report.py", "rt.py", "doctor.py", "rates.py", "build_sgg.py", "budget.py", "find.py", "score.py", "switch.py")
          if (lambda r: r.returncode != 0 or "사용법" not in r.stdout or r.stderr.strip())(_run(_sc, "--help"))]
check("R64 --help 전부 exit 0·stdout" + (f" ({', '.join(_bad64)})" if _bad64 else ""), not _bad64)
check("R64 잘못된 사용은 여전히 오류", all(_run(*a).returncode != 0 for a in (("analyze.py",), ("rates.py", "x"), ("doctor.py", "--x"), ("report.py",))))
with _tf.TemporaryDirectory() as _h:
    _r = _run_nokey("watch.py", "add", "마포구", "마포래미안푸르지오", "84", home=_h)
    _r2 = _run_nokey("watch.py", "add", "마포구", "마포래미안푸르지오", "84", home=_h)
    check("R64 watch 추가·중복 안내에 지역·평형", "관심 단지 추가: 마포구 마포래미안푸르지오 84㎡" in _r.stdout
          and "이미 감시 중인 단지예요: 마포구 마포래미안푸르지오 84㎡" in _r2.stdout)
check("R64 README Claude Code 사전 조건·budget 출력 예시에 years", "claude.com/claude-code" in _readme and '"max_price": 69400, "years": 30' in _readme)
# R65 용어·원칙: 갱신거절 대법원 판례, 방공제·청약 가점 용어
_g65 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R65 갱신거절 판례 반영(엇갈림 문구 없음)", "판결이 엇갈려" not in _g65 and "2021다266631" in _g65)
check("R65 방공제 용어·예시 계산", "**방공제 (" in _g65 and "약 3억 4,500만 원" in _g65 and 40000 - 5500 == 34500
      and "방공제" in (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))
check("R65 청약 가점 만점 = 32+35+17", "**청약 가점**" in _g65 and 32 + 35 + 17 == 84 and "84점 만점" in _g65)

# R66 에러·예외: 하루 지난 금리 캐시는 접속 실패 때 기본값 대신 씀 / watch.json 글자 면적·빈 파일·오타 명령·깨진 파일 --help / analyze 못 찾음 종료코드 2·빈 단지명
import rates as _rs66, time as _tm66
with _tf.TemporaryDirectory() as _h:
    _oc = _rs66.CACHE_DIR; _rs66.CACHE_DIR = pathlib.Path(_h); _ou = _rs66.urllib.request.urlopen
    _cf66 = _rs66.CACHE_DIR / "rates.json"
    _cf66.write_text('{"mortgage": {"value": 4.5, "month": "202609"}, "base": {"value": 3.0, "month": "202609"}}')
    _os.utime(_cf66, (_tm66.time() - 3 * 86400,) * 2)
    def _down66(*a, **k): raise _ue.URLError("down")
    try:
        _rs66.urllib.request.urlopen = _down66
        _g66 = _rs66.get_rates()
        check("R66 금리 접속 실패 → 지난 캐시 stale", _g66.get("stale") is True and _g66["mortgage"]["value"] == 4.5)
        _cf66.write_text('{"mortgage": 1}')
        try: _rs66.get_rates(); check("R66 모양 깨진 캐시는 안 씀", False)
        except _rs66.RatesError: check("R66 모양 깨진 캐시는 안 씀", True)
    finally: _rs66.urllib.request.urlopen = _ou; _rs66.CACHE_DIR = _oc
with _tf.TemporaryDirectory() as _h:
    _cfg66 = pathlib.Path(_h) / ".config" / "k-realestate"; _cfg66.mkdir(parents=True)
    (_cfg66 / "watch.json").write_text('[{"area":"마포구","apt":"래미안","size":"34평"}]')
    _r = _run("watch.py", "list", home=_h); check("R66 watch.json 글자 면적 읽기", _r.returncode == 0 and "래미안 84㎡" in _r.stdout)
    (_cfg66 / "watch.json").write_text('[{"area":"마포구","apt":"래미안","size":null}]')
    _r = _run("watch.py", "list", home=_h); check("R66 watch.json 면적 비면 한 줄", _r.returncode != 0 and "전용면적" in _r.stderr and "Traceback" not in _r.stderr)
    (_cfg66 / "watch.json").write_text("")
    _r = _run("watch.py", "list", home=_h); check("R66 watch.json 빈 파일 = 빈 목록", _r.returncode == 0 and "없어요" in _r.stdout)
    (_cfg66 / "watch.json").write_text("{bad")
    _r = _run("watch.py", "--help", home=_h); check("R66 깨진 목록이어도 --help", _r.returncode == 0 and "사용법" in _r.stdout)
    _r = _run("watch.py", "lst", home=_h); check("R66 watch 오타 명령 → 비슷한 명령", _r.returncode != 0 and "혹시 list인가요?" in _r.stderr)
_r = _run("analyze.py", "마포구", " "); check("R66 analyze 빈 단지명 한 줄", _r.returncode != 0 and "단지 이름이 비어 있어요" in _r.stderr)
_oc = _an.collect; _an.collect = lambda *a, **k: []
_ol = _an.locate_complex; _an.locate_complex = lambda *a, **k: ("47940", "경상북도 울릉군")
try: check("R66 거래 0건 → error(종료코드 2 대상)", "error" in _an.analyze("울릉", "아무", None, 12) and "region" not in _an.analyze("울릉", "아무", None, 12))
finally: _an.collect, _an.locate_complex = _oc, _ol
_oa = _an.analyze; _an.analyze = lambda *a, **k: {"error": "못 찾음", "did_you_mean": []}
try:
    with contextlib.redirect_stdout(io.StringIO()): _rc66 = _an.main(["마포구", "없는단지"])
    check("R66 analyze CLI 못 찾음은 종료코드 2", _rc66 == 2)   # R80: main()이 종료코드를 돌려준다
finally: _an.analyze = _oa

_mc67 = [{"aptNm": n} for n in ("목동신시가지7", "목동신시가지1", "목동신시가지11", "목동신시가지11", "목동신시가지12")]
check("R67 '7단지'로 불러도 '목동신시가지7' 찾기", _rt.match_complex(_mc67, "목동신시가지7단지") == [("목동신시가지7", 1)])
check("R67 '1단지'가 11·12단지에 안 걸림", _rt.match_complex(_mc67, "목동신시가지1단지") == [("목동신시가지1", 1)]
      and _rt.match_complex(_mc67, "목동신시가지1") == [("목동신시가지1", 1)])
check("R67 analyze areas에 고른 평형 포함", "i < 6 or a == area" in (_scripts / "analyze.py").read_text(encoding="utf-8"))

# R68 코드 품질: 정리한 도우미가 같은 답을 내는지
check("R68 구 있는 시는 코드로도 구로 펼침", [c for c, _ in _rt.find_sgg("41110")] == [c for c, _ in _rt.find_sgg("수원")]
      and _rt.find_sgg("99999") == [] and len(_rt.find_sgg("41110")) == 4)
_cnt68 = _sb.rank1_counts(_cr49)
check("R68 청약 집계 한 번으로 경쟁률·공급 안내", _sb.rank1_rates(_cr49, _cnt68) == _sb.rank1_rates(_cr49)
      and _sb.small_supply_note(_cr49, _cnt68) == _sb.small_supply_note(_cr49))
check("R68 재건축 이름표 analyze·find 한 곳", _an.AGE_LABEL["due"] == _fd.age_flag(_y - 31) and _an.rebuild_block(_y - 26, "11440")["flag"] == "연한 임박(25년+)")
_nf68 = _an.not_found("마포구", "없는단지", 36, [])
check("R68 못 찾음 결과 모양", _nf68["did_you_mean"] == [] and "hint" in _nf68 and "마포구에서 최근 36개월" in _nf68["error"]
      and "hint" not in _an.not_found("마포구", "래미", 36, [("래미안", 0)]))
_obr = budget.R["default_rate_pct"]
import rates as _rt68
_og68 = _rt68.get_rates
try:
    _rt68.get_rates = lambda: {"mortgage": {"value": 4.1, "month": "202610"}, "stale": True}
    _p1 = budget.pick_rate()
    _rt68.get_rates = lambda: (_ for _ in ()).throw(_rt68.RatesError("x"))
    _p2 = budget.pick_rate()
finally: _rt68.get_rates = _og68
check("R68 budget 금리 고르기 도우미", _p1 == (4.1, "한국은행 주담대 평균금리 202610(접속 실패로 지난번 조회값)") and _p2[0] == _obr and _p2[1].startswith(f"기본값 {_obr:g}%(한국은행 조회 실패") and "--rate" in _p2[1])
_r = _run("watch.py", "--help"); check("R68 watch main 함수로 나눠도 --help 정상", _r.returncode == 0 and "watch.py add" in _r.stdout)

# R70: SKILL.md 다듬기 - 한 질문에 여러 항목 금지, HTML 태그 규칙 따로, 트리거 호가·월세·신혼
_s70 = (_root / "SKILL.md").read_text(encoding="utf-8")
check("R70 한 질문으로 받는 것도 하나", "한 질문으로 받는 것도 하나" in _s70)
check("R70 HTML 태그 규칙이 면책 줄과 분리", "1회\n- 대화 답장에는" in _s70 and ")(터미널" not in _s70)
check("R70 트리거 호가·월세·신혼부부", all(w in _s70.split("---")[1] for w in ("호가", "월세 사는데", "신혼부부")))
check("R70 어색한 「3~5만 (하나씩)」 없음", "3~5만 (" not in _s70)

# R71 스크립트 정확성: 뒤 거래가 없는 튀는 최근 거래는 확인 대기로 최고가에서 빼기 · 청약 공급 적은 미달 주택형 · 일부 미달 문구
_mk71 = lambda ym, d, p, f=10: {**_mk59(ym, d, p), "floor": f}
_sj71 = [_mk71("202604", 13, 95000), _mk71("202604", 18, 84000), _mk71("202605", 26, 91500), _mk71("202606", 3, 87500),
         _mk71("202609", 12, 90000), _mk71("202610", 3, 78500), _mk71("202610", 10, 89000), _mk71("202611", 21, 111000, 32)]
_t71, _l71, _w71 = _rt.peak_deal(_sj71)
check("R71 튀는 마지막 거래는 확인 대기로 뺌", _rt.deal_price(_t71) == 95000 and not _l71 and len(_w71) == 1)
check("R71 오르는 장 마지막 신고가는 그대로", not _rt.peak_deal(_rise59)[2])
_pb71 = _an.price_block(_sj71, [f"2026{m:02d}" for m in range(12, 0, -1)])
check("R71 analyze 최고가·peak_note 확인 대기", _pb71["peak"] == 95000 and "11억 1,000만" in _pb71.get("peak_note", "")
      and "뒤 거래" in _pb71["peak_note"] and _pb71["from_peak_pct"] > -10)
_s71 = _wt.summary_line({"area": "세종", "apt": "A", "size": 84}, _sj71)
check("R71 watch summary 확인 대기", "최고가 9.50억" in _s71 and "확인 전" in _s71)
_cr71 = [_c49("084.98A", 400, 30), _c49("158.9D", 1, 1), _c49("162.5C", 4, 1)]
check("R71 미달 소형 주택형은 공급 적음 안내에서 뺌", "158D 1세대" in _sb.small_supply_note(_cr71) and "162C" not in _sb.small_supply_note(_cr71))
_u71 = _sb.undersubscribed_note({"49A": 0.5, "59A": 1.6}, {"49A": 10, "59A": 30})
check("R71 일부 미달은 단지 전체 인기 낮음이라고 안 함", "49A 주택형은" in _u71 and "인기가 낮았던 단지" not in _u71)
check("R71 대부분 미달은 단지 인기 낮음", "인기가 낮았던 단지" in _sb.undersubscribed_note({"49A": 0.5, "59A": 1.6}, {"49A": 30, "59A": 10}))
# R72 대출·세금 최신성: 2027 종부세 14억·조정지역 일시적 2주택 2년이 문서·갈아타기 안내와 맞는지
_gl72 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R72 종부세 1주택 14억(2027년분) 반영", "14억 이하면 안 내고" in _gl72 and "공시가격 12억을 넘는 부분에만" not in _gl72)
check("R72 일시적 2주택 조정지역 2년 반영", "2년 안에 팔아야" in _gl72)
check("R72 loan_rules 세금 일정 노트", "14억" in budget.R.get("tax_note_2027", "") and "2년" in budget.R["tax_note_2027"])
check("R72 갈아타기 가정에 일시적 2주택 기한", any("2년" in x and "3년" in x for x in budget.sale_plan(90000, 20000, 0)["assumptions"]))
# R73 스크립트 정확성: 한글로 쓴 영문 브랜드(에스케이) · watch add 일부 이름은 실제 단지 이름으로 저장 · 최고가 제외 안내 괄호 하나
check("R73 '범어SK뷰'로 '범어에스케이뷰' 찾기", _rt.name_key("범어SK뷰") == _rt.name_key("범어에스케이뷰")
      and [n for n, c in _rt.match_complex([{"aptNm": "범어에스케이뷰"}, {"aptNm": "범어STX칸"}], "범어SK뷰")] == ["범어에스케이뷰"])
_it73 = {"area": "강릉", "apt": "아이파크", "size": 84}
_n73 = _wt.resolve_name(_it73, ["송정아이파크"], [("송정아이파크", 61), ("강릉오션시티아이파크", 2)])
check("R73 watch add 일부 이름 → 실제 이름·다른 후보", _it73["apt"] == "송정아이파크" and "강릉오션시티아이파크" in _n73)
_it73b = {"area": "마포구", "apt": "마포래미안푸르지오", "size": 84}
check("R73 정확한 이름이면 그대로", _wt.resolve_name(_it73b, ["마포래미안푸르지오"], [("마포래미안푸르지오", 9)]) == ""
      and _it73b["apt"] == "마포래미안푸르지오")
check("R73 최고가 제외 안내는 괄호 하나", _wt.peak_skip_text([1], [2]) == "(앞뒤 시세보다 15% 넘게 비싼 1건, 뒤 거래로 확인 전인 튀는 최근 거래 1건 뺌)"
      and _wt.peak_skip_text([], []) == "" and ")(" not in _wt.summary_line({"area": "세종", "apt": "A", "size": 84}, _sj71))
# R74 대화 품질: --price 없이는 max_price만(binding은 --price로) · 「뭐가 나아?」는 상황 단정 금지 · 한도는 변동금리 기준
_b74 = budget.report(types.SimpleNamespace(cash=15000, income=6000, debt_yearly=0, region="50110", first=True, price=None, rate=4.98, years=30))
check("R74 --price 없으면 binding 없음 → SKILL에 다시 돌리라고", "binding" not in _b74 and "`--price <max_price>`로 한 번 더" in skill)
check("R74 A vs B 질문은 상황 단정 금지", "단정하지 말고" in skill)
_gl74 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R74 용어집 한도는 변동금리 기준", "변동금리 기준(보수적)" in _gl74 and "단정하지 않는다" in _gl74)
# R75 결정 리포트 디자인: 평형 표기·모바일 비교표 판단 배지 줄바꿈·꼬리말 출처 단위 묶음
check("R75 후보 머리에 평형(R135 「약」 없이)", "전용 84㎡ (34평형)" in _html and "(약 34평형)" not in _html)
_m75 = _j.loads(_j.dumps(_spec)); _m75["candidates"][0]["analysis"]["area_m2"] = 114.98; _m75["candidates"][0]["analysis"].pop("pyeong_hint")
_h75 = render(_m75); check("R75 평형 없으면 생략·소수 면적", "전용 114.98㎡ · " in _h75 and "None" not in _h75)
_css75 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
check("R75 모바일 비교표 판단 배지 줄바꿈", ".cmp .verdict{white-space:normal" in _css75)
check("R75 꼬리말 출처 묶음", '<i class=sep>· </i>청약: 한국부동산원 청약홈</span>' in _html)
# R76 README·설치: 1~4단지 공통 이름은 이름을 바꾸지 않고 합쳐 봄(기준 건수와 이후 확인이 같은 단지들) · 일부 이름으로 remove · 업데이트는 폴더 바깥에서
_it76 = {"area": "마포구", "apt": "마포래미안푸르지오", "size": 84}
_n76 = _wt.resolve_name(_it76, ["마포래미안푸르지오4단지", "마포래미안푸르지오1단지"], [("마포래미안푸르지오4단지", 50), ("마포래미안푸르지오1단지", 40)])
check("R76 합쳐 보는 공통 이름은 그대로", _it76["apt"] == "마포래미안푸르지오" and "합쳐서" in _n76 and "1단지" in _n76)
_wl76 = [{"area": "은평구", "apt": "역촌센트레빌", "size": 84}, {"area": "강남구", "apt": "래미안대치팰리스", "size": 84}, {"area": "서초구", "apt": "래미안원베일리", "size": 84}]
_k, _g = _wt.remove_items(_wl76, "역촌센트레"); check("R76 remove 일부 이름 → 한 단지면 해제", [x["apt"] for x in _g] == ["역촌센트레빌"] and len(_k) == 2)
try: _wt.remove_items(_wl76, "래미안"); check("R76 remove 일부 이름 여러 단지 → 안내", False)
except SystemExit as e: check("R76 remove 일부 이름 여러 단지 → 안내", "여러 곳" in str(e) and "래미안원베일리" in str(e))
_up76 = _readme.split("### 업데이트")[1].split("### 지우기")[0]
check("R76 README 업데이트는 clone 폴더 바깥에서 그대로 복사됨", "cd k-realestate-skill" not in _up76
      and "cp -r k-realestate-skill/k-realestate ~/.claude/skills/" in _up76 and "k-realestate-skill\\k-realestate" in _up76)
# R77 용어·원칙: 국민주택채권(등기 때 매입, 즉시매도 할인만 부담)·부대비 0.7%가 budget과 같음·등기필정보·분양권 전매제한
_g77 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_c77 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_b77 = (_root / "scripts" / "budget.py").read_text(encoding="utf-8")
_bond77 = _g77.split("**국민주택채권")[1].split("\n\n")[0] if "**국민주택채권" in _g77 else ""
check("R77 용어에 국민주택채권(3.1%·2.6%·즉시매도)", all(k in _bond77 for k in ("3.1%", "2.6%", "즉시매도", "법무사")))
check("R77 채권 예시 숫자 = 8억 × 3.1%", "2,480만" in _bond77 and round(80000 * 0.031) == 2480)
check("R77 용어 부대비 0.7%·등기 0.15%가 budget과 같음", "0.7%" in _bond77 and "0.15%" in _bond77
      and budget.MISC_RATE == 0.007 and budget.REGISTRY_RATE == 0.0015)
check("R77 타임라인 채권·등기필정보", "국민주택채권" in _c77 and "등기필정보" in _c77 and "등기권리증 수령" not in _c77)
check("R77 분양권 전매제한", "전매제한" in _g77.split("**분양권")[1][:300])
# R78 에러·예외: 응답 도중 끊김 재시도·쓸 수 없는 캐시 폴더·원 단위로도 1000억 넘는 금액·음수 면적·'아파트' 붙인 이름 추천·watch 저장 실패
import http.client as _hc
_n78 = [0]
def _cut78(*a, **k): _n78[0] += 1; raise _hc.IncompleteRead(b"")
_o78s, _o78u = _cm.time.sleep, _cm.urllib.request.urlopen
_cm.time.sleep = lambda s: None; _cm.urllib.request.urlopen = _cut78
try: _cm._get("https://x/RTMSDataSvcAptTradeDev/get", {}); check("R78 응답 도중 끊김 → 한 줄", False)
except SystemExit as e: check("R78 응답 도중 끊김 → 재시도 후 한 줄", "접속하지 못했어요" in str(e) and _n78[0] == 3)
finally: _cm.time.sleep, _cm.urllib.request.urlopen = _o78s, _o78u
with _tf.TemporaryDirectory() as _d78:
    _ro78 = pathlib.Path(_d78) / "ro"; _ro78.mkdir(); _ro78.chmod(0o500)
    _oc78 = _cm.CACHE_DIR; _cm.CACHE_DIR = _ro78
    try: _cm.save_cache(_ro78 / "a.json", "{}"); check("R78 쓸 수 없는 캐시 폴더도 결과는 그대로", True)
    except Exception: check("R78 쓸 수 없는 캐시 폴더도 결과는 그대로", False)
    finally: _cm.CACHE_DIR = _oc78; _ro78.chmod(0o700)
    _ow78 = _wt.CFG; _wt.CFG = _ro78 / "sub" / "watch.json"; _ro78.chmod(0o500)
    try: _wt.save_items([]); check("R78 watch 저장 실패 → 한 줄", False)
    except SystemExit as e: check("R78 watch 저장 실패 → 한 줄", "관심 단지 목록을 저장하지 못했어요" in str(e))
    finally: _wt.CFG = _ow78; _ro78.chmod(0o700)
try: _cm.man("99999999999"); check("R78 원 단위로도 1000억 초과", False)
except Exception as e: check("R78 원 단위로도 1000억 초과 → e+ 표기 없이", "원 단위로 봐도" in str(e) and "e+" not in str(e))
try: _cm.man("300000000"); check("R78 3억 원 단위 안내 유지", False)
except Exception as e: check("R78 3억 원 단위 안내 유지", "30000 또는 3억" in str(e))
try: parse_area("-5"); check("R78 음수 면적", False)
except SystemExit as e: check("R78 음수 면적 → 0보다 큰", "0보다 큰" in str(e))
_rows78 = [{"aptNm": n} for n in ("현대아파트", "우성아파트", "래미안대치팰리스")]
check("R78 '아파트' 붙인 없는 이름에 아무 OO아파트를 권하지 않음", _rt.match_complex(_rows78, "존재안함아파트") == [])
check("R78 오타 이름은 여전히 추천", _rt.match_complex(_rows78, "래미안대치펠리스아파트")[0][0] == "래미안대치팰리스")
_sit79 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R79 범위 밖 「사도 돼?」를 되다·안 되다로 시작하지 않음", "「사도 돼요」「안 돼요」로 시작하지 않는다" in _sit79)
check("R79 빌라·오피스텔 대출 줄에 은행 사전심사", "사전심사가 최종" in _sit79.split("스크립트 범위 밖")[1][:1500])
check("R79 오피스텔 취득세·주택 수 한 줄(숫자 없이 위택스 확인)", "오피스텔이면" in _sit79 and "주택 수" in _sit79 and "위택스" in _sit79)
# R80 코드 품질: 함수로 나눈 것이 같은 결과를 내는지
_calls80 = []
_ocp80 = _sb.competition; _sb.competition = lambda no, *_: (_calls80.append(no), ({"84A": 2.0}, None, None))[1]
try:
    _n80a, _n80b = {"no": "1", "rank1": "2099-01-01"}, {"no": "2", "rank1": "2000-01-01"}
    _sb.attach_competition(_n80a, "2026-12-13"); _sb.attach_competition(_n80b, "2026-12-13")
    check("R80 접수 전 공고는 경쟁률 API를 부르지 않음", _calls80 == ["2"] and _n80a["competition_rank1"] == {}
          and "접수(2099-01-01) 전" in _n80a["competition_note"] and _n80b["competition_rank1"] == {"84A": 2.0} and "competition_note" not in _n80b)
finally: _sb.competition = _ocp80
_pa80 = [[{"median": 80000, "n6m": 3}, {"median": 95000, "n6m": 9}], [{"median": 85000, "n6m": 5}]]
check("R80 find.pick 예산 안 번갈아", _fd.pick(_pa80, 90000, 0.75, 84, 12) == [{"median": 80000, "n6m": 3}, {"median": 85000, "n6m": 5}])
_e80 = _fd.pick(_pa80, 70000, 0.9, 84, 12)
check("R80 find.pick 0곳이면 가까운 단지", _e80["results"] == [] and _e80["closest_above"][0]["median"] == 80000
      and _e80["closest_above"][0]["over_budget_pct"] == 14.3 and "예산 안 단지가 없어요" in _e80["note"])
_a80 = types.SimpleNamespace(cash=1, income=1, debt_yearly=0, price=None, sell_price=None, sell_loan=5, first=False, years=30, rate=None)
try: budget.check_args(_a80); check("R80 budget.check_args 매도가 없는 남은 대출", False)
except SystemExit as e: check("R80 budget.check_args 매도가 없는 남은 대출", "--sell-price" in str(e))
_a80.sell_loan = None; budget.check_args(_a80)
_tr80 = [{"aptNm": "현대", "umdNm": d} for d in ("압구정동", "압구정동", "잠실동")]
_m80 = _an.narrow(_tr80, "현대", [("현대", 3)])
check("R80 analyze.narrow 거래 많은 동", _m80[2] == "압구정동" and len(_m80[0]) == 2 and _m80[1] == ["현대"])
check("R80 analyze.narrow 없는 동 → None", _an.narrow(_tr80, "현대", [("현대", 3)], "역삼")[2] is None)
check("R80 analyze --size 단지명 없으면 사용법", _an.size_to_positional(["마포구", "--size", "84"]) == ["--help"]
      and _an.size_to_positional(["마포구", "래미안", "--size", "84"]) == ["마포구", "래미안", "84"])
check("R80 watch 얇은 래퍼 정리", not hasattr(_wt, "complex_rows") and not hasattr(_wt, "complex_rows_at") and hasattr(_wt, "complex_pick"))
# R81 새 기능: 청약 가점(주택공급에 관한 규칙 별표 1) - 항목별 점수표 경계, 기산일, 배우자 통장, 유주택, 입력 오류
import score as _sc81
from datetime import date as _d81
check("R81 무주택 점수표", [_sc81.homeless_score(y) for y in (0, 1, 7, 14, 15, 30)] == [2, 4, 16, 30, 32, 32] and _sc81.homeless_score(None) == 0)
check("R81 부양가족 점수표", [_sc81.dependents_score(n) for n in (0, 1, 3, 6, 9)] == [5, 10, 20, 35, 35])
check("R81 통장 점수표", [_sc81.account_score(m) for m in (0, 5, 6, 11, 12, 23, 24, 96, 179, 180, 300)] == [1, 1, 2, 2, 3, 3, 4, 10, 16, 17, 17])
check("R81 개월 수 경계", _sc81.months_between(_d81(2016, 3, 15), _d81(2017, 3, 14)) == 11 and _sc81.months_between(_d81(2016, 3, 15), _d81(2017, 3, 15)) == 12
      and _sc81.months_between(_d81(2020, 1, 1), _d81(2019, 1, 1)) == 0)
check("R81 기산일: 30세 전 혼인은 혼인일, 30세 뒤 혼인은 30세, 집 판 날이 더 늦으면 그날",
      _sc81.homeless_start(_d81(1990, 5, 1), _d81(2019, 10, 1)) == _d81(2019, 10, 1)
      and _sc81.homeless_start(_d81(1990, 5, 1), _d81(2022, 1, 1)) == _d81(2020, 5, 1)
      and _sc81.homeless_start(_d81(1990, 5, 1), None, _d81(2023, 2, 1)) == _d81(2023, 2, 1)
      and _sc81.add_years(_d81(1996, 2, 29), 30) == _d81(2026, 2, 28))
_c81 = _sc81.calc(_d81(1990, 5, 1), 2, _d81(2016, 3, 1), married=_d81(2019, 10, 1), on=_d81(2026, 12, 13))
check("R81 예시 43점(16+15+12)", _c81["total"] == 43 and [v["score"] for v in _c81["items"].values()] == [16, 15, 12] and "43점" in _c81["summary"])
_c81 = _sc81.calc(_d81(1998, 5, 1), 0, _d81(2025, 9, 1), on=_d81(2026, 12, 13))
check("R81 30세 전 미혼은 무주택 0점", _c81["items"]["무주택기간"]["score"] == 0 and _c81["total"] == 8 and any("30세" in n for n in _c81["notes"]))
_c81 = _sc81.calc(_d81(1985, 1, 1), 0, _d81(2016, 1, 1), spouse_since=_d81(2008, 1, 1), on=_d81(2026, 12, 13))
check("R81 배우자 통장 절반·3점까지·합계 17점까지", _c81["items"]["청약통장"]["spouse_bonus"] == 3 and _c81["items"]["청약통장"]["score"] == 15)
_c81 = _sc81.calc(_d81(1980, 1, 1), 3, _d81(2005, 1, 1), spouse_since=_d81(2005, 1, 1), on=_d81(2026, 12, 13))
check("R81 만점 84 넘지 않음", _c81["items"]["청약통장"]["score"] == 17 and _c81["total"] == 32 + 20 + 17)
_c239 = _sc81.calc(_d81(1990, 5, 1), 2, _d81(2010, 1, 1), spouse_since=_d81(2015, 1, 1), on=_d81(2026, 12, 14))["items"]["청약통장"]
check("R239 본인 17점이면 배우자 가점 0점으로 표시(실제 더한 점수)", _c239["own"] == 17 and _c239["spouse_bonus"] == 0 and _c239["score"] == 17)
_c81 = _sc81.calc(_d81(1980, 1, 1), 3, _d81(2005, 1, 1), own_home=True)
check("R81 유주택 → 가점제 아님", _c81["total"] is None and "추첨제" in _c81["note"])
_r = _run("score.py", "--birth", "1990-05", "--married", "2019-10", "--dependents", "2", "--account-since", "2016-03", "--date", "2026-12-13")
check("R81 score CLI 예시", _r.returncode == 0 and '"total": 43' in _r.stdout)
_r = _run("score.py", "--birth", "1990-13", "--dependents", "1", "--account-since", "2016-03")
check("R81 score 날짜 오류 한 줄", _r.returncode == 2 and "날짜를 못 읽었어요" in _r.stderr and "Traceback" not in _r.stderr)
_r = _run("score.py", "--birth", "1990-05", "--dependents", "1", "--account-since", "2099-01")
check("R81 score 미래 날짜 거절", _r.returncode == 2 and "뒤 날짜예요" in _r.stderr)
check("R81 SKILL·README에 score.py", "score.py" in skill and "score.py" in (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
      and "청약 가점 몇 점이야" in skill.split("---")[1])

# R82: SKILL 다듬기 - 감시 절은 situations로, 여유 크기, 전세 vs 매수 트리거, 질문 순서 일치
_sit82 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R82 SKILL 감시는 situations 포인터", "「관심 단지 감시」" in skill and "## 관심 단지 감시" in _sit82 and "watch.py add <지역>" in _sit82)
check("R82 SKILL 본문 17.5KB 이하(여유)", len(skill.encode("utf-8")) <= 17500)
check("R82 트리거 전세 vs 매수", "전세 살까 집 살까" in skill.split("---")[1])
check("R82 situations 기본 순서가 SKILL과 같음", "3 → 4 → 6 → 5 → 2 → 7 → 8" in skill and "3 → 4 → 6 → 5 → 2 → 7 → 8" in _sit82)

# R83: 스크립트 정확성 - 미성년 통장 가입기간 5년(2024-07 전 공고는 2년)까지만, 같은 최고가는 가장 최근 거래 날짜로
_D = _sc81.datetime.date
_c83 = _sc81.calc(_D(1995, 3, 1), 0, _D(2000, 1, 1), on=_D(2026, 12, 13))
check("R83 다섯 살 가입 통장은 미성년 5년만(17년 9개월)", _c83["items"]["청약통장"]["months"] == 213 and any("5년까지만" in n for n in _c83["notes"]))
_c83 = _sc81.calc(_D(1995, 3, 1), 0, _D(2000, 1, 1), on=_D(2024, 3, 1))
check("R83 2024-07 전 공고는 미성년 2년", _c83["items"]["청약통장"]["months"] == 144 and _c83["items"]["청약통장"]["score"] == 14)
_c83 = _sc81.calc(_D(1990, 5, 1), 2, _D(2016, 3, 1), married=_D(2019, 10, 1), on=_D(2026, 12, 13))
check("R83 성인 가입은 그대로", _c83["total"] == 43 and not any("19세" in n for n in _c83["notes"]))
_tie83 = [_mk59(ym, 1, p) for ym, p in (("202607", 43800), ("202608", 41500), ("202609", 41000), ("202610", 41400), ("202611", 42000), ("202612", 43800))]
check("R83 같은 최고가면 최근 거래", _rt.peak_deal(_tie83)[0]["ym"] == "202612")

# R84: 대출·세금 규칙 최신성 - 취득세 일시적 2주택도 조정대상지역끼리 2년, 3주택 이상 위험가중치 2.5배
check("R84 세금 노트에 취득세 일시적 2주택 2년", "취득세" in budget.R["tax_note_2027"] and "28조의5" in budget.R["tax_note_2027"])
check("R84 갈아타기 가정에 취득세 중과 기한", any("취득세" in x and "2년" in x for x in budget.sale_plan(90000, 20000, 0)["assumptions"]))
check("R84 위험가중치 노트에 3주택 2.5배", "2.5배" in budget.R["bank_capital_note"])
_g84 = (budget.SKILL_DIR / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R84 용어집 취득세 중과 일시적 2주택 기한", "모두 조정대상지역이면 2026-10-01 이후 산 집부터 2년" in _g84)

# R86: 대화 품질 - 집값 예측 질문에 지역만 있으면 동네 흐름대로(유명 단지 기억으로 고르기 금지), find 단지 이름 줄이지 않기
_sit86 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R86 예측 질문 지역만 있으면 동네 흐름·넓은 이름은 구 명시", "지역만 있으면 「동네 흐름」대로" in _sit86 and "「강남구 기준이에요」" in _sit86)
check("R86 동네 흐름 유명 단지 기억으로 고르지 않기", "유명 단지를 기억으로 골라 넣지 않는다" in _sit86)
check("R86 find 단지 이름 apt 그대로", "단지 이름은 결과(`apt`) 그대로" in skill)

# R87: 결정 리포트 디자인 - 모바일 그래프 축 안내 줄 분리, 근처 청약 줄 형태(글머리표 없음), 모바일 비교표 첫 칸 넓힘
_css87 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
check("R87 모바일 그래프 점선 안내는 축 아래 한 줄", "order:3;flex-basis:100%" in _css87)
check("R87 근처 청약 글머리표 없이 줄로", ".plain{list-style:none" in _css87)
check("R87 모바일 비교표 첫 칸 31%", ".cmp th:first-child{width:31%}" in _css87)
_rp87 = (_root / "scripts" / "report.py").read_text(encoding="utf-8")
check("R87 청약 메모는 이름과 따로 흐리게", 'E(s["name"])}</b><span>' in _rp87)
check("R87 예시 청약 경쟁률 표기", "경쟁률 10:1" in (_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))

# R88 README·설치 경험: 목차 링크·한계/판단 목록 모양·지역 수·score 도움말 한국어
import re as _r88, json as _j88, subprocess as _sp88
_rm = (_root.parent / "README.md").read_text(encoding="utf-8")
_heads = {h.strip().lower().replace(" ", "-").translate(str.maketrans("", "", "().,·")) for h in _r88.findall(r"^#{2,3} (.+)$", _rm, _r88.M)}
_toc = _r88.findall(r"\]\(#([^)]+)\)", _rm.split("## 빠른 시작")[0])
check("R88 README 목차 링크가 실제 제목", _toc and all(a.replace("(", "").replace(")", "") in _heads for a in _toc))
def _sec(name): return _rm.split(f"## {name}\n", 1)[1].split("\n## ", 1)[0].split("\n### ", 1)[0]
check("R88 README 한계·판단 목록 모두 글머리표", all(l.startswith("- ") for n in ("한계", "어떻게 판단하나요") for l in _sec(n).splitlines() if l.strip()))
_sgg88 = _j88.loads((_root / 'data' / 'sgg.json').read_text(encoding='utf-8'))
check("R88 README 지역 수(R292: 부모 시 제외)", f"{sum(1 for v in _sgg88.values() if not any(w != v and w.startswith(v + ' ') for w in _sgg88.values()))}곳" in _rm)
_sh = _sp88.run([sys.executable, str(_root / "scripts" / "score.py"), "--help"], capture_output=True, text=True).stdout
check("R88 score 도움말 영어 대문자 없음", "--birth 년-월" in _sh and not _r88.search(r"--[a-z-]+ [A-Z_]{3,}", _sh))

# R90 에러·예외 처리: 단위 붙인 숫자(2명·30년·4.5%), score 날짜(1990년 5월·연도만·생년보다 앞), watch 띄어쓴 이름·면적 빠짐·--옵션
import subprocess as _sp90
sys.path.insert(0, str(_root / "scripts"))
from common import count as _c90, num as _n90
check("R90 count 단위", _c90("2명") == 2 and _c90("30년") == 30 and _c90("3개") == 3)
check("R90 num %", _n90("4.5%") == 4.5)
def _run90(*a, home=None):
    env = dict(_os.environ, **({"HOME": home} if home else {}))
    r = _sp90.run([sys.executable, *a], capture_output=True, text=True, env=env, cwd=str(_root / "scripts"))
    return r.returncode, r.stdout + r.stderr
_sc = [str(_root / "scripts" / "score.py")]
_rc, _o = _run90(*_sc, "--birth", "1990년 5월", "--dependents", "2명", "--account-since", "2016-03", "--date", "2026-12-13")
check("R90 score 1990년 5월·2명", _rc == 0 and '"total": 41' in _o)
_rc, _o = _run90(*_sc, "--birth", "1990", "--dependents", "2", "--account-since", "2016-03")
check("R90 score 연도만이면 월까지 안내", _rc == 2 and "월까지 넣어 주세요" in _o)
_rc, _o = _run90(*_sc, "--birth", "1990-05", "--dependents", "2", "--account-since", "1980-03")
check("R90 score 통장 가입일이 생년보다 앞", _rc == 2 and "생년월(1990-05)보다 앞" in _o)
_rc, _o = _run90(str(_root / "scripts" / "find.py"), "--max", "9억", "--areas", "마포구", "--min-ratio", "75%", "--top", "0")
check("R90 find --min-ratio 75% 받음", "--top은 1 이상" in _o)
import tempfile as _tf90
_h90 = _tf90.mkdtemp()
_w = str(_root / "scripts" / "watch.py")
_rc, _o = _run90(_w, "add", "마포구", "마포래미안푸르지오", home=_h90)
check("R90 watch add 면적 빠짐 안내", _rc == 1 and "전용면적(㎡)이 빠졌어요" in _o)
_rc, _o = _run90(_w, "summary", "--x", home=_h90)
check("R90 watch --옵션 거절", _rc == 1 and "--옵션이 없어요: --x" in _o)
_wsrc = (_root / "scripts" / "watch.py").read_text(encoding="utf-8")
from analyze import split_words as _wt_split
check("R90 watch add 띄어쓴 단지 이름 합침", _wt_split(["마포구", "마포", "래미안", "푸르지오", "84"]) == ["마포구", "마포 래미안 푸르지오", "84"])

# R91: 대화 품질 - 「많이 빠졌다며」는 72개월로 고점 포함, 최고가 대비엔 언제인지, LTV만 말해도 사전심사
_sit91 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R91 빠졌다 질문은 --months 72", "--months 72" in _sit91 and "peak_when" in _sit91)
check("R91 SKILL 최고가 대비에 peak_when", "price.peak_when" in skill)
check("R91 SKILL LTV만 말해도 사전심사", "LTV·규제 비율만 말한 답장에도" in skill)

# R92: 코드 품질 - find 겹친 지역 한 번만, budget·find main 함수, 함수 안 import 정리, DSR 한도 도우미
from find import area_hits as _ah92
_h = _ah92(["수원", "수원 영통", "마포구", "마포구"])
check("R92 find 겹친 지역은 한 번만", [len(x) for x in _h] == [4, 1] and sum(len(x) for x in _h) == len({c for x in _h for c, _ in x}))
import types as _ty92
_a92 = _ty92.SimpleNamespace(income=9000, debt_yearly=0, rate=4.2, years=30)
check("R92 budget dsr_cap = max_principal_by_dsr", budget.dsr_cap(_a92) == budget.max_principal_by_dsr(9000, 0, 4.2, 30))
check("R92 budget·find main 함수", callable(getattr(budget, "main", None)) and callable(getattr(_fd42, "main", None)))
for _f92 in ("score.py", "common.py", "watch.py"):
    _s92 = (_root / "scripts" / _f92).read_text(encoding="utf-8")
    check(f"R92 {_f92} 함수 안 import 없음", not any(l.startswith(("        import ", "    import ")) for l in _s92.splitlines()))

# R93 실거래 신고 지연: 신고 기한 안 달은 빼고 거래량 비교
import datetime as _d93
check("R93 12/13이면 11·12월이 신고 기한 안", _rt.pending_months(_d93.date(2026, 12, 13)) == ["202612", "202611"])
check("R93 12/31이면 12월만", _rt.pending_months(_d93.date(2026, 12, 31)) == ["202612"])
check("R93 1/5이면 1월·작년 12월", _rt.pending_months(_d93.date(2026, 1, 5)) == ["202601", "202512"])
_t93 = _d93.date(2026, 12, 13); _ms93 = _rt.months_back(36, _t93)
_rows93 = [{"ym": m} for m in _ms93[2:8] for _ in range(1)] + [{"ym": m} for m in _ms93[8:14] for _ in range(2)]
_v93 = _an.volume_block(_rows93, _ms93, _t93)
check("R93 settled는 신고 끝난 5~10월 vs 그 전 6개월", _v93["settled"]["months"] == "2026.05~2026.10"
      and _v93["settled"]["last6m"] == 6 and _v93["settled"]["prev6m"] == 12 and _v93["settled"]["change_pct"] == -50.0)
check("R93 note에 신고 기한 달·비교 기간", "2026.11·2026.12" in _v93["note"] and "2026.05~2026.10" in _v93["note"])
check("R93 기존 last6m 유지(호환)", _v93["last6m"] == 4 and _v93["prev6m"] == 10)
check("R93 0건이면 -100%(빈 값 아님)", _an.volume_block([{"ym": m} for m in _ms93[8:14]], _ms93, _t93)["settled"]["change_pct"] == -100.0)
check("R93 6개월만 모으면 settled 비교 없음·note 짧게", _an.volume_block([], _rt.months_back(6, _t93), _t93)["settled"]["change_pct"] is None
      and "비교했어요" not in _an.volume_block([], _rt.months_back(6, _t93), _t93)["note"])
import report as _rp93
check("R93 리포트 거래량 칸에 신고 끝난 달 기준", "신고 끝난" in _rp93.vol_sub(_v93) and "-50.0%" in _rp93.vol_sub(_v93) and "신고 끝난" not in _rp93.vol_sub({"prev6m": 3}))
check("R93 SKILL에 volume.settled 안내", "volume.settled" in skill)

# R94: SKILL.md 다듬기 - 빈 태그도 금지, 고르는 보기에 기본 선택 금지, 트리거(고점 대비·복비·외국인)
_s94 = (_root / "SKILL.md").read_text(encoding="utf-8")
_d94 = re.search(r"^description: (.*)$", _s94, re.M).group(1)
check("R94 답장 HTML 빈 태그도 금지·출처 줄 평문", "빈 태그도" in _s94 and "출처 줄도 평문" in _s94)
check("R94 단지 고르는 보기에 기본 선택 금지", "기본 선택(「1번으로 볼게요」)을 달지 않는다" in _s94)
check("R94 트리거 고점 대비·복비·외국인", all(w in _d94 for w in ("고점 대비", "복비", "외국인")))
check("R94 지역 이름 안내가 regions.md 항목과 맞음", "여러 도시에 있는 구 이름" in _s94 and "구가 있는 시" in _s94)

# R95: 스크립트 정확성 - 전세가율은 새 계약 우선(갱신 5% 상한이 시세를 끌어내림), 월 상환은 실제 빌리는 돈(borrow) 기준
_ms95 = _rt.months_back(6)
def _j95(dep, kind): return {"aptNm": "가", "umdNm": "동", "excluUseAr": "84.9", "deposit": f"{dep:,}", "monthlyRent": "0",
                             "contractType": kind, "ym": _ms95[1], "dealYear": _ms95[1][:4], "dealMonth": str(int(_ms95[1][4:])), "dealDay": "1"}
_jb95 = _an.jeonse_block([_j95(50000, "신규"), _j95(52000, "신규"), _j95(40000, "갱신"), _j95(41000, "갱신")], {"가"}, 84, 100000, _ms95)
check("R95 전세 새 계약 2건 이상이면 갱신 빼고 중위", _jb95["jeonse_median"] == 51000 and _jb95["n"] == 2 and _jb95["renewals_excluded"] == 2)
_jb95b = _an.jeonse_block([_j95(50000, "신규"), _j95(40000, "갱신")], {"가"}, 84, 100000, _ms95)
check("R95 새 계약 1건뿐이면 섞고 basis_note", _jb95b["n"] == 2 and "갱신 계약 1건" in _jb95b.get("basis_note", ""))
_a95 = types.SimpleNamespace(cash=20000, income=6000, debt_yearly=0, region="50110", first=False, price=10000,
                             rate=4.98, years=30, sell_price=None, sell_loan=None)
_b95 = budget.report(_a95)
check("R95 현금으로 충분하면 borrow 0·월 상환 0(한도는 따로)", _b95["borrow"] == 0 and _b95["monthly_payment"] == 0 and _b95["loan_limit"] == 7000)
check("R95 리포트 월 상환 칸에 빌리는 돈", "대출 없이" in _rp93.borrow_text(_b95) and "3억 빌릴 때" in _rp93.borrow_text({"borrow": 30000})
      and _rp93.borrow_text({}) == "")
check("R95 SKILL에 jeonse.basis_note", "jeonse.basis_note" in skill)

# R96: 6~9억 취득세율은 소수점 넷째 자리까지(지방세법 11조 1항 8호 나목), 외국인 토허 기간
check("R96 7억 세율 0.0167", budget.acq_tax_rate(70000) == 0.0167)
check("R96 8억 세율 0.0233", budget.acq_tax_rate(80000) == 0.0233)
check("R96 7.5억 세율 0.02", budget.acq_tax_rate(75000) == 0.02)
check("R96 7억 취득세 1169만", budget.acq_detail(70000)["취득세"] == 1169)
check("R96 경계 6억 1%·9억 3%", budget.acq_tax_rate(60000) == 0.01 and budget.acq_tax_rate(90000) == 0.03)
_sit96 = pathlib.Path(budget.__file__).resolve().parent.parent.joinpath("rules/situations.md").read_text()
check("R96 외국인 토허 기간 2027-08-25", "2027-08-25" in _sit96 and "2027-08-25" in budget.R["foreign_permit_note"])

# R97: watch add 띄어 쓴 지역(창원 성산구)·같은 이름 단지 여러 동이면 동 고정(--dong)·같은 구 다른 표기 중복, 청약 경쟁률 10곳 넘는 공고·접수 당일
check("R97 watch add 띄어 쓴 지역 합치기", _wt.split_add_args(["창원", "성산구", "대동", "84"]) == ["창원 성산구", "대동", "84"]
      and _wt.split_add_args(["서울", "중구", "남산", "타운", "59"]) == ["서울 중구", "남산 타운", "59"])
check("R97 지역 아닌 낱말은 단지 이름으로", _wt.split_add_args(["마포구", "마포", "래미안", "푸르지오", "84"]) == ["마포구", "마포 래미안 푸르지오", "84"])
check("R97 같은 구 다른 표기는 이미 감시 중", _wt.already_watching([{"area": "노원구", "apt": "가", "size": 59}], {"area": "서울 노원구", "apt": "가", "size": 59})
      and not _wt.already_watching([{"area": "노원구", "apt": "가", "size": 59, "dong": "상계동"}], {"area": "노원구", "apt": "가", "size": 59, "dong": "중계동"}))
check("R97 동 고정은 이름표·기준 키에", _wt.label({"area": "성산구", "apt": "대동", "size": 84, "dong": "사파동"}) == "성산구 대동(사파동) 84㎡"
      and _wt.state_key({"area": "a", "apt": "b", "size": 84}) == "a|b|84" and _wt.state_key({"area": "a", "apt": "b", "size": 84, "dong": "c"}) == "a|b|84|c")
_ocp97 = (_wt.locate_complex, _wt.collect)
def _r97(dong, amt="40,000"): return {"aptNm": "대동", "umdNm": dong, "excluUseAr": "84.9", "dealYear": "2026", "dealMonth": "1", "dealDay": "1",
                                      "floor": "3", "dealAmount": amt, "dealingGbn": "중개거래", "ym": "202601", "cdealType": ""}
try:
    _wt.locate_complex = lambda a, b: ("48123", "")
    _wt.collect = lambda kind, code, n: [_r97("상남동"), _r97("상남동"), _r97("사파동", "60,000")]
    _cp97 = _wt.complex_pick({"area": "성산구", "apt": "대동", "size": 84})
    _cp97b = _wt.complex_pick({"area": "성산구", "apt": "대동", "size": 84, "dong": "사파"})
    try: _wt.complex_pick({"area": "성산구", "apt": "대동", "size": 84, "dong": "없는동"}); _bad97 = False
    except ValueError as e: _bad97 = "거래 있는 동: 사파동, 상남동" in str(e)
finally: _wt.locate_complex, _wt.collect = _ocp97
check("R97 거래 많은 동 + 다른 동 목록", len(_cp97[1]) == 2 and _cp97[4] == ["사파동"])
check("R97 --dong 사파 → 사파동만", len(_cp97b[1]) == 1 and _cp97b[1][0]["umdNm"] == "사파동")
check("R97 없는 동이면 있는 동 안내", _bad97)
_od97 = io.StringIO()
with contextlib.redirect_stderr(_od97):
    try: _wt.main(["add", "마포구", "가", "84", "--dong"]); _dm97 = ""
    except SystemExit as e: _dm97 = str(e)
check("R97 --dong 값 빠지면 안내", "--dong 뒤에 동 이름" in _dm97)
check("R97 청약 접수 당일 문구", "오늘이 1순위 접수일" in competition_note("2026-12-13", "2026-12-13"))
_onot97 = _sb.notices
try:
    _sb.notices = lambda w, m: [{"name": f"단지{i}", "rank1": "2099-01-01", "no": str(i)} for i in range(12)]
    _o97 = io.StringIO()
    with contextlib.redirect_stdout(_o97): _sb.main(["서울"])
finally: _sb.notices = _onot97
import json as _js97
_out97 = _js97.loads(_o97.getvalue())
check("R97 경쟁률 10곳 넘는 공고도 비어 있는 이유", "10곳까지만" in _out97[10]["competition_note"] and "10곳까지만" in _out97[11]["competition_note"]
      and "접수(2099-01-01) 전" in _out97[9]["competition_note"])

# R98 평형 안 정하면 거래 많은 평형 + 안내, 매수 시점 상황 규칙
_src98 = open(_os.path.join(_os.path.dirname(__file__), "..", "k-realestate", "scripts", "analyze.py"), encoding="utf-8").read()
_sit98 = open(_os.path.join(_os.path.dirname(__file__), "..", "k-realestate", "rules", "situations.md"), encoding="utf-8").read()
check("R98 평형 안 정하면 거래 많은 평형", _an.pick_area([{"excluUseAr": "59.9"}, {"excluUseAr": "84.9"}, {"excluUseAr": "84.9"}], None)[0] == 84)
check("R98 area_auto_note 키·SKILL·README", '"area_auto_note"' in _src98 and "area_auto_note" in skill and "area_auto_note" in open(_os.path.join(_os.path.dirname(__file__), "..", "README.md"), encoding="utf-8").read())
check("R98 매수 시점 규칙(사전심사·2%p 풀이)", "## 매수 시점" in _sit98 and "사전심사" in _sit98.split("## 매수 시점")[1].split("## ")[0]
      and "퍼센트포인트" in _sit98 and "매수 시점" in skill)

# R100 README·설치: Claude Code에게 설치 맡기기(빠른 시작 맨 위), README 안 앵커 전부 실제 제목, 설치된 스킬 안에서 README 대신 rules/setup.md
import re as _r100
_rm100 = (_root.parent / "README.md").read_text(encoding="utf-8")
_qs100 = _rm100.split("## 빠른 시작\n", 1)[1].split("\n## ", 1)[0]
check("R100 빠른 시작 맨 위가 Claude에게 설치 맡기기", _qs100.lstrip().startswith("### 가장 쉬운 방법: Claude Code에게 맡기기")
      and "k-realestate-skill 이거 설치해 줘" in _qs100.split("### 직접 설치하기")[0] and "직접 해야 하는 건 인증키 받기뿐" in _qs100)
_slug100 = {_r100.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in _r100.findall(r"^#{2,4} (.+)$", _rm100, _r100.M)}
_bad100 = [a for a in _r100.findall(r"\]\(#([^)]+)\)", _rm100) if a not in _slug100]
check("R100 README 안 링크(#)가 모두 실제 제목", not _bad100)
_setup100 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
_apis100 = _r100.findall(r"^\s*\| 필수 \| ([^|]+) \|", _rm100, _r100.M)
check("R100 setup.md에 README 필수 API 4개 이름", len(_apis100) == 4 and all(a.strip() in _setup100 for a in _apis100))
_shipped100 = [f for f in (_root).rglob("*") if f.suffix in (".md", ".py") and "__pycache__" not in f.parts]
check("R100 설치되는 파일은 `README.md`를 열라고 하지 않음(스킬 폴더에 없음)", not [f.name for f in _shipped100 if "`README.md`" in f.read_text(encoding="utf-8")]
      and "rules/setup.md" in skill)
_inst100 = _qs100.split("### 직접 설치하기")[0]
check("R100 Claude 설치 순서: 받기 실패면 안 지움·링크면 묻기·ZIP·키 다시 적지 않기", "if [ -d k-realestate-skill/.git ]" in _inst100
      and "fi && mkdir -p ~/.claude/skills && rm -rf" in _inst100 and "->" in _inst100 and "main.zip" in _inst100 and "다시 적지 않아요" in _inst100)
check("R100 업데이트·설치 clone은 홈 폴더", _rm100.count("cd ~\ngit clone") == 1 and _rm100.count('git clone https://github.com/jinnyjiinlee/k-realestate-skill.git "$HOME\\k-realestate-skill"') == 1 and _rm100.count('git -C "$HOME\\k-realestate-skill" pull') == 1 and "cd ~ && git -C k-realestate-skill pull && rm -rf" in _rm100)

# R102 에러·예외: 뜻으로 헷갈린 옵션(--budget·--region) 안내가 「빠졌어요」보다 먼저, 위치 인자 옵션화, 조사, watch check·add 1개, 부양가족 상한
with _tf.TemporaryDirectory() as _h102:
    _r = _run("find.py", "--budget", "80000", "--areas", "마포구", home=_h102)
    check("R102 find --budget → 모르는 옵션 + --max 안내", _r.returncode == 2 and _r.stderr.startswith("모르는 옵션이에요: --budget. 혹시 --max인가요?")
          and "빠진 걸로 나와요: --max" in _r.stderr)
    _r = _run("find.py", "--max", "9억", "--region", "마포구", home=_h102)
    check("R102 find --region → --areas 안내", "혹시 --areas인가요?" in _r.stderr)
    _r = _run("find.py", "--max", "9억", "--areas", "-", "--min", "0.8", "--top", "x", home=_h102)
    check("R102 줄인 옵션(--min)은 모르는 옵션 아님", "모르는 옵션" not in _r.stderr)
    _r = _run("subscription.py", "--region", "서울", home=_h102)
    check("R102 subscription --region → 옵션 없이", "옵션 없이 그대로" in _r.stderr and _r.returncode != 0)
    _r = _run("analyze.py", "--region", "마포구", "--apt", "래미안", home=_h102)
    check("R102 analyze --region --apt → 옵션 없이", "옵션 없이 그대로" in _r.stderr and "Traceback" not in _r.stderr)
    _r = _run("budget.py", "--cash", "3억", "--income", "-100", home=_h102)
    check("R102 budget 음수 문구(는 조사 없음)", "--income 값은 0 이상으로" in _r.stderr)
    _r = _run("watch.py", "check", home=_h102)
    check("R102 watch check = 기본 확인", "모르는 명령" not in _r.stderr and "감시 중인 단지가 없어요" in _r.stderr)
    _r = _run("watch.py", "add", "마포구", home=_h102)
    check("R102 watch add 지역만 → 빠진 것 안내", "단지 이름과 전용면적" in _r.stderr)
    _r = _run("score.py", "--birth", "1990-03", "--dependents", "99", "--account-since", "2015-01", home=_h102)
    check("R102 부양가족 99명 거절", _r.returncode == 2 and "0~20명" in _r.stderr)
check("R102 doctor 지난 금리는 표시", "지난번에 받아 둔 값" in (_root / "scripts" / "doctor.py").read_text(encoding="utf-8"))

_sit103 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R103 가격 있는 필요 현금은 cash_needed까지", "사용자가 물은 건 집값까지 합친 현금" in _sit103 and "`cash_needed`를 나란히" in _sit103)
check("R103 갭투자 그 밖 수도권은 주담대 없이", "「그 밖의 규제지역」 칸을 만들지 않는다" in _sit103 and "주담대 없이 전세금과 내 돈으로만" in _sit103)
_lr103 = _j.loads((_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
check("R103 규제지역=허가구역 목록 일치", all(k in _lr103["regulated_note"] and k in _lr103["land_permit_note"] for k in ("서울 전역", "경기 12곳", "동탄", "기흥", "구리")))

check("R103 brokerage_cap 6억=264만(상한, 부가세 포함)", budget.brokerage_fee(60000) == 264 and '"brokerage_cap"' in (_root / "scripts" / "budget.py").read_text(encoding="utf-8") and "brokerage_cap" in skill and "brokerage_cap" in _readme)

# R104 코드 품질: 한 실행 안 같은 달 다시 안 읽기·오류는 기억 안 함·watch/budget 도우미
_calls104 = []
def _fake104(kind, code, ym):
    _calls104.append(ym)
    if code == "ERR": raise SystemExit("끊김")
    return [{"aptNm": "가", "ym": ym}]
_of104 = _rt.fetch; _rt.fetch = _fake104
try:
    _rt.collect("trade", "R104", 12); _n12 = len(_calls104)
    _rows104 = _rt.collect("trade", "R104", 36)
    _err104 = 0
    for _ in range(2):
        try: _rt.collect("trade", "ERR", 1)
        except SystemExit: _err104 += 1
finally: _rt.fetch = _of104; [_rt._FETCHED.pop(k) for k in list(_rt._FETCHED) if k[1] in ("R104", "ERR")]
check("R104 12개월 뒤 36개월은 새 24달만 받음", _n12 == 12 and len(_calls104) == 36 + 2 and len(_rows104) == 36)
check("R104 받다 실패한 달은 기억 안 하고 다시 시도", _err104 == 2 and _calls104[-2:] == _calls104[-1:] * 2)
check("R104 watch 억 표기 이름 분리(eok_dec)", _wt.eok_dec(153800) == "15.38억" and not hasattr(_wt, "eok"))
_b104 = [{"dealYear": "2026", "dealMonth": m, "dealDay": "1", "ym": f"20260{m}", "dealingGbn": g} for m, g in (("3", "중개거래"), ("1", "중개거래"), ("2", "직거래"))]
check("R104 brokered = 중개거래만 날짜순", [r["dealMonth"] for r in _wt.brokered(_b104)] == ["1", "3"])
check("R104 is_tight = 수도권 또는 규제지역", budget.is_tight("11440") and budget.is_tight("41220") and not budget.is_tight("48123"))
_a104 = types.SimpleNamespace(cash=30000, income=9000, debt_yearly=0, region="11440", first=False, price=90000, rate=4.0, years=30,
                              sell_price=None, sell_loan=None)
check("R104 price_check 키가 report에 그대로", set(budget.price_check(_a104, "11440")) <= set(budget.report(_a104, "마포구"))
      and "cash_needed" in budget.report(_a104, "마포구"))

# R105 새 기능: 전세 새 계약 월별 흐름(jeonse.monthly)·리포트 매매 그래프 아래 전세 띠
_ms105 = ["202612", "202611", "202610", "202609"]
_r105 = lambda ym, dep, kind="신규", apt="가", rent="0", ar="84.9": {"ym": ym, "aptNm": apt, "umdNm": "동", "excluUseAr": ar,
                                                                   "deposit": f"{dep:,}", "monthlyRent": rent, "contractType": kind}
_fr105 = _an.fresh_jeonse([_r105("202612", 50000), _r105("202612", 52000), _r105("202612", 40000, "갱신"), _r105("202611", 30000, rent="100"),
                            _r105("202610", 48000, apt="나"), _r105("202609", 47000, ar="59.9"), _r105("202609", 46000)], {"가"}, 84)
_jm105 = _an.jeonse_monthly(_fr105, _ms105)
check("R105 전세 월별 중위: 새 계약·같은 단지·같은 평형·월세 0만, 오래된 달부터",
      [m["median"] for m in _jm105] == [46000, None, None, 51000] and [m["ym"] for m in _jm105] == list(reversed(_ms105)))
check("R105 전월세는 12개월 받음", _an.JEONSE_LINE_MONTHS == 12)
_mm105 = [{"ym": f"2026{k:02d}", "median": 200000 + k * 1000, "n": 2} for k in range(1, 13)]
_jj105 = [{"ym": f"2026{k:02d}", "median": (100000 + k * 500 if k >= 6 and k != 9 else None), "n": 1} for k in range(1, 13)]
_sv105 = spark(_mm105, jeonse=_jj105)
_ms12 = [f"2026{k:02d}" for k in range(12, 0, -1)]
_tr105 = _an.jeonse_trend([_r105("202601", 100000), _r105("202602", 104000), _r105("202603", 90000), _r105("202611", 110000), _r105("202612", 112000)], _ms12)
check("R105 전세 흐름은 앞 3달 vs 최근 3달 중위(새 계약)", _tr105 == {"from": 100000, "to": 111000, "change_pct": 11.0, "n_from": 3, "n_to": 2,
      "from_months": "2026.01~2026.03", "to_months": "2026.10~2026.12"})
check("R105 한쪽 1건이면 흐름 안 냄", _an.jeonse_trend([_r105("202601", 1), _r105("202602", 1), _r105("202612", 2)], _ms12) is None
      and _an.jeonse_trend([], _ms12[:6]) is None)
check("R105 전세 띠: 흐름 문구·없으면 마지막 달", "2026.01~2026.03 10억</span> <span class=\"nw\">→ 2026.10~2026.12 11억 1,000만 (+11.0%)" in spark(_mm105, jeonse=_jj105, jtrend=_tr105)
      and "마지막 달 10억 6,000만 (2026.12)" in _sv105)
check("R105 전세 띠: 같은 가로축·점선 안내", 'class="jstrip"' in _sv105
      and "M300.0" not in _sv105 and "점선은 거래가 없던 달" in _sv105)
check("R105 전세 1점 이하·없으면 띠 없음", 'jstrip' not in spark(_mm105, jeonse=_jj105[:6]) and 'jstrip' not in spark(_mm105))
check("R105 전세 띠는 매매 눈금을 바꾸지 않음", spark(_mm105, jeonse=_jj105).split('class="jstrip"')[0] == spark(_mm105).split("</svg></div>")[0] + "</svg></div><div ")
check("R105 예시 리포트에 전세 띠 2개", _html.count('class="jstrip"') == 2 and ".spark .jstrip" in (_root / "templates" / "report.css").read_text(encoding="utf-8"))

# R106: SKILL.md 다듬기 - 후보 보기 끝은 「다른 곳」, 동끼리 같은 평형, 트리거, situations 제목 일치
_s106 = (_root / "SKILL.md").read_text(encoding="utf-8")
_d106 = re.search(r"^description: (.*)$", _s106, re.M).group(1)
check("R106 단지·지역 후보 보기 끝은 다른 곳", "끝을 「다른 곳」으로" in _s106)
check("R106 동끼리 견줄 땐 같은 평형", "59㎡와 84㎡를 한 표에 섞지" in _s106)
check("R106 트리거 가격 적정·등기부", "이 가격 비싼 거야?" in _d106 and "등기부등본" in _d106 and len(_d106) <= 1024)
check("R106 필요 현금 제목이 가격 있는 경우와 맞음", "가격·지역이 아직 없을 때" not in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
check("R106 손계산 금지는 한 곳에", _s106.count("손계산") == 1 and _s106.count("다시 계산하지") == 0)

# R107 스크립트 정확성: 전세 월별은 받은 12개월만(밖의 달을 n 0으로 적지 않음), 지역 오타면 candidates에 짐작 이름
_ms107 = _rt.months_back(36)
_jm107 = _an.jeonse_monthly([], _ms107)
check("R107 전세 월별은 최근 12개월만", len(_jm107) == 12 and _jm107[-1]["ym"] == _ms107[0] and _jm107[0]["ym"] == _ms107[11])
try: resolve_sgg("마표구"); _e107 = None
except AmbiguousRegion as e: _e107 = e
check("R107 지역 오타 candidates = 혹시 이름", _e107 is not None and _e107.names == ["서울특별시 마포구"] and "혹시 서울특별시 마포구" in str(_e107))
_o107 = io.StringIO()
with contextlib.redirect_stdout(_o107):
    try: _rt.exit_ambiguous(_e107)
    except SystemExit as e: _c107 = e.code
check("R107 exit_ambiguous JSON에 후보 이름", _c107 == 2 and _j.loads(_o107.getvalue())["candidates"] == ["서울특별시 마포구"])
try: resolve_sgg("중구"); _e107b = None
except AmbiguousRegion as e: _e107b = e
check("R107 겹치는 구는 후보 그대로", _e107b is not None and "서울특별시 중구" in _e107b.names and len(_e107b.names) >= 5)
_r108 = budget.report(ns(cash=30000, income=8000, region="11440", first=True, price=60000)).get("acq_relief_note", "")
check("R108 생애최초 감면 3년 안 매각·임대 추징 안내", "3년 안에" in _r108 and "다시 내요" in _r108)
check("R108 loan_rules·용어집 추징 조건 일치", "산 날부터 3년 안에" in budget.R["acq_relief_note"] and "산 날부터 3년 안에" in _gt)
check("R108 일반 매수(생애최초 아님)엔 감면 안내 없음", "acq_relief_note" not in budget.report(ns(cash=30000, income=8000, region="11440", first=False, price=60000)))

# R109 스크립트 정확성: 거래 없는 평형은 watch 등록 안 함(거래 있는 평형 안내), 15개월 미만이면 지역 흐름 complexes도 None
_m109 = _wt.no_size_msg({"area": "강남구", "apt": "은마", "size": 300}, [_ex47("76.79")] * 3 + [_ex47("84.43")] * 2)
check("R109 watch 거래 없는 평형 안내", "300㎡ 거래가 없어요" in _m109 and "76㎡ 3건, 84㎡ 2건" in _m109 and "add 강남구 은마 76" in _m109)
check("R109 watch add 거래 없는 평형은 등록 안 함", "raise ValueError(no_size_msg(" in (_root / "scripts" / "watch.py").read_text(encoding="utf-8"))
check("R109 15개월 미만이면 지역 흐름 complexes None", _an.region_block([], _rt.months_back(3))["complexes"] is None)

# R110: 동네 흐름 결론은 region_trend 한 줄(고른 단지 범위 금지)·초급 고점줄은 물을 때만·갈아타기 LTV 손곱셈 금지
_sit110 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R110 동네 시세 범위를 고른 단지로 만들지 않음", "「○억~○억이에요」 범위를 만들어" in _sit110 and "첫 문장(결론)은 `region_trend` 한 줄" in _sit110)
check("R110 동네 흐름 끝 요청은 하나만", "둘 중 하나만: 「단지 있으면" in _sit110)
check("R110 초급 동네 흐름엔 고점 줄은 물을 때만", "고점을 물었을 때만 「최고가 대비(언제)」 열" in _sit110)
check("R110 갈아타기 대출 예시는 ltv_note 문장, 손곱셈 금지", "`ltv_note` 문장 하나만" in _sit110 and "ltv_note" in (_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
# R111 리포트: 거래량 칸 줄마다 따로(점 혼자 줄바꿈 방지)·전세 이동 문구 두 덩어리(모바일 넘침)·숫자칸 안쪽 span은 블록 아님
_v111 = _rp93.vol_sub({"last6m": 1, "prev6m": 8, "settled": {"change_pct": -10.0}}, [{"ym": "2026%02d" % m, "n": 0} for m in range(1, 7)])
check("R111 거래량 칸 줄마다 ln, 사이 점 없음", _v111.count('class="ln"') == 3 and "</span> · <span" not in _v111 and "중개 0건" in _v111)
_j111 = _rp93.jeonse_strip([(0, 100000), (1, 107500)], lambda k: "2026.0%d" % (k + 1), lambda i: i * 10, 600,
                           {"from": 100000, "to": 107500, "change_pct": 7.5, "from_months": "2026.01~2026.03", "to_months": "2026.10~2026.12"})
check("R111 전세 이동 문구 화살표 앞뒤 따로 묶음", "</span> <span class=\"nw\">→ 2026.10~2026.12" in _j111)
_css111 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
check("R111 숫자칸 라벨만 블록(.nums>div>span)", ".nums>div>span{display:block" in _css111 and ".nums span{" not in _css111 and ".nums em .ln{display:block" in _css111)
# R112 README·설치: 지역 수 = sgg.json, ZIP 폴더면 pull 실패 안내, 윈도우 재설치는 업데이트 블록, 스킬 안 업데이트 절차
_rd112 = (_root.parent / "README.md").read_text(encoding="utf-8")
import json as _json112
_sgg112 = _json112.loads((_root / "data" / "sgg.json").read_text(encoding="utf-8"))
_n112 = sum(1 for v in _sgg112.values() if not any(w != v and w.startswith(v + ' ') for w in _sgg112.values()))
check("R112 README 지역 수 = sgg.json", f"시·군·구 {_n112}곳" in _rd112)
check("R112 ZIP으로 받은 폴더 pull 실패 안내", "not a git repository" in _rd112)
check("R112 윈도우 이미 넣었으면 업데이트 블록", "이미 넣은 적이 있으면 [업데이트](#업데이트)" in _rd112)
_set112 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
check("R112 setup.md 업데이트 절차 = README 명령", "## 스킬 업데이트" in _set112 and "not a git repository" in _set112
      and "rm -rf ~/.claude/skills/k-realestate && cp -r ~/k-realestate-skill/k-realestate ~/.claude/skills/" in _set112 and _set112.split("## 스킬 지우기")[0].count("Remove-Item") == 1)
check("R112 SKILL 업데이트 트리거·포인터", "스킬 업데이트해 줘" in skill and "키 저장·업데이트·삭제는 `rules/setup.md`" in skill)
# R113 용어·원칙: 부부 공동명의 용어, 자가 거주기간 2024 조사, 갭투자 줄 나누기
_g113 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_p113 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R113 부부 공동명의 용어(배우자 6억·9월 특례)", "**부부 공동명의**" in _g113 and "6억 원까지" in _g113 and "9월 16~30일" in _g113)
check("R113 타임라인 명의 정하기", "「부부 공동명의」" in (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))
check("R113 자가 거주기간 2024 조사 11.5년", "11.5년" in _p113 and "10~11년" not in _p113)
check("R113 취득세 넷째 자리 설명이 1.67%와 맞음", "(0.0167)" in _g113)
check("R113 갭투자 막히는 곳 하위 줄", "- 막히는 곳:\n  - 토지거래허가구역" in _g113)
# R114 에러·예외: 9억5·원 단위 금액, find 애매한 비율·작은 예산, 84평 안내, 못 찾은 단지에 거래 많은 단지, 이름 느낌표, report 확장자·spec 덮어쓰기
check("R114 9억5 = 9억5천", _cm.man("9억5") == 95000 and _cm.man("9억5만") == 90005 and _cm.man("3억5000") == 35000)
check("R114 원 단위 명시 금액", _cm.man("300000000원") == 30000 and _cm.man("₩300000000") == 30000 and _cm.man("9천만원") == 9000)
try: _cm.man("5000원"); _ok114 = False
except Exception as e: _ok114 = "1만원도 안 돼요" in str(e)
check("R114 5000원은 거절", _ok114)
_fs = str(_root / "scripts" / "find.py")
_rc, _o = _run90(_fs, "--max", "9억", "--areas", "마포구", "--min-ratio", "1.5")
check("R114 find --min-ratio 1.5 애매 거절", _rc == 2 and "0.75 또는 75%" in _o)
_rc, _o = _run90(_fs, "--max", "100", "--areas", "마포구")
check("R114 find --max 100 단위 안내(API 전)", _rc == 1 and "집값으로 너무 작아요" in _o)
check("R114 find ratio 75·75%·0.75 같음", _fd.ratio_arg("75") == _fd.ratio_arg("75%") == 0.75 == _fd.ratio_arg("0.75"))
check("R114 84평 실수 안내(find·watch용)", "'평'을 빼고 84만" in _an.pyeong_big_hint("84평") and _an.pyeong_big_hint("34평") == ""
      and _an.pyeong_big_hint("84") == "" and _an.pyeong_big_hint("150평") == "")
_nf = _an.not_found("울릉군", "아파트", 36, [], [{"aptNm": "가"}, {"aptNm": "나"}, {"aptNm": "나"}])
check("R114 못 찾은 단지 hint에 거래 많은 단지", "거래가 많은 단지: 나, 가." in _nf["hint"] and _nf["did_you_mean"] == [])
check("R114 이름 느낌표·따옴표 빼고 비교", _rt.name_key("래미안!!!") == _rt.name_key('"래미안"') == "래미안")
with _tf.TemporaryDirectory() as _d114:
    _sp114 = pathlib.Path(_d114) / "spec.html"; _sp114.write_text((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"), encoding="utf-8")
    _rc, _o = _run90(str(_root / "scripts" / "report.py"), str(_sp114), str(_sp114))
    check("R114 report spec 덮어쓰기 막음", _rc == 1 and "spec 파일과 같아요" in _o and _sp114.read_text(encoding="utf-8").lstrip().startswith("{"))
    _rc, _o = _run90(str(_root / "scripts" / "report.py"), str(_root / "templates" / "spec_example.json"), str(pathlib.Path(_d114) / "r.txt"))
    check("R114 report .txt → .html", _rc == 0 and (pathlib.Path(_d114) / "r.txt.html").exists() and ".html을 붙였어요" in _o)
check("R114 --rate 30 받음", "0 <= a.rate <= 30" in (_root / "scripts" / "budget.py").read_text(encoding="utf-8"))
# R116 코드 품질: 연월 표기·같은 단지 순수 전세 거르기·단지 번호 모음을 한 곳에서
check("R116 ym_label", _rt.ym_label("202612") == "2026.12" == _rt.deal_ym({"dealYear": "2026", "dealMonth": "12"}))
_r116 = [{"aptNm": "가", "umdNm": "갑동", "monthlyRent": "0", "aptSeq": "1-1", "excluUseAr": "84.9", "deposit": "50,000", "ym": "202612"},
         {"aptNm": "가(토지임대부)", "umdNm": "갑동", "monthlyRent": "0", "aptSeq": "1-2", "excluUseAr": "84.1", "deposit": "40,000", "ym": "202612", "contractType": "갱신"},
         {"aptNm": "가", "umdNm": "을동", "monthlyRent": "0", "excluUseAr": "84", "deposit": "1", "ym": "202612"},
         {"aptNm": "가", "umdNm": "갑동", "monthlyRent": "50", "excluUseAr": "84", "deposit": "1", "ym": "202612"},
         {"aptNm": "나", "umdNm": "갑동", "monthlyRent": "0", "aptSeq": "9", "excluUseAr": "84", "deposit": "1", "ym": "202612"}]
check("R116 complex_seqs는 빈 번호 뺌", _an.complex_seqs(_r116) == {"1-1", "1-2", "9"})
check("R116 pure_jeonse 이름·번호·동·월세0", _an.pure_jeonse(_r116, {"가"}, "갑동", {"1-2"}) == _r116[:2])
check("R116 fresh_jeonse는 같은 평형 새 계약만", _an.fresh_jeonse(_r116, {"가"}, 84, "갑동", {"1-2"}) == _r116[:1])
check("R116 84평 안내 평수 그대로", "(약 34평)" in _an.pyeong_big_hint("84평"))
_a116 = (_root / "scripts" / "analyze.py").read_text(encoding="utf-8") + (_root / "scripts" / "watch.py").read_text(encoding="utf-8")
check("R116 단지 번호·연월 표기 중복 없음", _a116.count('r.get("aptSeq") for r in') == 1 and "[:4]}.{" not in _a116 and "3.3058 *" not in _a116)
# R117 새 기능: watch summary에 새 전세 흐름(analyze jeonse_trend와 같은 계산), analyze는 물은 평형이 있으면 그 평형
_ms117 = _rt.months_back(12)
_rent117 = [{"aptNm": "가", "umdNm": "갑동", "monthlyRent": "0", "excluUseAr": "84.9", "deposit": d, "ym": m}
            for m, d in [(_ms117[-1], "50,000"), (_ms117[-2], "52,000"), (_ms117[0], "55,000"), (_ms117[1], "57,000"), (_ms117[2], "56,000")]]
_sale117 = [{"aptNm": "가", "umdNm": "갑동", "excluUseAr": "84.9", "aptSeq": "1-1"}]
_wcol, _wt.collect = _wt.collect, (lambda kind, code, n: _rent117 if n == 12 else [])
try: _j117 = _wt.jeonse_of("11440", _sale117, _sale117, 100000)
finally: _wt.collect = _wcol
check("R117 watch 전세 흐름 = analyze jeonse_trend", _j117.get("trend") == _an.jeonse_trend(_an.fresh_jeonse(_rent117, {"가"}, 84, "갑동"), _ms117)
      and _j117["trend"]["from"] == 51000 and _j117["trend"]["to"] == 56000)
_t117 = _wt.jeonse_text(_j117)
check("R117 summary 줄에 새 전세 흐름", "새 전세" in _t117 and "5.10억 → " in _t117 and "(+9.8%)" in _t117)
check("R117 흐름 없거나 변화 작으면", _wt.jeonse_trend_text(None) == "" and "(그대로)" in _wt.jeonse_trend_text({**_j117["trend"], "change_pct": 0.2}))
_ar117 = [{"excluUseAr": "45.9"}] * 5 + [{"excluUseAr": "41.3"}] * 2
check("R117 물은 평형 거래 있으면 그 평형(거래 많은 옆 평형 X)", _an.pick_area(_ar117, 41)[0] == 41 and _an.pick_area(_ar117, 41.3)[0] == 41
      and _an.pick_area(_ar117, 43)[0] == 45)
_d117 = (_root / "rules" / "situations.md").read_text(encoding="utf-8") + (_root.parent / "README.md").read_text(encoding="utf-8")
check("R117 문서에 새 전세 흐름", _d117.count("새 전세 흐름") >= 3)
# R118: SKILL.md 다듬기 - 단독 질문 뒤 물음 하나·초급 덧붙임 2줄 뜻·트리거
_d118 = skill.split("---")[1]
check("R118 단독 질문 뒤 「볼까요?」 겹질문 금지", "「내 숫자로 볼게요」" in skill and "「내 숫자로 볼까요?」 +" not in skill)
check("R118 초급 덧붙임만 2줄", "표 + 이유 2개, 덧붙임은" in skill)
check("R118 트리거 전세 올랐어·청약 vs 매매", "전세 올랐어" in _d118 and "청약 기다릴까 그냥 살까" in _d118)
check("R118 용어 예시만이면 면책 없음", "용어 사전 예시 숫자만 쓴 답장도" in skill)
check("R118 SKILL 17.45KB 이하(여유)", len(skill.encode("utf-8")) <= 17450)
# R119 스크립트 정확성: '아파트'만으로 아무 단지를 진단하지 않기 · 따옴표 없는 띄어 쓴 지역 · --sise 오타 · 레미안 오타
_g119 = [{"aptNm": n, "umdNm": "갑동"} for n in ("송정해변아파트", "우미린아파트", "교동1주공")]
check("R119 '아파트'·'APT'는 단지 이름 아님", _rt.match_complex(_g119, "아파트") == [] and _rt.match_complex(_g119, " apt ") == []
      and _rt.match_complex(_g119, "우미린")[0][0] == "우미린아파트")
check("R119 not_found '아파트' 안내", "단지를 고를 수 없어요" in _an.not_found("강릉시", "아파트", 36, [], _g119)["error"]
      and "거래가 많은 단지" in _an.not_found("강릉시", "아파트", 36, [], _g119)["hint"])
# R349부터 따옴표 없이 띄어 쓴 지역은 멈추지 않고 나눠 읽는다(stderr 「나눠 읽었어요」)
check("R119 띄어 쓴 지역 나눠 읽기", _an.regroup_lumped(["창원", "의창", "유니시티", "84"]) == ["창원 의창", "유니시티", "84"])
_r = _run("analyze.py", "마포구", "래미안", "--sise", "84")
check("R119 --sise → --size 안내", _r.returncode != 0 and "--size" in _r.stderr)
check("R119 레미안 오타", _rt.name_key("마포레미안푸르지오") == _rt.name_key("마포래미안푸르지오"))
# R120 대출·세금 규칙 최신성: 기준일 30일 넘거나 review_by(토허 지정기간 끝) 지나면 rules_note
import datetime as _dt120
_as120 = _dt120.date.fromisoformat(budget.R["as_of"])
check("R120 기준일 직후엔 rules_note 없음", budget.rules_note(_as120) is None)
check("R120 review_by 지나면 rules_note", "토지거래허가" in (budget.rules_note(_dt120.date.fromisoformat(budget.R["review_by"]) + _dt120.timedelta(days=1)) or ""))
_old120 = budget.R["review_by"]; budget.R["review_by"] = "9999-12-31"
check("R120 30일 넘으면 rules_note(며칠 지났는지)", "31일 지났어요" in (budget.rules_note(_as120 + _dt120.timedelta(days=31)) or ""))
budget.R["review_by"] = _old120
check("R120 review_by는 as_of 뒤", _dt120.date.fromisoformat(budget.R["review_by"]) >= _as120)
import report as _rp120
check("R120 리포트에 규칙 안내", "기준이라" in _rp120.budget_notes({"rules_note": "대출·세금 규칙은 2026-12-13 기준이라 31일 지났어요."}))
check("R120 문서에 rules_note", "rules_note" in skill and "rules_note" in (_root.parent / "README.md").read_text(encoding="utf-8"))
# R121 find: 예산보다 싼 단지만 있으면 「예산 안 단지가 없어요」 대신 75~100% 가격대가 없다고(강남 200㎡ 200억 → 100억 단지만)
_n121 = _fd.pick([[{"median": 50000, "n6m": 1}]], 90000, 0.75, 84, 12)["note"]
_n121b = _fd.pick([[{"median": 95000, "n6m": 1}]], 90000, 0.75, 84, 12)["note"]
check("R121 find 더 싼 단지만 있을 때 안내", "75~100% 가격대 단지가 없어요" in _n121 and "cheaper_options" in _n121
      and "예산 안 단지가 없어요" not in _n121 and "예산 안 단지가 없어요" in _n121b)
# R121 budget: 현금이 아주 적어 최대 가격이 3000만원 아래면(300만원 집) 숫자만 두지 않고 안내
_b121 = budget.report(types.SimpleNamespace(cash=100, income=3000, debt_yearly=0, region="", first=False, price=None, rate=4.5, years=30))
check("R121 budget 아주 작은 최대 가격 안내", 0 < _b121["max_price"] < 3000 and "현금을 더 모아야" in _b121.get("note", ""))

# R122 대화 품질: 토허 대상 집·4개월 입주, 감시는 먼저 연락 안 함, 평형 보기 끝 「모르겠어요」, 토허 질문 뒤엔 지역부터
_g122 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_s122 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R122 토허 대상 집(아파트 동 있는 연립·다세대)·4개월", "아파트 동이 하나라도 있는 연립·다세대" in _g122 and "4개월 안에 들어가고" in _g122)
check("R122 감시 알림은 물어볼 때 확인", "먼저 연락이 가는 게 아니라" in _s122 and "「다른 평형」은 고를 게 없다" in _s122)
check("R122 토허·규제 질문 뒤엔 6번 지역부터", "6번 지역부터" in skill)

# R123 리포트 디자인: 날짜 점 표기, 최고가는 한 건 거래라고, 긴 안내는 괄호 밖 문장마다 한 줄·날짜는 안 끊기게, 예시 spec 예산은 지금 budget 출력(빌릴 돈·기간 있음)
import report as _rp123
_spec123 = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_h123 = _rp123.render(_spec123)
check("R123 날짜 점 표기", _rp123.date_dot("2026-12-13") == "2026.12.13" and "리포트 · 2026.12.14" in _h123 and "기준일 2026.12.14" in _h123)
check("R123 최고가 칸은 최고 거래", "최고 거래 " in _h123)
_t123 = "가는 안 됨. 예외: 유예(늦어도 입주. 이때 못 씀). 지정기간: 2026-12-31까지."
check("R123 안내 문장 나누기(괄호 안은 그대로)", _rp123.sentences(_t123) == ["가는 안 됨.", "예외: 유예(늦어도 입주. 이때 못 씀).", "지정기간: 2026-12-31까지."]
      and _rp123.note_lines(_t123).count('class="ln"') == 3 and '<span class="nw">2026.12.31</span>' in _rp123.note_lines(_t123)
      and "안\u00a0됨." in _rp123.note_lines(_t123))
check("R123 예시 spec 예산이 지금 출력 모양", {"borrow", "years", "acq_breakdown"} <= set(_spec123["budget"]) and "2억 빌릴 때" in _h123 and "30년" in _h123)


# R124 README·설치 경험: doctor가 스킬 폴더 위치(한 겹 더·받은 폴더에서만) 점검, README 설치 순서 문구 = doctor 실제 문구
import doctor as _dr124
check("R124 doctor 스킬 바로 아래면 통과", _dr124.skill_check("/x/.claude/skills/k-realestate", "/x/.claude")[0])
_n124 = _dr124.skill_check("/x/.claude/skills/k-realestate-skill/k-realestate", "/x/.claude")
check("R124 doctor 저장소 통째 복사 → 지울 폴더 짚기", not _n124[0] and "한 겹 더" in _n124[1] and "/x/.claude/skills/k-realestate-skill 폴더를 지우고" in _n124[1])
_n124 = _dr124.skill_check("/x/.claude/skills/k-realestate/k-realestate", "/x/.claude")
check("R124 doctor 폴더 안에 한 겹 더 → 안 됨", not _n124[0] and "/x/.claude/skills/k-realestate 폴더를 지우고" in _n124[1])
with _tf.TemporaryDirectory() as _h:
    check("R124 doctor 받은 폴더에서만 돌리고 설치 안 함 → 안 됨", _dr124.skill_check("/x/k-realestate-skill/k-realestate", pathlib.Path(_h) / ".claude")[1].startswith("아직 Claude 스킬 폴더에 없어요"))
    _r = _run_nokey("doctor.py", "--offline", home=_h)
    check("R124 doctor 오프라인도 스킬 위치 안내·종료코드 1", _r.returncode == 1 and "아직 Claude 스킬 폴더에 없어요" in _r.stdout)
_readme124 = (_scripts.parent.parent / "README.md").read_text(encoding="utf-8")
check("R124 README 설치 6번 문구 = doctor 거절 문구", "「활용신청이 안 됐거나 승인 대기 중이에요」" in _readme124 and _dr124.DENIED.startswith("활용신청이 안 됐거나 승인 대기 중이에요")
      and "「인증키를 받아주지 않았어요」만 남았으면" not in _readme124)
check("R124 README 에러표에 스킬 위치 안내", "`한 겹 더 들어가 있어요`" in _readme124 and "`아직 Claude 스킬 폴더에 없어요`" in _readme124)
# R125 용어·원칙: 해제 거래·특별공급·등기필정보 용어, 일시적 2주택 경과조치, 해제 거래는 시세에서 뺌
from rt import sale_rows as _sr125
_k125 = pathlib.Path(__file__).resolve().parent.parent / "k-realestate"
_g125 = (_k125 / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R125 용어에 해제 거래·특별공급·등기필정보", all(f"**{w}" in _g125 for w in ("해제 거래", "특별공급", "등기필정보")))
check("R125 해제 거래(cdealType=O)는 매매에서 뺌", len(_sr125([{"cdealType": "O"}, {"cdealType": " "}, {}])) == 2)
check("R125 일시적 2주택 경과조치(8-03 계약금)·잔금일 기준", "2026-08-03까지 계약하고 계약금을 냈으면 3년" in _g125 and "잔금까지 끝나야 한다" in _g125)
check("R125 타임라인 등기필정보 → 용어 연결", "「등기필정보」" in (_k125 / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))
# R126 에러·예외: 키 파일이 폴더·UTF-16(윈도우 메모장)·깨진 글자·한글 키면 traceback 대신 한 줄, summary 1건은 「중위」 아님
import common as _cm126, doctor as _dr126
with _tf.TemporaryDirectory() as _h:
    _kf = pathlib.Path(_h) / "k.key"
    _kf.mkdir(); check("R126 키 자리가 폴더 → 한 줄", exits(_cm126.read_key_file, _kf)); _kf.rmdir()
    _kf.write_bytes("ABCdef123\n".encode("utf-16")); check("R126 UTF-16 키 파일 읽기", _cm126.read_key_file(_kf).strip() == "ABCdef123")
    _kf.write_bytes(b"\xc3\x28"); check("R126 깨진 글자 키 파일 → 한 줄", exits(_cm126.read_key_file, _kf))
    check("R126 없는 키 파일 → 빈 글자", _cm126.read_key_file(pathlib.Path(_h) / "none") == "")
    _okf, _kd = _cm126.KEY_FILE, pathlib.Path(_h) / "d.key"
    try:
        _kd.mkdir(); _cm126.KEY_FILE = _kd; _dr126.KEY_FILE = _kd
        _env_old = _os.environ.pop("DATA_GO_KR_KEY", None)
        _kc = _dr126.key_check(); check("R126 doctor 키 자리 폴더 → 안 됨 한 줄", not _kc[0] and "폴더예요" in _kc[1])
    finally:
        _cm126.KEY_FILE = _okf; _dr126.KEY_FILE = _okf
        if _env_old is not None: _os.environ["DATA_GO_KR_KEY"] = _env_old
    _r = _sp.run([sys.executable, "analyze.py", "마포구", "래미안"], cwd=_scripts, capture_output=True, text=True, env=dict(_os.environ, HOME=_h, DATA_GO_KR_KEY="여기에키"))
    check("R126 한글 키 → 요청 전에 한 줄", _r.returncode != 0 and "한글이나 특수문자" in _r.stderr and "Traceback" not in _r.stderr)
check("R126 summary 6개월 거래 1건 → 「1건」(중위 아님)", "(최근 거래 1건)" in _wt.summary_line(_it45, [_mk45(_wt.months_back(6)[0], 1, 90000)]))
check("R126 README 에러표에 키 파일 깨짐", "`글자로 읽지 못했어요`" in (_repo / "README.md").read_text(encoding="utf-8"))
import rates as _rt126
_ok126 = _rt126.KEY
try:
    _rt126.KEY = "bad key"
    try: _rt126.latest("121Y006", "BECBLA0302"); _e126 = ""
    except _rt126.RatesError as _x: _e126 = str(_x)
finally: _rt126.KEY = _ok126
check("R126 ECOS_KEY에 빈칸·한글 → 「접속 못 함」 아니라 키 안내", "ECOS_KEY" in _e126 and "다른 글자" in _e126)
_r = _sp.run([sys.executable, "-c", "import rates; print(rates.KEY)"], cwd=_scripts, capture_output=True, text=True, env=dict(_os.environ, ECOS_KEY=" "))
check("R126 ECOS_KEY 빈 값 → sample", _r.stdout.strip() == "sample")
_ocfg126 = _wt.CFG
with _tf.TemporaryDirectory() as _h:
    try:
        _wt.CFG = pathlib.Path(_h) / "watch.json"; _wt.CFG.mkdir()
        try: _wt.load_items(); _m126 = ""
        except SystemExit as _x: _m126 = str(_x)
    finally: _wt.CFG = _ocfg126
check("R126 watch.json 못 읽음 → 지우라 말고 권한 안내", "읽을 수 없어요" in _m126 and "지우고" not in _m126)
# R127 대화 품질: 고정·변동은 초급 3열 표 X, 필요 현금 덧붙임 2줄·토허 단정
_g127 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_s127 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R127 고정·변동 초급은 3열 표 대신 두 줄", "3열 표를 만들지 않는다" in _g127 and "빠듯한 경우라면" not in _g127)
check("R127 필요 현금 덧붙임 2줄·생애최초 숫자 X·토허 단정", "합쳐 2줄까지" in _s127 and "따로 돌린 숫자는 붙이지 않는다" in _s127 and "「토지거래허가구역이라」" in _s127)
# R128 코드 품질: 달 넘기기·개월 수·중위 도우미·평형 안내 분리(동작 그대로)
import datetime as _dt128, rt as _rt128, analyze as _an128, doctor as _dr128
check("R128 prev_month 1월 → 전년 12월", _rt128.prev_month(2026, 1) == (2025, 12) and _rt128.prev_month(2026, 7) == (2026, 6))
check("R128 months_back 해 넘김", _rt128.months_back(3, _dt128.date(2026, 2, 5)) == ["202602", "202601", "202512"])
check("R128 month_index 차이", _rt128.month_index({"dealYear": "2026", "dealMonth": "1"}) - _rt128.month_index({"dealYear": "2025", "dealMonth": "11"}) == 2)
check("R128 med_price·med_deposit 짝수 반올림·빈 값 None",
      _an128.med_price([{"dealAmount": "69,500"}, {"dealAmount": "70,000"}]) == 69750 and _an128.med_price([]) is None
      and _an128.med_deposit([{"deposit": "30,000"}, {"deposit": "31,001"}]) == 30500)
_ar128 = [(84, [1] * 9), (59, [1] * 4), (114, [1] * 2)]
check("R128 area_notes 평형 안 물음 → auto 안내·다른 평형 2개", _an128.area_notes(None, 84, _ar128) == (None, "평형을 정하지 않아 거래가 가장 많은 전용 84㎡로 봤어요. 다른 평형: 59㎡ 4건, 114㎡ 2건"))
check("R128 area_notes 먼 평형·가까운 평형·같은 평형", "가장 가까운 114㎡" in _an128.area_notes(100, 114, _ar128)[0]
      and "가장 가까운 45㎡" in _an128.area_notes(44, 45, _ar128)[0] and _an128.area_notes(84.9, 84, _ar128) == (None, None))
_ar314 = [(66, [1] * 68), (101, [1] * 47), (74, [1] * 15), (89, [1] * 2)]
check("R314 area_notes 가까운 평형이 하나뿐이면 「거래가 많은」 X(목동7 84→89㎡ 2건)", "가장 가까운 89㎡" in _an128.area_notes(84, 89, _ar314)[0]
      and "거래가 많은 45㎡" in _an128.area_notes(44, 45, [(45, [1] * 9), (41, [1] * 3)])[0])
check("R128 doctor 점검 달 = 지난달", _dr128.api_checks()[0][3]["DEAL_YMD"] == _rt128.months_back(2)[1])
_err129 = io.StringIO()
with contextlib.redirect_stderr(_err129):
    # R129 새 기능: 옵션이 한 덩어리로 들어오면 띄어 읽는다(띄어쓴 지역은 그대로)
    _k129 = ("--cash", "--income", "--region")
    check("R129 split_lumped 옵션 덩어리 나눔", _cm.split_lumped(["--cash 30000 --income 9000"], _k129) == ["--cash", "30000", "--income", "9000"]
          and _cm.split_lumped(["--cash", "30000 --income 9000"], _k129) == ["--cash", "30000", "--income", "9000"])
    check("R129 split_lumped 띄어쓴 지역·모르는 옵션은 그대로", _cm.split_lumped(["--region", "성남 분당"], _k129) == ["--region", "성남 분당"]
          and _cm.split_lumped(["3억 --foo"], _k129) == ["3억 --foo"] and _cm.split_lumped(["--region", '"서울 중구'], _k129) == ["--region", '"서울 중구'])
    check("R129 split_lumped 따옴표 안 지역 유지", _cm.split_lumped(['--cash 3억 --region "성남 분당"'], _k129) == ["--cash", "3억", "--region", "성남 분당"])
_r = _sp.run([sys.executable, "budget.py", "--cash 30000 --income 9000 --region 마포구"], cwd=_scripts, capture_output=True, text=True)
check("R129 budget CLI 덩어리 → 결과+stderr 한 줄", _r.returncode == 0 and _j.loads(_r.stdout)["max_price"] > 0 and "띄어 읽었어요" in _r.stderr)
_r = _sp.run([sys.executable, "find.py", "--max", "9억 --areas 노원구", "--top", "0"], cwd=_scripts, capture_output=True, text=True)
check("R129 find 값에 붙은 옵션도 나눔", "띄어 읽었어요" in _r.stderr and "금액을 못 읽었어요" not in _r.stderr)
import analyze as _an129, watch as _wt129
check("R129 analyze·watch도 나눔", "split_lumped" in _an129.main.__code__.co_names and "split_lumped" in _wt129.main.__code__.co_names)
# R130 SKILL.md 다듬기: 본문이 가리키는 *_note 키가 스크립트 출력이나 loan_rules.json에 실제로 있다, 평형은 pyeong_hint
import glob as _gl130
_s130 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "SKILL.md").read_text(encoding="utf-8")
_src130 = "".join(pathlib.Path(f).read_text(encoding="utf-8") for f in _gl130.glob(str(_scripts / "*.py"))) + (_scripts.parent / "rules" / "loan_rules.json").read_text(encoding="utf-8")
_miss130 = sorted({k for k in re.findall(r"`(?:[\w.]+\.)?(\w+_note)`", _s130) if k not in _src130})
check("R130 SKILL *_note 키가 실제로 있음" + (f" (없음: {_miss130})" if _miss130 else ""), not _miss130)
check("R130 SKILL 평형 pyeong_hint·loan_rules 키 위치", "pyeong_hint" in _s130 and "pyeong_hint" in _src130 and "`rules/loan_rules.json`의 `dsr_income_note`" in _s130)
check("R130 description 트리거 상환·고정변동", "한 달에 얼마씩 갚아" in _s130.split("\n---")[0] and "고정금리 변동금리" in _s130.split("\n---")[0])
# R131 스크립트 정확성: 갈아타기 빚이 다른 현금보다도 많으면 「새 집 현금 0」을 말함, '고성'처럼 끝 이름이 같은 두 곳, --min-ratio 1.5 문구
_s131 = budget.sale_plan(30000, 50000, 5000)
check("R131 빚>매도가+현금 → 더 모자란 금액", "1억 5,132만원이 더 모자라서" in _s131["note"] and "뺐어요" not in _s131["note"])
check("R131 빚>매도가지만 현금으로 메움 → 뺐어요", "뺐어요" in budget.sale_plan(30000, 31000, 5000)["note"])
_r131 = budget.report(ns(cash=5000, sell_price=30000, sell_loan=50000), "")
check("R131 갈아타기 빚 탓 max 0 → 일반 현금 안내 대신", _r131["max_price"] == 0 and "집을 팔아도" in _r131["note"])
check("R131 고성 두 곳 이름", budget.resolve_region("고성")[1] == "경상남도 고성군·강원특별자치도 고성군")
_r = _sp.run([sys.executable, "find.py", "--max", "9억", "--areas", "노원구", "--min-ratio", "1.5"], cwd=_scripts, capture_output=True, text=True)
check("R131 find --min-ratio 1.5 → 헷갈려요(못 읽었어요 X)", "헷갈려요" in _r.stderr and "못 읽었어요" not in _r.stderr)
# R132 대출·세금 규칙 최신성: 용어 사전의 위험가중치 대상이 loan_rules bank_capital_note와 같게(3주택은 새 대출만)
_g132 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8").split("**은행 위험가중치 상향")[1].split("\n\n")[0]
check("R132 용어 위험가중치 3주택·새 대출만", "3주택" in budget.R["bank_capital_note"] and "3주택" in _g132 and "새 대출에만" in _g132)
check("R132 규칙 출처 중복 없음·12-10 발표 출처", len(set(budget.R["sources"])) == len(budget.R["sources"]) and any("2026/12/10" in u or "20261210" in u for u in budget.R["sources"]))
# R133 스크립트 정확성: 도 줄임말(경남·충북) 지역 찾기, 청약 주소의 광주·전남 통합 전후·도 줄임말·인천 개편 구, 짐작 이름 중복
from rt import resolve_sgg as _rs133, suggest_sgg as _sg133
check("R133 경남 김해·충북 청주·경북 포항 북구 찾음", _rs133("경남 김해") == [("48250", "경상남도 김해시")]
      and len(_rs133("충북 청주")) == 4 and _rs133("경북 포항 북구")[0][0] == "47113" and _rs133("충남 천안")[0][1].startswith("충청남도"))
check("R133 짐작 이름 중복 없음", len(set(_sg133("김혜"))) == len(_sg133("김혜")))
check("R133 청약 '광주'가 통합 후 주소(광주 구만)", addr_match("광주", "전남광주통합특별시 북구 용두동 296-1") and addr_match("광주 광산구", "전남광주통합특별시 광산구 하산동")
      and not addr_match("광주", "전남광주통합특별시 광양시 중동") and addr_match("광주광역시", "전남광주통합특별시 남구 x"))
check("R133 청약 도 줄임말·통합 전 주소", addr_match("경남 창원", "경상남도 창원시 성산구") and addr_match("충북", "충청북도 청주시")
      and addr_match("전남", "전라남도 여수시 소호동") and addr_match("전남광주통합특별시", "광주광역시 서구 마륵동"))
check("R133 청약 인천 옛 구 → 새 구", addr_match("인천 서구", "인천광역시 서해구 청라동") and addr_match("인천 중구", "인천광역시 영종구 운서동")
      and not addr_match("서구", "인천광역시 서해구 청라동") and not addr_match("광주광역시", "경기도 광주시 탄벌동"))
check("R133 '광주' 섞임 안내", _sb.mixed_gwangju_note("광주", [{"addr": "경기도 광주시 x"}, {"addr": "전남광주통합특별시 북구 y"}])
      and not _sb.mixed_gwangju_note("광주", [{"addr": "경기도 광주시 x"}]) and not _sb.mixed_gwangju_note("경기 광주", [{"addr": "경기도 광주시 x"}, {"addr": "전남광주통합특별시 북구"}]))
# R134: 대화 품질 - 정책대출(신생아 특례)·경매는 범위 밖 안내, 조건표 숫자 금지
_sit134 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_sk134 = (_root / "SKILL.md").read_text(encoding="utf-8")
check("R134 정책대출 범위 밖(조건표·자격 단정 금지)", "**정책대출(신생아 특례" in _sit134 and "자격을 단정하지도 않는다" in _sit134 and "nhuf.molit.go.kr" in _sit134)
check("R134 경매 범위 밖", "**경매**" in _sit134 and "권리분석" in _sit134)
check("R134 SKILL 범위 밖·트리거", "정책대출·경매" in _sk134 and "신생아 특례" in _sk134 and "경매 어때" in _sk134)

# R135 결정 리포트 디자인: 평형 「약」 없이(SKILL pyeong_hint 규칙), 안내 날짜 점 표기, 비교표 중개 수, 토허 안내 해요체
_h135 = _html
check("R135 토허 안내 날짜 점 표기", "2027.12.31" in _h135 and "2027-12-31" not in _h135)
check("R135 비교표 직거래만 있으면 (중개 0)", '1건 <span class="sub">(중개 0)</span>' in _h135 and '2건 <span class="sub">' not in _h135)
check("R135 토허 안내 해요체(음슴체 X)", not any(x in budget.R["land_permit_note"] for x in ("안 됨.", "신청 가능(", "못 씀)")) and "안 돼요" in budget.R["land_permit_note"])
check("R135 예시 spec 토허 안내 = loan_rules(옛 문장 안 남게)", _json112.loads((_repo / "k-realestate" / "templates" / "spec_example.json").read_text(encoding="utf-8"))["budget"]["land_permit"] == budget.R["land_permit_note"])
# R136 README·설치 경험: Claude 설치 순서(받기 전 고친 흔적 확인·거절·pull 실패·승인 대기 구분), smoke 시간, 지우기·FAQ
_rd136 = (_repo / "README.md").read_text(encoding="utf-8")
_su136 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
_diff136 = "diff -rq -x __pycache__ -x .DS_Store ~/k-realestate-skill/k-realestate ~/.claude/skills/k-realestate"
check("R136 README·setup 고친 흔적 확인 명령", _diff136 in _rd136 and _diff136 in _su136 and "status --porcelain" in _rd136 + _su136)
check("R136 README 거절·pull 실패·승인 대기 안내", "받지 않고 「새 버전으로 바꾸지 않았어요」라고 전한 뒤 4번(키 확인)부터" in _rd136 and "오류 첫 줄" in _rd136 and "이 API도 활용신청하셨나요?" in _rd136)
check("R136 smoke 시간 표기(1초 X)", "키 없이 1초" not in _rd136 and "키 없이 1~2분" in _rd136)
check("R136 README 슬래시 호출·데스크톱 FAQ·지우기 로그", "`/k-realestate`" in _rd136 and "**Claude 데스크톱 앱이나 웹(claude.ai)에서도 되나요?**" in _rd136 and "`~/k-realestate-watch.log`도 지워요" in _rd136)
# R137 용어·원칙 콘텐츠
_g137 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_t137 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R137 용어 DTI·중개대상물 확인·설명서·면적", "**DTI (총부채상환비율)**" in _g137 and "**중개대상물 확인·설명서**" in _g137 and "계약면적:" in _g137 and "공급면적:" in _g137)
check("R137 특공 출산 추가·일시적2주택 기산", "2024-06-19 이후 아이를 낳은" in _g137 and "잔금일과 등기 접수일 중 빠른 날" in _g137 and "기존 집 잔금일로 센다" not in _g137)
check("R137 타임라인 확인·설명서", "중개대상물 확인·설명서" in _t137)
# R138 에러·예외 처리
rows = [{"aptNm": f"마포래미안푸르지오{i}단지", "umdNm": "아현동"} for i in (1, 2, 3, 4)] + [{"aptNm": "마포푸르지오더센트럴", "umdNm": "아현동"}]
_c138 = [(r["aptNm"], 1) for r in rows]
check("R138 이름 가운데 일부(래미안푸르지오)도 1~4단지 합산", len(pick_names(rows, "래미안푸르지오", _c138[:4])) == 4)
from analyze import merged_label as _ml
check("R138 합산 이름은 실제 공통 이름", _ml([r["aptNm"] for r in rows[:4]], "푸르지오") == "마포래미안푸르지오"
      and _ml(["목동신시가지7", "목동신시가지7단지"], "목동7") == "목동신시가지7" and _ml(["가", "나"], "래미안") == "래미안")
from subscription import empty_note as _en
check("R138 청약 0건: 모르는 이름은 「공고 없음」 단정 X", "시·군·구를 못 찾았고" in _en("에코델타", 6) and "'강남구'로 넓혀" in _en("강남구 역삼동", 6))
_r = _run("rt.py", "구", "래미안", "3"); check("R138 rt.py 단지 훑기도 지역 모호 → 후보(첫 곳 몰래 X)", _r.returncode == 2 and "구로구" in _r.stdout)

# R139: 대화 품질 - 금리 예측 첫 문장·초급 풀이, 가족 의견 판정 예고 X, 전세 만기 맞춰 사기
_sit139 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
_skill139 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "SKILL.md").read_text(encoding="utf-8")
_tl139 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R139 금리 예측 첫 문장·기준금리 풀이", "아무도 정확히 맞힐 수 없어서" in _sit139 and "기준금리(한국은행이 정하는 금리, 은행 대출 금리가" in _sit139)
check("R139 가족 의견 판정 예고 금지", "나중에 판정할 듯한 말" in _sit139)
check("R139 전세 만기 절·SKILL 포인터", "## 전세 만기에 맞춰 사기" in _sit139 and "만기 2개월 전까지" in _sit139 and "전세 만기 맞춰 사기" in _skill139)
check("R139 전세 만기 통보 타임라인", "만기 2개월 전까지 집주인에게" in _tl139)

# R140 코드 품질: watch 단지 좁히기 = analyze narrow 하나, 이름 아닌 말은 API 전에 멈춤, doctor main 쪼개기, 검사가 끝까지 돈다
import doctor as _dc
_lc140 = _wt.locate_complex
_wt.locate_complex = lambda *a, **k: (_ for _ in ()).throw(AssertionError("API 호출됨"))
try:
    try: _wt.complex_pick({"area": "마포구", "apt": "아파트", "size": 84}); _g140 = "통과됨"
    except ValueError as e: _g140 = str(e)
    except AssertionError as e: _g140 = str(e)
finally: _wt.locate_complex = _lc140
check("R140 watch 이름 아닌 말은 거래 받기 전에 멈춤", "단지 이름을 넣어 주세요" in _g140)
check("R140 watch가 analyze narrow를 같이 씀", _wt.narrow is _an.narrow and not hasattr(_wt, "pick_dong"))
check("R140 doctor main 쪼개기", callable(getattr(_dc, "api_status", None)) and callable(getattr(_dc, "rates_line", None)))
_src140 = pathlib.Path(__file__).read_text(encoding="utf-8")
check("R140 smoke 끝 줄 뒤에 검사가 없음(sys.exit 뒤 검사는 안 돈다)", _src140.rstrip().endswith("sys.exit(1 if fails else 0)"))
check("R164 결과 출력 줄이 끝에 하나(중간에 있으면 그 뒤 검사가 실패해도 0건으로 찍힌다)", _src140.rstrip().split("\n")[-2].startswith('print(f"smoke: ') and sum(l.startswith('print(f"smoke: ') for l in _src140.split("\n")) == 1)

# R142: SKILL.md 다듬기 - 「이 집 사려면 현금」은 cash_needed까지(situations와 일치), 내부 메모·예고 문장 금지, 트리거 임장
_s142 = (_root / "SKILL.md").read_text(encoding="utf-8")
check("R142 가격 정해진 필요 현금도 cash_needed까지", "「이 집 사려면 현금 얼마」는 세금에서 끝내지 않고" in _s142 and "(가격이 정해졌을 때)는 `--price`로 `acq_breakdown`" not in _s142)
check("R142 답장에 내부 메모·예고 금지", "내부 메모" in _s142 and "「하나씩(하나만) 여쭤볼게요」" in _s142)
check("R142 트리거 임장", "임장" in _s142.split("---")[1])

# R143 스크립트 정확성: 청약 0건 안내가 시·도 전체엔 「더 넓게」 대신 기간 늘리기, 구는 실제 상위 지역 이름으로. find 예산과 먼 지역 안내
from subscription import empty_note as _en143
check("R143 청약 0건: 시·도 전체면 기간 늘리기", "--months 6" in _en143("대전", 3) and "넓게" not in _en143("대전", 3) and "넓히" not in _en143("서울", 6))
check("R143 청약 0건: 구는 상위 지역 이름으로", "'대전광역시'로 넓히" in _en143("유성구", 3) and "'경기도 수원시'" in _en143("수원 영통", 6)
      and "'광주광역시'" in _en143("광주 북구", 6) and "'전라남도'" in _en143("광양", 6) and "--months" not in _en143("세종", 36))
from find import pick as _pk143
_n143 = _pk143([[{"median": 98500, "n6m": 1}]], 30000, 0.75, 84, 5)["note"]
check("R143 find 예산과 먼 지역은 몇 배인지·평형 줄이기 안내", "예산의 3.3배라" in _n143 and "--size 59" not in _n143
      and "거리가 멀어요" not in _pk143([[{"median": 33000, "n6m": 1}]], 30000, 0.75, 84, 5)["note"])

# R144 대출·세금 규칙 최신성: DSR이 한도를 정하면 스트레스 가산이 변동금리 기준(가장 보수적)이라는 안내
_s144 = budget.report(ns(cash=30000, income=9000, region="11440", first=True))
check("R144 DSR이 막으면 stress_type_note(변동금리 기준·혼합형·주기형)", "변동금리" in _s144.get("stress_type_note", "") and "주기형" in _s144["stress_type_note"])
check("R144 LTV가 막으면 stress_type_note 없음", "stress_type_note" not in budget.report(ns(cash=80000, income=20000, region="11440", price=120000)))
check("R144 대출이 없으면 stress_type_note 없음", "stress_type_note" not in budget.report(ns(cash=0, income=5000)))
check("R144 문서에 stress_type_note", all("stress_type_note" in open(f, encoding="utf-8").read() for f in ("k-realestate/SKILL.md", "README.md")))

# R145 스크립트 정확성
check("R145 금리 0%·25% 직접 입력은 rate_note", budget.rate_note(0, "직접 입력") and budget.rate_note(25, "직접 입력") and "4.2" in budget.rate_note(0.42, "직접 입력"))
check("R145 보통 금리·자동 금리는 rate_note 없음", budget.rate_note(4.2, "직접 입력") is None and budget.rate_note(0.5, "한국은행 주담대 평균금리 202610") is None)
check("R145 문서에 rate_note", all("rate_note" in open(f, encoding="utf-8").read() for f in ("k-realestate/SKILL.md", "README.md")))
import find as _f145
check("R145 평형 0건이면 다른 평형 거래 안내", _f145.other_sizes_text([(47, 1), (59, 3)]) == ". 같은 기간 다른 평형 거래: 47㎡ 1건, 59㎡ 3건(예: --size 47)")
check("R145 아파트 거래 자체가 없으면 그렇다고", "다른 평형 아파트 중개거래도 없어요" in _f145.other_sizes_text([]))
check("R145 watch summary는 「최근 6개월 3건」 대신 「최근 거래 3건」", "최근 6개월 {n}" not in open("k-realestate/scripts/watch.py", encoding="utf-8").read())
check("R145 score 날짜 안내 문장", "년-월까지만 넣었다면" in open("k-realestate/scripts/score.py", encoding="utf-8").read())
_sit146 = open("k-realestate/rules/situations.md", encoding="utf-8").read()
check("R146 가계약 깨짐 상황(단정·전술 금지·132)", "**가계약이 깨짐**" in _sit146 and "132" in _sit146 and "전술은 지어내지 않는다" in _sit146)
check("R146 SKILL이 가계약 깨짐으로 보냄", "「가계약이 깨짐」" in open("k-realestate/SKILL.md", encoding="utf-8").read())

# R147 결정 리포트 디자인: 전세 흐름 화살표는 뒤 덩어리 앞, 인쇄는 섹션 통째로 안 넘기고 작은 덩어리만 지켜요
from report import jeonse_strip as _js147
_h147 = _js147([(0, 100000), (1, 105000)], lambda k: "2026.0" + str(k + 1), lambda i: i * 10, 600, {"from": 100000, "to": 105000, "change_pct": 5.0, "from_months": "2026.01~2026.03", "to_months": "2026.10~2026.12"})
check("R147 전세 흐름 「→」가 줄 끝에 매달리지 않음", '<span class="nw">→ 2026.10~2026.12' in _h147 and "만 →</span>" not in _h147)
_css147 = open("k-realestate/templates/report.css", encoding="utf-8").read()
_pr147 = _css147[_css147.index("@media print"):]
check("R147 인쇄: 섹션 통째로 다음 쪽으로 넘기지 않음", "section{break-inside:avoid}" not in _pr147 and ".checks li" in _pr147 and "@page" in _pr147)

# R148 README·설치: 리눅스 키 저장(Claude가 대신 못 치는 read -rs), 다시 받기 안내, 상황별 안내가 실제 situations와 맞는지
_rd148 = open("README.md", encoding="utf-8").read()
_su148 = open("k-realestate/rules/setup.md", encoding="utf-8").read()
check("R148 리눅스 키 저장 경로(README·setup)", all("wl-paste" in s and "Claude가 대신" in s for s in (_rd148, _su148)))
check("R148 빠른 시작 다시 받기 → 업데이트", "「already exists」로 멈추니 [업데이트](#업데이트)" in _rd148)
_sit148 = open("k-realestate/rules/situations.md", encoding="utf-8").read()
check("R148 README 상황별 안내가 situations에 있는 것만", "**상황별 안내**" in _rd148 and all(k in _sit148 for k in ("## 갈아타기", "## 갭투자", "## 부모님 도움(증여)", "## 전세 만기", "## 재건축", "## 가족 의견", "**가계약이 깨짐**")))

# R149 용어: 거래신고·해제 신고(30일, 제3조의2)가 용어·타임라인에 같이, 생애최초 6억과 가격별 상한 관계
_gt149 = open("k-realestate/rules/glossary.md", encoding="utf-8").read()
_ct149 = open("k-realestate/rules/contract_timeline.md", encoding="utf-8").read()
check("R149 거래신고 용어(30일·해제 신고·제3조의2)", "**부동산 거래신고 (실거래 신고)**" in _gt149 and "제3조의2" in _gt149 and "해제가 확정된 날부터 30일" in _gt149)
check("R149 타임라인 해제 신고 → 용어", "해제 확정일부터 30일" in _ct149 and "「부동산 거래신고」" in _ct149)
check("R149 생애최초 6억 + 가격별 상한", "15억 넘는 집은 아래 「가격별 대출 상한」(4억·2억)이 먼저 걸린다" in _gt149)
# R150 에러·예외: 접속 실패·한도면 기간 지난 저장본으로(한 번 알리고, 남은 달은 재시도 없이), 저장본 없으면 그대로 한 줄.
# report.py 직접 쓰는 칸(checklist 글자·recommendation 글자·checks 모양) → 고치거나 그 칸을 짚는 한 줄
import json as _j150, hashlib as _h150, time as _t150, io as _io150, contextlib as _ctx150
with _tf.TemporaryDirectory() as _d150:
    _oc150, _og150, _n150 = _cm.CACHE_DIR, _cm._get, [0]
    _cm.CACHE_DIR = pathlib.Path(_d150)
    def _down150(*a, **k): _n150[0] += 1; raise _cm.Unreachable("공공데이터포털에 접속하지 못했어요")
    _cm._get = _down150
    def _cf150(p): return _cm.CACHE_DIR / (_h150.md5(("u" + _j150.dumps(p, sort_keys=True)).encode()).hexdigest() + ".json")
    for _k in (1, 2):
        _cf150({"m": _k}).write_text('{"ok": %d}' % _k); _old = _t150.time() - 3 * 86400; _os.utime(_cf150({"m": _k}), (_old, _old))
    _err150 = _io150.StringIO()
    try:
        with _ctx150.redirect_stderr(_err150):
            _a150 = _cm.call_json("u", {"m": 1}, cache_days=0.5); _b150 = _cm.call_json("u", {"m": 2}, cache_days=1)
        check("R150 접속 실패 → 지난 저장본", _a150 == {"ok": 1} and _b150 == {"ok": 2})
        check("R150 저장본 안내 한 번·3일 전", _err150.getvalue().count("저장해 둔 자료") == 1 and "3일 전" in _err150.getvalue())
        check("R150 한 번 못 받으면 남은 달은 재시도 없이", _n150[0] == 1)
        try: _cm.call_json("u", {"m": 3}, cache_days=1); check("R150 저장본 없으면 한 줄", False)
        except SystemExit as e: check("R150 저장본 없으면 한 줄", "접속하지 못했어요" in str(e))
    finally: _cm.CACHE_DIR, _cm._get = _oc150, _og150
    _cm._STALE_TOLD.clear()
check("R150 인증키 거절은 저장본으로 넘기지 않음", not issubclass(SystemExit, _cm.Unreachable) and _cm.api_error("x", "SERVICE_KEY_IS_NOT_REGISTERED") != _cm.QUOTA_MSG)
import report as _rp150
_sp150 = _j150.loads((pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_s1 = _j150.loads(_j150.dumps(_sp150)); _s1["checklist"] = "등기부 확인"; _s1["recommendation"] = "A가 나아요"; _s1["candidates"][0]["verdict"] = None
check("R150 checklist·결론 글자 하나 → 목록으로 고침", _rp150.written_problem(_s1) is None and _s1["checklist"] == ["등기부 확인"]
      and _s1["recommendation"]["pick"] == "A가 나아요" and "<li>등기부 확인</li>" in _rp150.render(_s1))
_s2 = _j150.loads(_j150.dumps(_sp150)); _s2["candidates"][0]["checks"] = ["버티는 곳"]
check("R150 checks 모양 틀리면 그 칸 짚기", "1번째 후보의 checks" in (_rp150.written_problem(_s2) or ""))
_s3 = _j150.loads(_j150.dumps(_sp150)); _s3["subscription"] = "없음"
check("R150 subscription 글자면 모양 안내", "subscription은" in (_rp150.written_problem(_s3) or ""))
_s4 = _j150.loads(_j150.dumps(_sp150)); _s4["title"] = None
check("R150 title 비면 안내", "title 칸이 비어" in (_rp150.written_problem(_s4) or ""))
check("R150 예시 spec은 그대로 통과", _rp150.written_problem(_j150.loads(_j150.dumps(_sp150))) is None)
check("R150 SKILL·README 저장본 안내", "「저장해 둔 자료로」 줄도 전한다" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "SKILL.md").read_text(encoding="utf-8")
      and "저장해 둔 자료로 보여줘요" in (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8"))
with _tf.TemporaryDirectory() as _d150k:
    _ok150, _oe150 = _cm.KEY_FILE, _os.environ.pop("DATA_GO_KR_KEY", None)
    _cm.KEY_FILE = pathlib.Path(_d150k) / "k.key"; _cm.KEY_FILE.write_text("  \n\n")
    try: _cm.service_key(); check("R150 빈 키 파일 → 비어 있다고", False)
    except SystemExit as e: check("R150 빈 키 파일 → 비어 있다고", "있는데 비어 있어요" in str(e))
    finally:
        _cm.KEY_FILE = _ok150
        if _oe150 is not None: _os.environ["DATA_GO_KR_KEY"] = _oe150
# R151 대화 품질: 집 있는데 하나 더(budget 금지·multi_home_note), 청약 당첨 뒤 잔금(분양가 먼저)
_k151 = pathlib.Path(__file__).resolve().parent.parent / "k-realestate"
_sit151 = (_k151 / "rules" / "situations.md").read_text(encoding="utf-8")
import json as _j151
_lr151 = _j151.loads((_k151 / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
_sk151 = (_k151 / "SKILL.md").read_text(encoding="utf-8")
check("R151 multi_home_note 있음·LTV 0%", "LTV 0%" in _lr151.get("multi_home_note", "") and "처분조건부" in _lr151["multi_home_note"])
check("R151 집 있는데 하나 더 상황(budget 안 돌림)", "## 집 있는데 하나 더" in _sit151 and "처분조건부 문장까지" in _sit151 and "`budget.py`를 돌리지 않는다" in _sit151 and "multi_home_note" in _sit151)
check("R151 청약 당첨 뒤 상황(분양가 먼저)", "## 청약 당첨 뒤 중도금·잔금" in _sit151 and "첫 질문은 당첨된 주택형의 분양가" in _sit151)
check("R151 SKILL에서 두 상황으로 보냄", "「집 있는데 하나 더」" in _sk151 and "「청약 당첨 뒤」" in _sk151 and "`score.py`" in _sk151)
# R152 코드 품질: 청약 경쟁률 캐시를 접수 뒤 경과일로(지난 공고는 30일, 접수 직후는 6시간), find 최근 6개월 거래 한 곳에서
import subscription as _sb152, find as _fd152
check("R152 경쟁률 캐시 기간", [_sb152.competition_cache_days(d, "2026-12-14") for d in ("2026-12-14", "2026-12-07", "2026-12-01", "2026-10-01", "", None)]
      == [0.25, 0.25, 1, 30, 1, 1])
_seen152, _oa152 = [], _sb152._all
_sb152._all = lambda url, cond, cd, per=500: (_seen152.append(cd), [])[1]
try:
    _n152 = {"no": "X", "rank1": "2026-09-01"}; _sb152.attach_competition(_n152, "2026-12-14")
    _f152 = {"no": "Y", "rank1": "2026-12-20"}; _sb152.attach_competition(_f152, "2026-12-14")
finally: _sb152._all = _oa152
check("R152 지난 공고 경쟁률은 30일 캐시·접수 전은 호출 없음", _seen152 == [30] and _f152["competition_rank1"] == {})
_oc152 = _fd152.collect
_fd152.collect = lambda kind, code, n: (_seen152.append((kind, code, n)), [])[1]
try: _fd152.scan("11440", "마포구", 84); _fd152.size_counts(["11440"])
finally: _fd152.collect = _oc152
check("R152 find scan·size_counts 같은 6개월", _seen152[1:] == [("trade", "11440", 6)] * 2)
check("R152 성남 0건이면 같은 범위(경기도 성남시) 말고 더 넓게", "'경기도'로 넓히" in _sb152.empty_note("성남", 6)
      and "'경기도 수원시'로 넓히" in _sb152.empty_note("수원 영통", 6))
with _tf.TemporaryDirectory() as _d152:
    _oc152c, _og152 = _cm.CACHE_DIR, _cm._get
    _cm.CACHE_DIR = pathlib.Path(_d152); _cm._STALE_TOLD.clear()
    _cm._get = lambda url, params: '{"data": [], "matchCount": 0}'
    try:
        try: _sb152.notices("성남", 6); check("R152 청약 전국 0건 → 점검 안내(공고 없음 X)", False)
        except SystemExit as e: check("R152 청약 전국 0건 → 점검 안내(공고 없음 X)", "한 건도 돌려주지 않아요" in str(e))
        check("R152 빈 응답은 저장 안 함", not list(pathlib.Path(_d152).glob("*.json")))
        _cm._get = lambda url, params: '{"data": [{"HOUSE_NM": "A", "HSSPLY_ADRES": "경기도 성남시 분당구 정자동", "RCRIT_PBLANC_DE": "2026-12-01", "PBLANC_NO": "1"}], "matchCount": 1}'
        check("R152 정상 응답은 그대로", [n["name"] for n in _sb152.notices("성남", 6)] == ["A"])
    finally: _cm.CACHE_DIR, _cm._get = _oc152c, _og152; _cm._STALE_TOLD.clear()
check("R152 README에 청약 0건 안내", "청약홈이 지금 분양 공고를 한 건도 돌려주지 않아요" in (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8"))
# R153 새 기능: watch list 번호·remove 번호(같은 이름이 여러 곳일 때), 범위 밖 번호 안내, 기준도 같이 정리
try: _wt.remove_items(_wl141, "래미안"); check("R153 여러 곳 안내에 번호", False)
except SystemExit as e: check("R153 여러 곳 안내에 번호", "1번 마포구 래미안" in str(e) and "remove 1처럼" in str(e))
check("R153 숫자 이름 단지는 이름으로", _wt.pick_numbers(["2"], [{"area": "a", "apt": "2", "size": 84}]) is None and _wt.pick_numbers(["래미안"], _wl141) is None)
with _tf.TemporaryDirectory() as _h:
    _c = pathlib.Path(_h) / ".config" / "k-realestate"; _c.mkdir(parents=True); (_c / "watch.json").write_text(_j.dumps(_wl141), encoding="utf-8")
    _s = pathlib.Path(_h) / ".cache" / "k-realestate"; _s.mkdir(parents=True)
    (_s / "watch_state.json").write_text(_j.dumps({"마포구|래미안|84": ["a"], "부산 중구|신당|59": ["b"]}), encoding="utf-8")
    _r = _run("watch.py", "list", home=_h); _r2 = _run("watch.py", "remove", "9", home=_h); _r3 = _run("watch.py", "remove", "5", "1", home=_h)
    check("R153 list 번호·remove 번호 여러 개·기준 정리", _r.stdout.startswith("1. 마포구 래미안 84㎡") and "remove <번호>" in _r.stdout
          and _r2.returncode == 1 and "9번은 목록에 없어요" in _r2.stderr and "1~5번" in _r2.stderr
          and "감시 해제: 마포구 래미안 84㎡, 부산 중구 신당 59㎡" in _r3.stdout and len(_j.loads((_c / "watch.json").read_text())) == 3
          and _j.loads((_s / "watch_state.json").read_text()) == {})
check("R153 문서에 remove 번호", "`watch.py remove 2`처럼 `list`의 번호로" in _readme and "`watch.py remove 2`" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
# R154: SKILL.md 다듬기 - 청약 vs 매매 경로·새 상황 트리거
_d154 = re.search(r"^description: (.*)$", skill, re.M).group(1)
check("R154 청약 vs 매매는 생년월 먼저·당첨 뒤 경로", "청약 vs 매매" in skill and "첫 질문은 **생년월**" in skill and "「청약 당첨 뒤」" in skill
      and "## 청약 가점(「가점 몇 점이야」「청약 기다릴까 그냥 살까」)" in _sit and "## 청약 당첨 뒤" in _sit)
check("R154 트리거 당첨 뒤 잔금·집 있는데 하나 더", "청약 당첨됐는데 중도금·잔금" in _d154 and "집 있는데 하나 더" in _d154 and len(_d154) <= 1024)
# R155 스크립트 정확성: 남은 최고가보다 싼 뺀 거래는 peak_note에 안 적음 · 옆 구에 있는 단지 안내(전주 완산 → 덕진)
_e155 = [_mk59(f"2025{m:02d}", d, 50000 + d * 10) for m in range(1, 7) for d in (5, 20)] + [_mk59(f"2025{m:02d}", d, 62000) for m in range(7, 13) for d in (5, 20)]
_pb155 = _an.price_block(_e155 + [_mk59("202503", 25, 60000)], [f"2025{m:02d}" for m in range(12, 0, -1)])
check("R155 최고가보다 싼 뺀 거래는 peak_note X", _pb155["peak"] == 62000 and "peak_note" not in _pb155)
_osg155, _oc155 = _an.load_sgg, _an.collect
_an.load_sgg = lambda: {"52110": "전북특별자치도 전주시", "52111": "전북특별자치도 전주시 완산구", "52113": "전북특별자치도 전주시 덕진구", "11680": "서울특별시 강남구"}
_an.collect = lambda kind, code, n: [{"aptNm": "에코시티데시앙14블럭"}] * 3 if code == "52113" else [{"aptNm": "현대에코르"}]
try:
    _h155 = _an.sibling_gu_hit("52111", "전북특별자치도 전주시 완산구", "에코시티")
    check("R155 같은 시 옆 구에서 단지 찾음", _h155 == {"region": "전북특별자치도 전주시 덕진구", "region_code": "52113", "apt": "에코시티데시앙14블럭", "n": 3, "months": 12})
    check("R155 시 밑 구가 아니면 안 찾음", _an.sibling_gu_hit("11680", "서울특별시 강남구", "에코시티") is None
          and _an.sibling_gu_hit("52113", "전북특별자치도 전주시 덕진구", "없는이름") is None)
finally: _an.load_sgg, _an.collect = _osg155, _oc155
check("R155 문서에 elsewhere", "`elsewhere`" in skill and "`elsewhere`" in _readme)
# R160 README·설치: 홈 폴더가 git이어도 ZIP 폴더면 pull이 홈 저장소로 가지 않게 .git 확인, watch list 빈 목록 add 안내, 빠른 시작에 Claude Code 설치 링크
_rd160 = (_root.parent / "README.md").read_text(encoding="utf-8")
_su160 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
check("R160 설치 한 줄은 .git 있을 때만 pull(README·setup)", "if [ -d k-realestate-skill/.git ]" in _rd160 and "if [ -d k-realestate-skill/.git ]" in _su160
      and "if [ -d k-realestate-skill ]" not in _rd160 + _su160 and "「already exists」" in _rd160 and "「already exists」" in _su160)
check("R160 빠른 시작에 Claude Code 설치 링크", "claude.com/claude-code" in _rd160.split("### 직접 설치하기")[0].split("## 빠른 시작")[1])
with _tf.TemporaryDirectory() as _h160:
    check("R160 watch list 빈 목록이면 add 안내", "watch.py add" in _run("watch.py", "list", home=_h160).stdout)

# R156 대출·세금 최신성: 규제지역(LTV 40%) 지정도 연말 유지 여부 검토 중이라는 안내가 budget 토허 안내·규칙·README·예시 spec에 같이
_lr156 = budget.R
check("R156 규제지역 연말 검토 안내(budget 출력·규칙)", "규제지역(투기과열·조정대상) 지정도" in _lr156["land_permit_note"] and "63조의2" in _lr156["regulated_note"] and _lr156["as_of"] >= "2026-12-14")
check("R156 README 규제지역 연말 검토·기준일", "유지 여부를 검토 중" in (_repo / "README.md").read_text(encoding="utf-8") and f"대출 기준 ({_lr156['as_of']})" in (_repo / "README.md").read_text(encoding="utf-8"))

# R157 스크립트 정확성: 앞뒤 3개월 거래가 적어도 6개월로 넓혀 혼자 튄 최고가를 뺀다(서귀포 동호아트리움 4.3억)
_sp157 = [_mk59(ym, 5, p) for ym, p in [("202502", 37000), ("202503", 34600), ("202503", 36000), ("202504", 37300), ("202504", 34500),
          ("202508", 43000), ("202509", 33000), ("202509", 36500), ("202601", 33500)]]
_t157, _l157, _w157 = _rt.peak_deal(_sp157)
check("R157 둘레 거래 적은 튀는 최고가는 6개월로 넓혀 뺌", _rt.deal_price(_t157) == 37300 and [_rt.deal_price(r) for r in _l157] == [43000] and not _w157)
_last157 = _rt.peak_deal([_mk59(ym, 5, p) for ym, p in [("202502", 37000), ("202503", 34600), ("202504", 36000), ("202508", 45000)]])
check("R157 뒤 거래 없는 튀는 마지막 거래는 확인 대기", _rt.deal_price(_last157[0]) == 37000 and len(_last157[2]) == 1 and not _last157[1])

check("R157 오타 짐작은 첫 글자 같은 이름 먼저(강낭구 → 강남·강동)", _rt.suggest_sgg("강낭구")[:2] == ["서울특별시 강남구", "서울특별시 강동구"])

# R158 대화 품질: 지역 흐름은 모든 평형·단지·평형 묶음(「84㎡는」「254곳」 X), 고점 질문 표는 열 나누기, 평형 가정 한 줄
check("R158 region_trend basis(모든 평형·묶음 수)", "모든 평형" in _rg37.get("basis", "") and "6묶음" in _rg37["basis"]
      and "basis" not in _an.region_block(_rows37[:13], _ms37))
_sit158 = (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("## 동네 흐름")[1].split("## ")[0]
check("R158 동네 흐름 문서: 평형 붙이지 않기·최고가 열 분리·84㎡ 가정", "단지·평형 묶음 수" in _sit158 and "84㎡는 1년" not in _sit158
      and "쉼표로 붙이지 않는다" in _sit158 and "84㎡(34평형) 기준이에요" in _sit158 and "`basis`" in skill)

# R159 리포트 디자인: 거래 끊긴 단지는 「마지막 시세」·비교표에 그 달, 결론을 다른 이름(headline)으로 써도 받기, 막히는 곳 안 끊기
import json as _j159, report as _rp159
_spec159 = _j159.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_spec159["recommendation"] = {"headline": "결론 다른 이름", "reasons": ["이유"]}
check("R159 recommendation.headline → 결론", _rp159.written_problem(_spec159) is None and _spec159["recommendation"]["pick"] == "결론 다른 이름")
_h159 = _rp159.render(_spec159)
check("R159 거래 끊긴 단지 「마지막 시세」·비교표 달", _h159.count("마지막 시세") == 1 and "(2026.05~06 거래)" in _h159
      and _rp159.idle_months(_spec159["candidates"][0]["analysis"]["monthly"]) < _rp159.STALE_MONTHS)
check("R159 막히는 곳 한 덩어리", '막히는 곳: <span class="nw">' in _h159)
_spec159["recommendation"] = {"reasons": ["이유"]}; _rp159.written_problem(_spec159)
check("R159 결론 없으면 빈 칸 X", 'class="pick"' not in _rp159.render(_spec159))

# R161 용어·원칙: 토허 4개월(허가일)·2년(등기) 기산, 등기부 갑구·을구, 묵시적 갱신 뒤 3개월 해지, 갈아타기 처분 조건 지역, 기준일 맞춤
_g161 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_c161 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_p161 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R161 토허 입주·거주 기산점", "허가받은 날부터 4개월" in _g161 and "산 날(등기)부터 2년" in _g161)
check("R161 등기부 갑구·을구", "「갑구」" in _g161 and "「을구」" in _g161)
check("R161 타임라인 묵시적 갱신 뒤 3개월", "제6조의2" in _c161 and "수도권·규제지역에서 갈아타기로 주담대" in _c161)
check("R161 용어·원칙 기준일 12-13 남지 않음", "2026-12-13 기준" not in _g161 + _p161)

# R162 에러·예외: 키 앞 라벨·끝 문장부호, watch 번호 하나·--옵션 명령
_k162 = "A" * 64
check("R162 키 라벨·두 개·끝 「。」 골라 읽기", _cm.clean_key("Encoding " + _k162) == _k162 and _cm.clean_key("일반 인증키 " + _k162) == _k162
      and _cm.clean_key(_k162 + " " + "B" * 64) == _k162 and _cm.clean_key(_k162 + "。") == _k162 and _cm.clean_key("abc def") == "abc def")
check("R162 doctor 라벨 붙은 키는 통과·진짜 빈칸은 잡기", _dr.key_problems("Encoding " + _k162) == [] and _dr.key_problems("a" * 30 + " " + "b" * 30))
try: _wt.pick_numbers(["3"], [{"area": "마포구", "apt": "가", "size": 84}]); _m162 = ""
except SystemExit as e: _m162 = str(e)
check("R162 목록 하나면 1~1번 대신 1번 하나", "1번 하나예요" in _m162 and "1~1" not in _m162)
try: _wt.main(["check", "--days", "0"]); _m162b = ""
except SystemExit as e: _m162b = str(e)
check("R162 watch --옵션을 명령으로 읽지 않기", _m162b.startswith("watch.py에는 --옵션이 없어요: --days"))

# R163 대화 품질: 「신축」 find --since, 나뉜 구 표기
import find as _fd163, argparse as _ap163, datetime as _dt163
check("R163 --since 연도·N년", _fd163.since_arg("2016") == 2016 and _fd163.since_arg("10년") == _dt163.date.today().year - 10 and _fd163.since_arg("2016년") == 2016)
try: _fd163.since_arg("abc"); _m163 = ""
except _ap163.ArgumentTypeError as e: _m163 = str(e)
check("R163 --since 이상한 값 안내", "준공 연도" in _m163 and not _m163.startswith("--since"))
check("R163 built_since 준공 모름은 뺌", _fd163.built_since([[{"build_year": 2020}, {"build_year": 1998}, {"build_year": None}]], 2016) == [[{"build_year": 2020}]])
check("R163 SKILL 신축 --since·regions 나뉜 구 표기", "--since 10년" in (_root / "SKILL.md").read_text(encoding="utf-8")
      and "검단구(옛 서구)」처럼 붙이지 않는다" in (_root / "rules" / "regions.md").read_text(encoding="utf-8"))

# R164 코드 품질: 단지 이름 견주기는 이름마다 한 번(거래마다 X), watch 옆 구 안내 정리
import rt as _rt164, analyze as _an164, watch as _wt164
_r164 = lambda n, d="가동": {"aptNm": n, "umdNm": d}
_rows164 = [_r164("목동신시가지7"), _r164("래미안1단지"), _r164("래미안2단지"), _r164("래미안1단지"), _r164("래미안2단지"), _r164("래미안3단지", "나동")] * 50
_calls164, _nk164 = [], _rt164.name_key
_rt164.name_key = lambda x: (_calls164.append(x), _nk164(x))[1]
try: _m164 = _rt164.match_complex(_rows164, "래미안")
finally: _rt164.name_key = _nk164
check("R164 match_complex 이름마다 한 번만 정규화", len(_calls164) <= 6 and _m164 == [("래미안1단지", 100), ("래미안2단지", 100), ("래미안3단지", 50)])
check("R164 match_complex 단지 붙인 이름·비슷한 이름", _rt164.match_complex(_rows164, "목동신시가지7단지") == [("목동신시가지7", 50)]
      and all(c == 0 for _, c in _rt164.match_complex(_rows164, "래미얀1단지")))
check("R164 pick_names 동 겹침 그대로", _an164.pick_names(_rows164, "래미안", _rt164.match_complex(_rows164, "래미안")) == ["래미안1단지", "래미안2단지"])
_o164 = (_wt164.locate_complex, _wt164.collect, _wt164.sibling_gu_hit, _wt164.load_sgg)
_wt164.locate_complex = lambda a, b: ("52111", "")
_wt164.collect = lambda k, c, n: [_r164("효자현대")]
_wt164.load_sgg = lambda: {}
_wt164.sibling_gu_hit = lambda c, n, a, typo=False: {"region": "전북특별자치도 전주시 덕진구", "apt": "에코시티더샵", "n": 3}
try:
    try: _wt164.complex_pick({"area": "완산구", "apt": "에코시티", "size": 84}); _e164 = ""
    except ValueError as e: _e164 = str(e)
finally: _wt164.locate_complex, _wt164.collect, _wt164.sibling_gu_hit, _wt164.load_sgg = _o164
check("R164 watch 옆 구 안내", _e164 == "완산구에서 '에코시티' 거래를 못 찾았어요. 같은 전주시의 덕진구에 '에코시티더샵' 거래가 있어요(최근 12개월 3건). 지역을 '전주시 덕진구'로 넣어 다시 add 해 주세요")

# R165 새 기능: watch summary 2·summary 래미안·summary 수성구로 한 단지(지역)만, 줄 앞에 list 번호, 「summary 2」 한 덩어리도
_it165 = [{"area": "마포구", "apt": "마포래미안푸르지오", "size": 84}, {"area": "노원구", "apt": "상계주공7", "size": 41},
          {"area": "대구 수성구", "apt": "수성효성해링턴플레이스", "size": 84}]
_n165 = lambda *a: [n for n, _ in _wt.summary_pick(list(a), _it165)]
check("R165 summary 고르기: 없음=전부·번호·2번·이름 일부·띄어쓴 이름·지역+이름·지역만",
      _n165() == [1, 2, 3] and _n165("3", "1") == [1, 3] and _n165("2번") == [2] and _n165("래미안") == [1]
      and _n165("상계", "주공7") == [2] and _n165("마포구", "래미안") == [1] and _n165("수성구") == [3] and _n165("대구") == [3])
def _e165(*a):
    try: _wt.summary_pick(list(a), _it165); return ""
    except SystemExit as e: return str(e)
check("R165 summary 없는 번호·이름·지역 안내에 번호 목록",
      "9번은 목록에 없어요" in _e165("9") and "감시 목록에 없는 단지예요: 노원구 래미안" in _e165("노원구", "래미안")
      and _e165("강남구").startswith("강남구에는 감시 중인 단지가 없어요") and "\n2. 노원구 상계주공7 41㎡" in _e165("없는단지"))
check("R165 summary 줄 앞 list 번호(번호 없으면 「- 」 그대로)",
      _wt.summary_line(_it45, _rows45, num=2).startswith("2. ") and _wt.summary_line(_it45, _rows45).startswith("- "))
import json as _js165, tempfile as _tf165
_h165 = _tf165.mkdtemp(); (pathlib.Path(_h165) / ".config" / "k-realestate").mkdir(parents=True)
(pathlib.Path(_h165) / ".config" / "k-realestate" / "watch.json").write_text(_js165.dumps(_it165, ensure_ascii=False), encoding="utf-8")
_rc, _o = _run90(str(_root / "scripts" / "watch.py"), "summary 9", home=_h165)
check("R165 「summary 9」 한 덩어리도 명령으로(모르는 명령 X)", _rc == 1 and "9번은 목록에 없어요" in _o and "모르는 명령" not in _o)
check("R165 문서: 사용법·situations·README에 summary 번호", "summary [번호|단지명]" in _wt.USAGE
      and "`watch.py summary 2`" in (_root / "rules" / "situations.md").read_text(encoding="utf-8")
      and "`python3 watch.py summary 2`" in (_repo / "README.md").read_text(encoding="utf-8"))

# R166 SKILL.md 다듬기: description 빈 트리거(포기·가계약금·신축·영어), 포기할까 → 매수 시점
_s166 = (_root / "SKILL.md").read_text(encoding="utf-8")
_d166 = re.search(r"^description: (.*)$", _s166, re.M).group(1)
check("R166 트리거 포기·가계약금·신축·영어(1024자 안)", all(w in _d166 for w in ("내 집 마련 포기할까", "가계약금 돌려받을", "신축 아파트", "buy a home in Korea")) and len(_d166) <= 1024)
_sit166 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R166 포기할까 → 매수 시점(단정 X)", "포기할까" in _sit166.split("## 매수 시점")[1].split("\n## ")[0] and "「포기할까」" in _s166.split("매수 시점")[1][:40])

# R167 스크립트 정확성: 붙여 쓴 「인천서구」도 개편 안내, 동네 이름(여의도·위례)은 어느 구인지 안내
from rt import resolve_sgg as _rs167, AmbiguousRegion as _AR167, NEIGHBORHOODS as _NB167, load_sgg as _ls167
def _e167(q):
    try: _rs167(q); return None
    except _AR167 as e: return e
_e = _e167("인천서구")
check("R167 붙여 쓴 인천서구·인천광역시중구도 새 구 안내", _e is not None and _e.names == ["인천광역시 서해구", "인천광역시 검단구"] and "개편" in str(_e)
      and _e167("인천광역시중구").names == ["인천광역시 제물포구", "인천광역시 영종구"])
check("R167 동네 이름 → 그 구(여의도·잠실동·판교신도시·목동역)", _e167("여의도").names == ["서울특별시 영등포구"] and "동네 이름" in str(_e167("여의도"))
      and _e167("잠실동").names == ["서울특별시 송파구"] and _e167("판교신도시").names == ["경기도 성남시 분당구"] and _e167("목동역").names == ["서울특별시 양천구"])
check("R167 여러 구에 걸친 위례는 셋 다", _e167("위례").names == ["서울특별시 송파구", "경기도 성남시 수정구", "경기도 하남시"] and "걸쳐" in str(_e167("위례")))
check("R167 동네 표의 시군구 이름이 sgg.json에 다 있음", set(n for v in _NB167.values() for n in v) <= set(_ls167().values()))
check("R167 오타 짐작은 그대로(강낭구)", "혹시 서울특별시 강남구" in str(_e167("강낭구")) and _e167("마포구") is None)
from subscription import empty_note as _en167
check("R167 청약 0건도 동네 이름 안내", "서울특별시 영등포구에 있어요" in _en167("여의도", 6))

# R168: 한국은행 조회가 안 될 때 쓰는 기본 금리는 공식 최신 평균(2026-10 4.98%) 근처, 어느 달 기준인지 안내
_og168 = _rt68.get_rates
try:
    _rt68.get_rates = lambda: (_ for _ in ()).throw(_rt68.RatesError("x"))
    _p168 = budget.pick_rate()
finally: _rt68.get_rates = _og168
check("R168 기본 금리 5%·기준 달 안내", _p168[0] == 5.0 and "2026-10 한국은행 주담대 신규 평균 4.98% 기준" in _p168[1] and "--rate" in _p168[1])
check("R168 기본 금리 출처(ECOS) sources에", any("ecos.bok.or.kr" in u for u in budget.R["sources"]))

# R169: summary 마지막 날 거래가 여러 건이면 다 보인다(시각이 없어 한 건만 고르면 analyze 최근 거래 목록과 달랐음, 창원 성원 59㎡)
_ms169 = _wt.months_back(6)
_r169 = [_mk45(_ms169[2], 3, 23000), _mk45(_ms169[1], 5, 23700), _mk45(_ms169[0], 1, 25800), _mk45(_ms169[0], 1, 23100)]
_s169 = _wt.summary_line(_it45, _r169)
check("R169 같은 날 여러 건은 모두", "2.58억·2.31억(같은 날 2건)" in _s169 and "특이" not in _s169)
check("R169 하루 한 건이면 그대로", "(같은 날" not in _wt.summary_line(_it45, _r169[:3]))

# R170: 갈아타기 지역 모호하면 소득보다 6번 먼저·5번 묻기 전 「없다고 보고」 표 X·최고가 대비는 말로
_sit170 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R170 갈아타기 지역 모호 6번 먼저", "다음 질문은 6번" in skill and "소득(4번)보다 먼저 6번" in _sit170)
check("R170 5번 묻기 전 표 X", "5번을 안 묻고" in skill and "그 대출 말고 신용대출·할부" in _sit170)
check("R170 최고가 대비 부호만 X", "「시세는 -3.5%」 X" in skill and "최고가보다 -17.9%" not in _sit170)

# R171 리포트 디자인: 예산의 금리 안내(rate_note·stress_type_note)도 보이게, 거래량 칸 「신고 끝난 5~10월: 직전보다 +260%」(좁은 칸 잘림 X), 예시 날짜 = 규칙 기준일
import report as _rp171
_n171 = _rp171.budget_notes({"stress_type_note": "변동금리 기준이에요", "rate_note": "금리를 다시 확인하세요"})
check("R171 예산 안내에 stress_type_note·rate_note", "변동금리 기준" in _n171 and "다시 확인" in _n171)
_vs171 = _rp171.vol_sub({"last6m": 42, "prev6m": 9, "settled": {"months": "2026.05~2026.10", "change_pct": 260.0}})
check("R171 거래량 칸 신고 끝난 구간·큰 증감은 소수점 없이", "신고 끝난 5~10월: 직전보다 +260%" in _vs171 and "260.0" not in _vs171)
check("R171 해를 넘는 구간은 연도 둘 다", _rp171.settled_span("2025.12~2026.05") == "25.12~26.05" and _rp171.settled_span(None) == "")
check("R171 예시 spec 날짜 = 규칙 기준일", _spec123["rules_as_of"] == _j.loads((_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))["as_of"])

# R172 README·설치: Claude 설치 순서의 빈틈(견줄 원본 없음·거절 뒤 키 확인·윈도우 git 없음 ZIP·PowerShell 한 줄씩)
_rd172 = (_root.parent / "README.md").read_text(encoding="utf-8")
_su172 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
check("R172 견줄 원본 없어도 묻기", "견줄 원본이 없을 때도" in _rd172 and "견줄 원본이 없을 때도" in _su172 and "`ls -l`에" not in _rd172 + _su172)
check("R172 윈도우 git 없음 ZIP 명령", 'Expand-Archive "$HOME\\k-realestate-skill.zip"' in _rd172 and "Expand-Archive" in _su172 and 'Rename-Item "$HOME\\k-realestate-skill-main" k-realestate-skill' in _rd172)
check("R172 ZIP 받기는 실패 감지(-f)·남은 -main 폴더 지우고 풀기", _rd172.count("curl -fL -o k-realestate-skill.zip") == 2 and "curl -L -o" not in _rd172 + _su172
      and "rm -rf k-realestate-skill-main && unzip" in _su172)
check("R172 PowerShell 실패 뒤 멈춤", "한 줄씩 쳐서 오류가 나면 거기서 멈추고" in _rd172 and "`pull` 줄에서 오류가 나면" in _rd172 and "`pull`에서 오류가 나면 멈춘다" in _su172)
check("R172 파이썬 설치도 직접", "파이썬이 없을 때만 그 설치를 직접" in _rd172)

# R173 용어·원칙: 특이 거래는 싸거나 비싼 쪽 모두(rt.is_unusual), 등기부 신탁·방문 수수료
_g173 = (_root / "rules/glossary.md").read_text(encoding="utf-8")
_c173 = (_root / "rules/contract_timeline.md").read_text(encoding="utf-8")
_s173 = (_root / "SKILL.md").read_text(encoding="utf-8")
import rt as _rt173
check("R173 특이 = 양쪽(코드·용어·SKILL)", _rt173.is_unusual(130, 100) and _rt173.is_unusual(70, 100)
      and "20% 넘게 싸거나 비싼 거래는 「특이」" in _g173 and "가족 간·특수 평면" in _s173)
check("R173 등기부 신탁", "- 신탁: 갑구에 「신탁」" in _g173 and "가처분·신탁 있는지" in _c173)
check("R173 등기소 방문 수수료", "등기소 방문 1,600원" in _g173)

# R174 에러·예외: 짧은 --months로 못 찾은 실제 단지, 중단 줄 중복 이름, report budget 오류·숫자 칸
def _r174(apt, ym, day=5): return {"aptNm": apt, "umdNm": "아현동", "excluUseAr": "84.9", "dealYear": ym[:4], "dealMonth": ym[4:], "dealDay": day,
                                    "dealAmount": "100,000", "ym": ym, "floor": 3, "dealingGbn": "중개거래"}
_oc174 = _an.collect
try:
    _an.collect = lambda kind, code, n: [_r174("마포래미안푸르지오3단지", "202611", 28), _r174("마포래미안푸르지오1단지", "202608")] if n >= 36 else []
    _o174 = _an.older_hit("11440", "마포래미안푸르지오", 1)
    check("R174 짧은 기간에 없는 실제 단지 → 마지막 거래 안내", _o174 == {"apt": "마포래미안푸르지오3단지", "last": "2026.11.28"}
          and _an.older_hit("11440", "없는이름", 1) is None and _an.older_hit("11440", "마포래미안푸르지오", 36) is None
          and _an.older_hit("11440", "아파트", 1) is None)
finally: _an.collect = _oc174
check("R174 중단 줄 같은 단지 한 번만", _wt.stopped_line([{"apt": "A"}, {"apt": "A"}, {"apt": "B"}], 0, "키") == "[중단] 확인하지 못한 단지: A, B. 이유: 키")
_s174 = _j150.loads(_j150.dumps(_sp150)); _s174["budget"] = {"error": "지역 못 찾음"}
check("R174 budget 오류 결과는 빈 예산 칸 대신 안내", "budget이 오류 결과" in (_rp150.written_problem(_s174) or ""))
_s174 = _j150.loads(_j150.dumps(_sp150)); _s174["budget"] = 5
check("R174 budget 숫자면 모양 안내", "budget은 budget.py 결과" in (_rp150.written_problem(_s174) or ""))
_s174 = _j150.loads(_j150.dumps(_sp150)); _s174["candidates"][0]["verdict"] = 3
check("R174 verdict 숫자도 그림", _rp150.written_problem(_s174) is None and "<span class=\"verdict ok\">3</span>" in _rp150.render(_s174))

# R175 대화 품질: 덧붙임 2줄 한도가 세금·단지 진단 첫 답장에도, 감면 조건은 짧게
_fu175 = skill.split("초급 첫 답장")[1].split("\n")[0]
check("R175 초급 덧붙임 2줄 한도가 세금·단지 진단에도", "(예산·세금·단지)" in _fu175 and "합쳐 2줄까지" in _fu175)
check("R175 감면 조건 한 줄·단지 덧붙임 순서", "3년 안 팔거나 세 주면" in _fu175 and _fu175.index("area_auto_note") < _fu175.index("거래량"))

import budget as _bg175
check("R175 취득세 출처 키(공식 법령)", "법제처" in _bg175.ACQ_SOURCE and "acq_source" in skill and '"acq_source": ACQ_SOURCE' in open("k-realestate/scripts/budget.py", encoding="utf-8").read())

# R176 코드 품질: report 실행부를 load_spec·candidates_problem·save_page로 나눔(안내 문구 그대로)
_cp176 = _rp150.candidates_problem
check("R176 candidates_problem 필수칸·목록·빈 목록", "빠졌어요: candidates" in _cp176({"title": "t", "date": "d"})
      and "후보 목록" in _cp176({"title": "t", "date": "d", "candidates": {}}) and "비어 있어요" in _cp176({"title": "t", "date": "d", "candidates": []}))
check("R176 candidates_problem 오류·일부만·정상", "2번째 후보의 analysis가 오류 결과예요(x)" in _cp176({"title": "t", "date": "d", "candidates": [_sp150["candidates"][0], {"analysis": {"error": "x"}}]})
      and "1번째 후보의 analysis가 비었거나" in _cp176({"title": "t", "date": "d", "candidates": [{"analysis": {"apt": "a"}}]})
      and _cp176(_sp150) is None)
with _tf.TemporaryDirectory() as _d176:
    _p176 = pathlib.Path(_d176)
    _o176, _rn176 = _rp150.save_page("<p>x</p>", _p176 / "s.json", _p176 / "out" / "r.txt")
    check("R176 save_page .html 붙이고 폴더 만들기", _rn176 and _o176.name == "r.txt.html" and _o176.read_text() == "<p>x</p>")
_it176 = [{"apt": "B", "area": "강남구", "size": 84}, {"apt": "A", "area": "마포구", "size": 84}, {"apt": "A", "area": "송파구", "size": 84}]
try: _wt.remove_items(_it176, "A"); _m176 = ""
except SystemExit as e: _m176 = str(e)
check("R176 watch 여러 곳 remove → 첫 번호 안내", "remove 2처럼" in _m176 and "2번" in _m176 and "3번" in _m176)

# R177 새 기능: rates.py --fx 환율(한국은행 매매기준율)·--amount 원/만원 환산
import rates as _rs177
check("R177 통화 이름 알아듣기", [_rs177.fx_code(w) for w in ("USD", "달러", "$", "엔", "위안", "btc")] == ["usd", "usd", "usd", "jpy", "cny", None])
_fx177 = {"currency": "JPY", "krw": 816.53, "unit": 100, "date": "2026-12-11"}
_cv177 = _rs177.convert(_fx177, 10000000)
check("R177 엔은 100엔당으로 환산·만원 반올림", _cv177["won"] == 81653000 and _cv177["man_won"] == 8165 and _cv177["amount"] == 10000000 and "대략" in _cv177["note"] and "100 JPY당" in _cv177["note"])
check("R177 달러 환산", _rs177.convert({"currency": "USD", "krw": 1319.6, "unit": 1, "date": "2026-12-11"}, 300000)["man_won"] == 39588)
with _tf.TemporaryDirectory() as _h:
    _oc = _rs177.CACHE_DIR; _rs177.CACHE_DIR = pathlib.Path(_h); _ou = _rs177.urllib.request.urlopen
    _seen177 = []
    def _fake177(url, *a, **k):
        _seen177.append(url)
        return _R('{"StatisticSearch":{"row":[{"TIME":"20261211","DATA_VALUE":"1,319.6"},{"TIME":"20261210","DATA_VALUE":"1318.2"}]}}')
    try:
        _rs177.urllib.request.urlopen = _fake177
        _g177 = _rs177.get_fx("usd")
        check("R177 날마다 환율: 가장 늦은 날·쉼표 숫자·D 주기", _g177["krw"] == 1319.6 and _g177["date"] == "2026-12-11" and "/731Y001/D/" in _seen177[0] and "/0000001" in _seen177[0])
        _rs177.get_fx("usd"); check("R177 환율 하루 캐시(두 번째는 호출 안 함)", len(_seen177) == 1)
        _cf177 = _rs177.CACHE_DIR / "fx_usd.json"; _os.utime(_cf177, (_tm66.time() - 2 * 86400,) * 2)
        def _down177(*a, **k): raise _ue.URLError("down")
        _rs177.urllib.request.urlopen = _down177
        check("R177 접속 실패 → 지난 환율 stale", _rs177.get_fx("usd").get("stale") is True)
        try: _rs177.get_fx("eur"); check("R177 캐시 없이 접속 실패 안내", False)
        except _rs177.RatesError as e: check("R177 캐시 없이 접속 실패 안내", "접속하지 못했어요" in str(e))
    finally: _rs177.urllib.request.urlopen = _ou; _rs177.CACHE_DIR = _oc
for _args, _want in ((("rates.py", "--fx", "btc"), "모르는 통화"), (("rates.py", "--amount", "3"), "--fx와 같이"),
                     (("rates.py", "--fx", "usd", "--amount", "abc"), "못 읽었어요"), (("rates.py", "--fx"), "뒤에 값을"),
                     (("rates.py", "--fx", "usd", "--amount", "-5"), "0보다 큰 금액")):
    _r = _run(*_args); check(f"R177 rates 오류 안내: {' '.join(_args[1:])}", _r.returncode != 0 and _want in _r.stderr)
check("R177 rates --help에 --fx", "--fx usd" in _run("rates.py", "--help").stdout)
_sit177 = open("k-realestate/rules/situations.md", encoding="utf-8").read()
check("R177 외화는 rates --fx로(SKILL·situations·README)", "`rates.py --fx`" in skill and "rates.py --fx" in _sit177 and "converted.man_won" in _sit177
      and "rates.py --fx usd --amount" in open("README.md", encoding="utf-8").read())

# R179 스크립트 정확성: rates --amount 한글 단위(30만·5천만·1억2천만)·통화 별칭·원화 안내·조사
check("R179 --amount 한글 단위", [_rs177.parse_amount(t) for t in ("30만", "5천만엔", "1억2천만", "2만5천", "$300,000", "300,000달러", "3.5")]
      == [3e5, 5e7, 1.2e8, 25000, 3e5, 3e5, 3.5])
check("R179 통화 별칭(엔화·미화·US$·위안화)", [_rs177.fx_code(w) for w in ("엔화", "미화", "US$", "위안화", "€")] == ["jpy", "usd", "usd", "cny", "eur"])
for _args, _want in ((("rates.py", "--fx", "원", "--amount", "3"), "원화는 바꿀 필요 없어요"), (("rates.py", "--fx", "비트코인"), "모르는 통화예요(비트코인)"),
                     (("rates.py", "--fx", "usd", "--amount", "만"), "못 읽었어요"), (("rates.py", "--fx", "usd", "--amount", "30만x"), "못 읽었어요")):
    _r179 = _run(*_args); check(f"R179 {' '.join(_args[1:])} → 안내", _r179.returncode != 0 and _want in _r179.stderr + _r179.stdout)

# R369 새 기능: rates --fx 통화 22개(파운드·캐나다·호주·홍콩·대만·싱가포르 달러·베트남 동 등), --amount 통화가 --fx와 다르면 안내
check("R369 새 통화 이름", [_rs177.fx_code(w) for w in ("GBP", "파운드화", "호주 달러", "HK$", "대만달러", "싱달러", "베트남동", "루피아", "루피", "텡게")]
      == ["gbp", "gbp", "aud", "hkd", "twd", "sgd", "vnd", "idr", "inr", "kzt"])
check("R369·R381 통화 코드 43개·코드 겹침 없음·100단위는 엔·동·루피아", len(_rs177.FX) == 43 and len({v[0] for v in _rs177.FX.values()}) == 43
      and {k for k, v in _rs177.FX.items() if v[2] == 100} == {"jpy", "vnd", "idr"} and all(v in _rs177.FX for v in _rs177.FX_ALIAS.values()))
check("R369 --amount 새 통화 글자 빼고 읽기", [_rs177.parse_amount(t) for t in ("5만홍콩달러", "C$50만", "300만 동", "£2만", "1억 루피아")] == [5e4, 5e5, 3e6, 2e4, 1e8])
check("R369 --amount 통화 찾기(그냥 달러는 달러 통화 모두)", [_rs177.amount_currency(t) for t in ("5만 홍콩달러", "$300,000", "50만 달러", "¥500만", "30만", "300만동")]
      == ["hkd", "dollar", "dollar", None, None, "vnd"])   # R381: 그냥 「달러」는 여전히 dollar
check("R369 베트남 동 100동당 환산", _rs177.convert({"currency": "VND", "krw": 5.1, "unit": 100, "date": "2026-12-14"}, 1e9)["man_won"] == 5100)
for _args, _want in ((("rates.py", "--fx", "usd", "--amount", "5만 홍콩달러"), "--fx hkd"), (("rates.py", "--fx", "eur", "--amount", "$5만"), "통화(usd)가 달라요"),
                     (("rates.py", "--fx", "xyz"), "rates.py --help")):
    _r369 = _run(*_args); check(f"R369 {' '.join(_args[1:])} → 안내", _r369.returncode != 0 and _want in _r369.stderr)
check("R369 --help 통화 목록에 새 통화", all(c in _run("rates.py", "--help").stdout for c in ("gbp", "twd", "vnd(100동당)", "idr(100루피아당)")))
check("R369·R381 README·situations 통화 43개 안내", "통화 43개" in open("README.md", encoding="utf-8").read() and "통화 43개" in _sit177)

# R381 새 기능: rates --fx 통화 22→43개(ECOS 731Y001 값 있는 통화 전부), 여러 나라가 쓰는 이름(페소·파운드·루피)은 --fx 통화에 맞춰,
# 나라를 모르는 이름(리얄·크로네)은 골라 달라고, 한국은행 고시가 없는 통화(숨 등)는 달러로 넣으라고
check("R381 새 통화 이름", [_rs177.fx_code(w) for w in ("TRY", "리라", "터키 리라", "헤알", "레알", "멕시코 페소", "랜드", "셰켈", "즐로티", "크로나", "사우디리얄", "이집트파운드")]
      == ["try", "try", "try", "brl", "brl", "mxn", "zar", "ils", "pln", "sek", "sar", "egp"])
check("R381 R369 별칭은 그대로(페소=필리핀·파운드=영국·루피=인도)", [_rs177.fx_code(w) for w in ("페소", "파운드", "루피")] == ["php", "gbp", "inr"])
check("R381 --help 통화 목록 43개", all(c in _run("rates.py", "--help").stdout for c in ("try(리라)", "brl", "egp", "모두 43개")))
check("R381 --amount 통화 이름 빼고 읽기", [_rs177.parse_amount(t) for t in ("100만리라", "50만 멕시코페소", "10만 헤알", "1만디나르")] == [1e6, 5e5, 1e5, 1e4])
check("R381 여러 나라 이름은 공통 이름으로", [_rs177.amount_currency(t) for t in ("50만페소", "10만파운드", "500만루피", "100만리라", "5만 이집트파운드")]
      == ["페소", "파운드", "루피", "try", "egp"])
for _args, _want in ((("rates.py", "--fx", "리얄"), "리얄은 여러 나라가 쓰는 이름이에요. sar(사우디아라비아)·qar(카타르)"),
                     (("rates.py", "--fx", "크로네"), "--fx dkk"), (("rates.py", "--fx", "디나르"), "kwd(쿠웨이트)"),
                     (("rates.py", "--fx", "숨", "--amount", "1억"), "우즈베키스탄 숨은 한국은행이 환율을 내지 않는 통화예요"),
                     (("rates.py", "--fx", "LKR"), "스리랑카 루피는"),
                     (("rates.py", "--fx", "usd", "--amount", "10만 이집트파운드"), "통화(egp)가 달라요"),
                     (("rates.py", "--fx", "mxn", "--amount", "50만 필리핀페소"), "통화(php)가 달라요"),
                     (("rates.py", "--fx", "php", "--amount", "5만파운드"), "통화(gbp)가 달라요"),
                     (("rates.py", "--fx", "usd", "--amount", "5만디나르"), "통화(디나르)가 달라요. 예: python3 rates.py --fx kwd")):
    _r381 = _run(*_args); check(f"R381 {' '.join(_args[1:])} → 안내", _r381.returncode != 0 and _want in _r381.stderr)

# R178: SKILL.md 다듬기 - 외화는 SKILL에서 바로 rates --fx로, 영어 답장엔 만 원 X, 특약 트리거
check("R178 SKILL 트리거 특약·중복 청약 경쟁률 뺌", "특약 뭐 넣어" in _desc and '"청약 경쟁률"' not in _desc and "청약 경쟁률" in _desc)
check("R178 영어 답장엔 만 원 대신 ₩M·₩B", "영어 답장엔 「만 원」을 쓰지 않고 ₩M·₩B로" in _sit177)

# R180 대출·세금 규칙 최신성: README 대출 기준표 숫자 = loan_rules(LTV·생애최초 감면·위험가중치 대출 4억)
_R = budget.R
check("R180 README LTV = loan_rules", f"규제지역 {round(_R['ltv']['regulated']*100)}% · 비규제 {round(_R['ltv']['non_regulated']*100)}%" in _readme)
check("R180 README 생애최초 감면 = loan_rules", f"{_R['acq_tax_first_home_relief_price_max']//10000}억 이하 집이면 {_R['acq_tax_first_home_relief_cap']}만 원까지 감면" in _readme)
check("R180 README 위험가중치 대출 기준 = loan_rules", f"{_R['risk_weight_loan_over']//10000}억 넘게 빌리고" in _readme)
check("R180 README 스트레스 가산 = loan_rules", f"+{_R['stress_add_pct']['capital_or_regulated']:.1f}%p · 그 외 +{_R['stress_add_pct']['other']}%p" in _readme)

# R181 스크립트 정확성: 12억 넘는 집도 부대비에 등기 몫이 남음 · peak_note 금액은 리포트와 같은 「4억 6,850만」 표기
_m181 = {p: budget.acq_detail(p)["중개보수_법무_등"] - budget.brokerage_fee(p) for p in (60000, 120000, 140000, 200000)}
check("R181 12억·14억·20억도 등기 몫(집값 0.15% 이상) 남음", all(_m181[p] >= p * 0.0015 - 1 for p in _m181) and _m181[60000] == 156)
check("R181 9억~10억 부대비는 그대로 0.7%", budget.acq_detail(90000)["중개보수_법무_등"] == 630 and budget.acq_detail(100000)["중개보수_법무_등"] == 700)
import analyze as _an181
_r181 = [{"dealAmount": "46,850", "dealYear": "2026", "dealMonth": "11", "dealDay": "3", "ym": "202611"}]
_pn181 = _an181.peak_note(_r181, [])
check("R181 peak_note 금액 「4억 6,850만」(소수 억 X)", "4억 6,850만, 2026.11" in _pn181 and "4.685억" not in _pn181)
check("R181 report.eok = common.eok(한 곳)", eok is __import__("common").eok)

# R182 두 단지 비교: 한쪽이 동네뿐이면 단지부터, 작업 알림 예시
_sk182 = (_root / "SKILL.md").read_text(encoding="utf-8")
_si182 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R182 SKILL 두 단지 비교 → situations", "두 단지 비교(「A vs B」)" in _sk182 and "## 두 단지 비교(" in _si182)
check("R182 동네뿐이면 스스로 골라 견주지 않기", "동네 대표로 견주지 않는다" in _si182 and "「다른 곳」" in _si182.split("## 두 단지 비교(")[1].split("## ")[0])
check("R182 작업 알림 예시 「확인을 마쳤고」", "「확인을 마쳤고 정리해 드려요」" in _sk182)

# R183 리포트 인쇄: A4 지정(Letter면 토허 안내만 2쪽에 혼자), 토허 지정기간 괄호 안 문장 X, 칸 금액 안 끊김
_css183 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
_lp183 = budget.R["land_permit_note"]
_ln183 = _rp123.sentences(_lp183)
check("R183 인쇄 용지 A4", "size:A4" in _css183)
check("R183 토허 지정기간 괄호 안에 문장 없음(줄마다 한 문장)", len(_ln183) >= 5 and all(t.count("(") == t.count(")") and ". " not in "".join(t.split("(")[1:]) for t in _ln183[2:])
      and _ln183[2].startswith("지정기간:") and "2027-12-31까지예요." in _ln183[2] and "확인하세요), " not in _lp183)
check("R183 최고 거래·전세 금액 한 덩어리", '최고 거래 <span class="nw">' in _h123 and '전세 <span class="nw">' in _h123)

# R184 README·설치: 윈도우 doctor 경로($HOME, ~ 안 풀림)·Microsoft Store 가짜 python·ZIP 업데이트 안내가 어느 줄 대신인지
_rd184 = (_repo / "README.md").read_text(encoding="utf-8")
check("R184 윈도우 doctor $HOME 경로", 'python "$HOME\\.claude\\skills\\k-realestate\\scripts\\doctor.py"' in _rd184)
check("R184 윈도우 Microsoft Store python 안내", _rd184.count("Python was not found") >= 3)
check("R184 ZIP 업데이트 「첫 줄 대신」 모호 문구 없음", "첫 줄 대신" not in _rd184 and "아래 줄 대신 ZIP을" in _rd184)

# R185 용어·원칙: KB시세(은행 담보가치) 용어·예시 계산·타임라인 연결, 갱신거절 판례는 「만기 2개월 전까지 등기」
_gl185 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_tl185 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R185 KB시세 용어", "**KB시세 (은행이 보는 집값)**" in _gl185 and "아래 「KB시세」" in _gl185)
check("R185 KB시세 예시 숫자(9억 5,000만 × 40%)", round(95000 * 0.40) == 38000 and "3억 8,000만 원" in _gl185 and "2,000만 원은" in _gl185)
check("R185 타임라인 사전심사에 KB시세", "「KB시세」" in _tl185)
check("R185 갱신거절 판례 2개월 전까지 등기", "만기 2개월 전" in _gl185 and "6개월~2개월 전 사이라면" not in _gl185 and "만기 2개월 전까지 등기" in _tl185)

# R186 에러·예외: 음수 금액 안내, 소득 0이면 DSR 금리유형 안내 X, 빈 spec 파일, 단지 못 찾으면 거래 많은 단지
try: _rs177.parse_amount("-5"); _m186 = ""
except SystemExit as e: _m186 = str(e)
check("R186 --amount 음수 → 0보다 큰 금액", "0보다 큰 금액" in _m186 and "못 읽었어요" not in _m186)
_b186 = budget.report(types.SimpleNamespace(cash=30000, income=0, debt_yearly=0, region="", first=False, price=None, rate=4.5, years=30))
check("R186 소득 0 → stress_type_note 없음", "stress_type_note" not in _b186 and "소득이 0" in _b186.get("dsr_note", ""))
with _tf.TemporaryDirectory() as _d186:
    _e186 = pathlib.Path(_d186) / "s.json"; _e186.write_text("  \n", encoding="utf-8")
    try: _rp150.load_spec(_e186); _m186b = ""
    except SystemExit as e: _m186b = str(e)
check("R186 빈 spec → 비어 있어요", "spec 파일이 비어 있어요" in _m186b)
_ocp186 = (_wt.locate_complex, _wt.collect, _wt.sibling_gu_hit)
try:
    _wt.locate_complex = lambda a, b: ("48123", "")
    _wt.collect = lambda kind, code, n: [_r97("상남동"), _r97("상남동"), {**_r97("상남동"), "aptNm": "한빛"}]
    _wt.sibling_gu_hit = lambda *a, **k: None
    try: _wt.complex_pick({"area": "성산구", "apt": "쿄쿄쿄", "size": 84}); _m186c = ""
    except ValueError as e: _m186c = str(e)
finally: _wt.locate_complex, _wt.collect, _wt.sibling_gu_hit = _ocp186
check("R186 watch add 못 찾으면 거래 많은 단지", "거래가 많은 단지: 대동, 한빛" in _m186c)
check("R186 rt 못 찾으면 거래 많은 단지", "이 지역에서 거래가 많은 단지" in (_root / "scripts" / "rt.py").read_text(encoding="utf-8"))

# R187: 대화 품질 - 가계약 체크리스트 두 묶음·특약 문구 안 지어냄·첫 질문 말투, 호가와 실거래 차이 이유·예시 고정
_sit187 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_gl187 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R187 가계약 체크리스트 두 묶음·초급 10줄", "「보내기 전」" in _sit187 and "합쳐 10줄 안" in _sit187)
check("R187 특약 문구 안 지어냄", "특약·문자 문구를 새로 지어 주지 않는다" in _sit187 and "「특약」의 대출 거절 문구" in _sit187)
check("R187 가계약 첫 질문 말투", "「어느 단지를 계약하실 거예요?」" in _sit187 and "어느 단지를 계약" in skill)
check("R187 호가·실거래 벌어지는 이유·예시", "호가와 실거래가가 벌어지는 이유" in _gl187 and "차이 숫자를 지어내지 않고" in _gl187)

# R188: 코드 품질 - 거래 많은 단지 고르기 한 곳(rt.busy_complexes), report.written_problem 칸별로 나눔
_bc188 = _rt.busy_complexes([{"aptNm": "가"}, {"aptNm": "나"}, {"aptNm": "나"}, {"aptNm": ""}, {"aptNm": "다"}], 2)
check("R188 busy_complexes 많은 순·빈 이름 뺌", _bc188 == [("나", 2), ("가", 1)])
_src188 = "".join((_root / "scripts" / f).read_text(encoding="utf-8") for f in ("rt.py", "watch.py", "analyze.py"))
check("R188 거래 많은 단지 계산 한 곳", _src188.count(".most_common(5)") == 0 and _src188.count("busy_complexes(") == 4)
import report as _rp188
_sp188 = {"title": "t", "date": 1, "recommendation": "결론", "checklist": "등기부", "candidates": [{"verdict": 3}]}
check("R188 written_problem 그대로", _rp188.written_problem(_sp188) is None and _sp188["recommendation"] == {"pick": "결론", "reasons": []}
      and _sp188["checklist"] == ["등기부"] and _sp188["candidates"][0]["verdict"] == "3" and _sp188["subscription"] == [] and _sp188["date"] == "1")
check("R188 written_problem 순서", "title" in _rp188.written_problem({"title": " ", "date": "d", "candidates": [{"verdict": []}]}))

# R189 신고 기한 안인 끝 달을 그래프에 옅은 칸으로
_mm189 = [{"ym": f"2026{m:02d}", "median": 100000 + m * 1000, "n": 2} for m in range(1, 13)]
_sv189 = spark(_mm189, pending=["2026.11", "2026.12"])
check("R189 신고 중인 달 옅은 칸·안내", 'class="pend"' in _sv189 and "옅은 칸(2026.11·2026.12)은 신고 기한" in _sv189)
check("R189 pending 없거나 기간 밖이면 칸 없음", "pend" not in spark(_mm189) and "pend" not in spark(_mm189, pending=["2025.01"]))
_x189 = float(re.search(r'class="pend" x="([\d.]+)"', _sv189)[1])
check("R189 칸은 11월 점 반 칸 앞부터", abs(_x189 - (6 + 9.5 / 11 * 588)) < 0.2)

# R190: SKILL.md 다듬기 - 보유세·양도세 금액은 계산 안 함(트리거·범위 밖·원칙 26 손계산 지시 제거)
_sit190 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_pr190 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R190 트리거 종부세·범위 밖 보유세", "종부세" in _desc and "보유세·양도세 금액" in skill and "보유세(재산세·종부세)·양도세 금액" in _sit190)
check("R190 보유세 질문 뒤 갈아타기 단정 X", "갈아타기로 단정하지 말고" in _sit190 and "세금만 궁금했어요" in _sit190)
check("R190 원칙 26 보유세 표 손계산 지시 없음", "공시가격 기준 연간 보유세" not in _pr190 and "acq_breakdown" in _pr190)

# R191 청약 지역을 붙여 쓰면(성남시분당구·수원영통) 시군구 이름으로 다시 맞춘다. 동 이름은 넓히지 않음
import subscription as _sb191
check("R191 붙여 쓴 지역 → 시군구", _sb191.glued_names("성남시분당구") == ["경기도 성남시 분당구"]
      and _sb191.glued_names("수원영통") == ["경기도 수원시 영통구"] and _sb191.glued_names("서울강남구") == ["서울특별시 강남구"])
check("R191 동 이름·띄어 쓴 말은 안 넓힘", _sb191.glued_names("여의도") == [] and _sb191.glued_names("성남 분당구") == [])
_all191 = _sb191._all
_sb191._all = lambda *a, **k: [{"HOUSE_NM": "가", "HSSPLY_ADRES": "경기도 성남시 분당구 정자동 1", "RCRIT_PBLANC_DE": "2026-12-01", "PBLANC_NO": "1"},
                               {"HOUSE_NM": "나", "HSSPLY_ADRES": "경기도 성남시 수정구 신흥동 1", "RCRIT_PBLANC_DE": "2026-12-01", "PBLANC_NO": "2"}]
try: check("R191 notices 붙여 쓴 지역도 공고 찾음", [n["name"] for n in _sb191.notices("성남시분당구")] == ["가"])
finally: _sb191._all = _all191

_gl192 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R192 용어 양도세 다주택 중과(유예 2026-05-09 끝·20%p/30%p)", all(k in _gl192 for k in ("2026-05-09로 끝나", "20%p", "30%p")))

# R193 스크립트 정확성: 2배 넘게 먼 곳에 59㎡ 권하지 않기·미성년 신청 자격 안내
_n193 = _pk143([[{"median": 45000, "n6m": 1}]], 30000, 0.75, 84, 5)["note"]
check("R193 find 1.5배면 평형 줄이기, 2배 넘으면 이웃 지역만", "--size 59" in _n193 and "평형을 줄여도 메우기 어려운" in _n143)
_m193 = _sc81.calc(_d81(2010, 5, 1), 1, _d81(2020, 3, 1), on=_d81(2026, 12, 14))["notes"]
check("R193 score 만 19세 전이면 미성년 신청 자격 안내", any("만 19세가 안 돼요" in n for n in _m193)
      and not any("만 19세가 안 돼요" in n for n in _sc81.calc(_d81(1990, 5, 1), 1, _d81(2016, 3, 1), on=_d81(2026, 12, 14))["notes"]))

# R229 스크립트 정확성: 최고가에서 뺀 거래 수 analyze·watch 같게·summary 전세 갱신 섞임 표시
_rows229 = ([_mk59(f"2025{m:02d}", d, 60000) for m in range(1, 7) for d in (5, 20)] + [_mk59("202503", 25, 70000)]
            + [_mk59(f"2025{m:02d}", d, 80000) for m in range(7, 13) for d in (5, 20)])
_t229, _l229, _w229 = _rt.peak_deal(_rows229)
check("R229 최고가보다 싼 튀는 거래는 뺀 거래로 안 셈", _rt.deal_price(_t229) == 80000 and not _l229 and not _w229
      and "뺌" not in _wt.peak_skip_text(_l229, _w229))
_j229 = {"jeonse_median": 109150, "n": 2, "ratio_pct": 36.0, "basis_note": "새 계약이 없어서 …"}
check("R229 summary 전세 갱신 섞이면 표시", "갱신 계약 섞여" in _wt.jeonse_text(_j229)
      and "갱신" not in _wt.jeonse_text({**_j229, "basis_note": None}))

_sit230 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R230 갭투자 표에 수도권 밖 줄·실거주 유예는 물을 때만", "수도권 밖)" in _sit230 and "갭투자 첫 답장에 먼저 넣지 않는다" in _sit230)
check("R230 매수 시점 월세 비교는 말했을 때만·양쪽 한 문장", "짐작해 넣지 않는다" in _sit230 and "한 문장에 몰아 넣지 않는다" in _sit230)

# R231 결정 리포트 디자인
check("R231 거래 끊긴 단지는 「3건 미만」 경고를 겹쳐 띄우지 않음", _html.count("3건 미만이라") == 1)
_m231 = _j.loads(_j.dumps(_spec)); _b231 = _m231["budget"]
_b231.update(acq_relief_note="생애최초 감면은 200만 원 한도예요.", acq_over_85_extra=120); _m231["candidates"][0]["analysis"]["area_m2"] = 114
_h231 = render(_m231)
check("R231 같은 이름표(취득세 둘) 한 칸으로", _h231.count("<li><b>취득세</b>") == 1 and "농어촌특별세 120만" in _h231)
_a231 = _m231["candidates"][1]["analysis"]; _a231["price"]["peak"] = 200000
check("R231 가장 높은 달이 최고가에서 뺀 거래면 표시", "최고가에서 뺀 거래)" in render(_m231) and "최고가에서 뺀 거래)" not in _html)
_m231b = _j.loads(_j.dumps(_spec)); _m231b["candidates"].append(_j.loads(_j.dumps(_spec["candidates"][0])))
_h231b = render(_m231b)
check("R231 비교표 3열 모바일 라벨폭·금액 안 끊김", '<table class="cmp n3">' in _h231b and '.cmp.n3 th:first-child' in _h231b
      and '<td><span class="nw">25억 5,000만</span></td>' in _html and '<table class="cmp">' in _html)

# R233 용어·원칙: 청약통장 1순위 조건·납입 인정액, 방공제 기준 개정일, 확정일자 전월세 신고
_gl233 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R233 청약통장 1순위·인정액", "**청약통장 / 1순위 / 경쟁률**" in _gl233 and "25만 원까지만 인정" in _gl233
      and "투기과열지구·조정대상지역(청약과열지역) 2년" in _gl233 and "competition_rank1" in _gl233)
check("R233 방공제 개정일·확정일자 전월세 신고", "2023-02-21" in _gl233 and "전월세 신고를 해야 하고(경기도를 뺀 도의 군 지역은 대상 아님)" in _gl233)

# R234 에러·예외: 분양 타입·전용 붙인 면적, 숫자 아닌 세 번째 칸, find 일부 지역 0건 안내
check("R234 면적 84A·전용84·34py 읽기", [parse_area(x) for x in ("84A", "84B타입", "전용84", "전용 59㎡", "84형")] == [84, 84, 84, 59, 84]
      and parse_area("34py") == 84 and parse_area("34평형") == 84)
try: _an.main(["마포구", "래미안", "abc"]); _m234 = ""
except SystemExit as e: _m234 = str(e)
check("R234 숫자 아닌 세 번째 칸은 면적 자리라고", "세 번째 칸은 전용면적 자리" in _m234 and "'abc'" in _m234 and "지금 3개" not in _m234)
check("R234 find 0건 지역 이름", _fd.area_label([("47940", "경상북도 울릉군")]) == "울릉군"
      and _fd.area_label([("41111", "경기도 수원시 장안구"), ("41113", "경기도 수원시 권선구")]) == "수원시"
      and "목록에 없어요" in (_root / "scripts" / "find.py").read_text(encoding="utf-8"))

# R235: 대화 품질 - 외국인 복수국적 한 줄·다음 질문 현금, find 평형 안 말하면 84㎡(34평형) 기준 한 줄
_sit235 = (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("**외국인(한국 국적이 아님)**")[1][:1200]
check("R235 외국인 복수국적·다음 질문 현금", "복수국적" in _sit235 and "3번 현금" in _sit235)
check("R235 find 평형 가정 한 줄", "「84㎡(34평형) 기준이에요」" in (_root / "SKILL.md").read_text(encoding="utf-8").split("2. **후보 찾기**")[1][:600])

# R236: 코드 품질 - 조사 고르기 common.josa 하나로(watch i_ga·find 인라인), find 0건 지역 안내 함수로·기간 문구 SCAN_MONTHS 따라
check("R236 josa 받침 따라", _cm.josa("울릉군", "은", "는") == "은" and _cm.josa("수원시·마포", "은", "는") == "는"
      and _cm.josa("래미안", "이", "가") == "이" and _cm.josa("현대", "이", "가") == "가" and _cm.josa("SK", "이", "가") == "가" and _cm.josa("", "이", "가") == "가")
_hg = [[("47940", "경상북도 울릉군")], [("11440", "서울특별시 마포구")]]
_n236 = _fd.empty_area_notice(_hg, [[], [{"x": 1}]], 84) or ""
check("R236 find 일부 지역 0건 한 줄", _n236.startswith("울릉군은 최근 6개월 전용 84㎡±5 중개거래가 없어서")
      and _fd.empty_area_notice(_hg, [[], []], 84) is None and _fd.empty_area_notice(_hg, [[1], [1]], 84) is None
      and _fd.window_text(59) == f"최근 {_fd.SCAN_MONTHS}개월 전용 59㎡±5")
check("R236 조사 계산 한 곳", not hasattr(_wt, "i_ga") and "0xAC00" not in (_root / "scripts" / "find.py").read_text(encoding="utf-8"))

try: _wt.remove_items([], "래미안"); _m236 = ""
except SystemExit as e: _m236 = str(e)
check("R236 빈 목록 remove는 이름 빠진 문장 대신 빈 목록 안내", _m236 == _wt.EMPTY_MSG)

# R237 새 기능: analyze --jeonse-months(12~36)로 전세 월별·흐름을 몇 년 치로
_ms237 = _rt.months_back(36)
check("R237 전세 월별 36개월로 늘림·기본은 12개월", len(_an.jeonse_monthly([], _ms237, 36)) == 36 and len(_an.jeonse_monthly([], _ms237)) == 12
      and len(_an.jeonse_monthly([], _ms237[:24], 36)) == 24)
_ms237b = [f"{y}{m:02d}" for y in (2026, 2025, 2024) for m in range(12, 0, -1)]
_tr237 = _an.jeonse_trend([_r105("202401", 90000), _r105("202402", 92000), _r105("202611", 110000), _r105("202612", 112000)], _ms237b)
check("R237 36개월 흐름은 맨 앞 3달 → 최근 3달", _tr237 and _tr237["from_months"] == "2024.01~2024.03" and _tr237["to_months"] == "2026.10~2026.12"
      and _tr237["from"] == 91000 and _tr237["to"] == 111000)
_seen237 = {}
_orig237 = _an.analyze
_an.analyze = lambda *a, **k: _seen237.update(a=a) or {"region": "x"}
try:
    with contextlib.redirect_stdout(io.StringIO()): _an.main(["마포구", "래미안", "84", "--jeonse-months", "36"])
    _ok237 = _seen237["a"][:3] == ("마포구", "래미안", 84.0) and _seen237["a"][-1] == 36
    _bad237 = []
    for _v in ("6", "40", "abc"):
        try: _an.main(["마포구", "래미안", "--jeonse-months", _v]); _bad237.append(None)
        except SystemExit as e: _bad237.append(str(e))
    try: _an.main(["마포구", "래미안", "--jeonse", "36"]); _typo237 = ""
    except SystemExit as e: _typo237 = str(e)
finally: _an.analyze = _orig237
check("R237 --jeonse-months 값은 위치 인자로 안 읽고 analyze로 넘김", _ok237)
check("R237 --jeonse-months 12~36 밖이면 한 줄", all(b and "12~36" in b for b in _bad237))
check("R237 --jeonse 오타면 --jeonse-months 짚음", "--jeonse-months" in _typo237)
check("R237 SKILL·README 사용법", "--jeonse-months 36" in skill and "--jeonse-months 36" in (_root.parent / "README.md").read_text(encoding="utf-8"))

# R238: SKILL 트리거 DSR·오피스텔, 애매한 참조 문장 없음
check("R238 트리거 DSR·오피스텔", all(w in _desc for w in ("DSR이 뭐야", "오피스텔")))
check("R238 애매한 참조(「1번과 같이」「뺀 값」) 없음", "1번과 같이" not in skill and "뺀 값도" not in skill and "예산 단계와 같이" in skill)
# R240 대출·세금 최신성: 15억 이하 LTV 60% 초과(2배)는 개편 전과 같은 배수라는 보도 → 「2027년부터 커진다」 단정 안 함, 4억+DSR은 2027년 그대로
_rw240 = budget.risk_weight_note(50000, 40000, ns(cash=10000, income=8000, region="", price=50000))
_dsr240 = budget.risk_weight_note(100000, 45000, ns(cash=60000, income=8000, region="", price=100000))
check("R240 LTV 60% 초과 안내는 2027년부터 커진다고 단정 안 함", "60%" in _rw240 and "부터 은행 부담이 커져" not in _rw240)
check("R240 4억+DSR 35% 초과는 2027년 1분기부터", "4억" in (_dsr240 or "") and "2027년 1분기부터" in _dsr240)
check("R240 위험가중치 출처·용어에 「같은 2배」 보도", any("fnnews.com/news/202612101620479230" in u for u in budget.R["sources"]) and "같은 2배" in _g132)
# R241 덜 친 이름('래미안푸르지'·'마포래미안')도 번호 단지(1~4단지)는 합산, 번호 없는 단지('프리빌')는 그 단지만
_r241 = [{"aptNm": f"마포래미안푸르지오{i}단지", "umdNm": "아현동"} for i in (4, 1, 2, 3)]
_c241 = [(r["aptNm"], 1) for r in _r241]
check("R241 덜 친 이름 래미안푸르지도 4개 단지 합산", len(pick_names(_r241, "래미안푸르지", _c241)) == 4 and len(pick_names(_r241, "마포래미안", _c241)) == 4)
_r241b = [{"aptNm": "프리빌리지", "umdNm": "성주동"}, {"aptNm": "프리빌리지2차", "umdNm": "성주동"}]
check("R241 번호 없는 단지를 덜 치면 그 단지만", pick_names(_r241b, "프리빌", [("프리빌리지", 3), ("프리빌리지2차", 1)]) == ["프리빌리지"])
# R242 페르소나: 빌리는 돈 숫자 하나·예시 구 이름에 붙이기·생애최초 세대원
_s242 = (_root / "SKILL.md").read_text(encoding="utf-8")
_sit242 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R242 빌리는 돈은 borrow 하나만", "빌리는 돈은 `borrow`만(`loan_limit` 같이 X)" in _s242)
check("R242 스크립트 직후 작업 알림 금지", "「정리하는 중이에요」" in _s242 and "(스크립트 돌린 직후 첫 줄도)" in _s242)
check("R242 필요 현금 이유는 예시 구 이름에", "「덜 빌리면·더 빌리면」 X" in _sit242 and "생애최초(세대원 모두 집을 가진 적 없음, 「부부 모두」 X)" in _sit242)

# R243 비교표: 후보끼리 평형이 다르면 전용 면적 줄, 같으면 없음
import copy as _cp
_s243 = _cp.deepcopy(_spec)
check("R243 같은 평형이면 면적 줄 없음", "전용 면적</td>" not in render(_s243))
_s243["candidates"][1]["analysis"]["area_m2"] = 59; _s243["candidates"][1]["analysis"]["pyeong_hint"] = 24
_h243 = render(_s243)
check("R243 평형 다르면 면적 줄", "<td>전용 면적</td>" in _h243 and "59㎡" in _h243 and "(24평형)" in _h243)
check("R243 거래 줄 이름 「거래」만 안 떨어짐", '최근 <span class="nw">6개월 거래</span>' in _h243)

# R244 파이썬 3.9 호환(README 배지·맥 기본 /usr/bin/python3 3.9.6·crontab 줄): f-string 안에 같은 따옴표 X(3.12부터만 됨)
import tokenize as _tk
def _same_quote_fstrings(path):
    if not hasattr(_tk, "FSTRING_START"): return []   # 3.11 이하는 import 자체가 SyntaxError로 잡힘
    bad, stack = [], []
    with open(path, encoding="utf-8") as f:
        for t in _tk.generate_tokens(f.readline):
            if t.type in (_tk.FSTRING_START, _tk.STRING):
                q = t.string.lstrip("rRbBfFuU")[:3]
                q = q if q in ('"""', "\'\'\'") else q[:1]
                if any(q[:len(o)] == o for o in stack): bad.append(f"{path.name}:{t.start[0]}")
                if t.type == _tk.FSTRING_START: stack.append(q)
            elif t.type == _tk.FSTRING_END and stack: stack.pop()
    return bad
_bad244 = [b for f in sorted((_root / "scripts").glob("*.py")) + sorted(pathlib.Path(__file__).resolve().parent.glob("*.py")) for b in _same_quote_fstrings(f)]
check("R244 f-string 안 같은 따옴표 없음(3.9 호환) " + ",".join(_bad244[:3]), not _bad244)
from common import ro as _ro
check("R244 으로/로 조사", [w + _ro(w) for w in ("래미안", "센트레빌", "자이", "분당")] == ["래미안으로", "센트레빌로", "자이로", "분당으로"])
import watch as _w244
_it244 = {"apt": "래미안"}
check("R244 watch 합산 안내 조사", _w244.resolve_name(_it244, {"마포래미안푸르지오1단지", "마포래미안푸르지오2단지"}, []).startswith("'래미안'으로 마포래미안푸르지오1단지, 마포래미안푸르지오2단지를"))

# R249 새 기능: watch add에 짧은 이름('래미안')으로 1~4단지를 합치면 공통 이름으로 저장(목록에서 어느 단지인지 보이고 중복 add 막기)
_rows249 = [{"aptNm": f"마포래미안푸르지오{i}단지", "umdNm": "아현동"} for i in (1, 2, 3, 4)]
_nm249 = [r["aptNm"] for r in _rows249]
check("R249 합친 단지는 공통 이름으로", _w244.merged_name(_rows249, {"apt": "래미안"}, _nm249) == "마포래미안푸르지오")
_rows249b = [{"aptNm": n, "umdNm": "아현동"} for n in ("공덕자이", "공덕자이2단지")]
check("R249 공통 이름이 한 단지 이름이면 그대로", _w244.merged_name(_rows249b, {"apt": "자이"}, ["공덕자이", "공덕자이2단지"]) == "자이")
_it249 = {"apt": "마포래미안푸르지오"}
_n249 = _w244.resolve_name(_it249, set(_nm249), [], "래미안")
check("R249 바꾼 이름 안내", _n249.startswith("'래미안'으로 넣은 단지를 마포래미안푸르지오로 등록했어요. 마포래미안푸르지오1단지") and "합쳐서 봐요" in _n249)
check("R249 README·rules 안내", "공통 이름 「마포래미안푸르지오」로 저장" in _readme and "합쳐서 봐요」면" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))

# R245 용어: 오피스텔 주택 수는 2020-08-12 이후 산 것만, 전월세 신고는 경기도 밖 도의 군만 빠짐
_gl245 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8").split("**주택 수")[1].split("\n\n")[0]
check("R245 오피스텔 주택 수 기준일", "그 전에 산 오피스텔은 세지 않는다" in _gl245 and "1억 원 이하 주택·오피스텔" in _gl245)

# R246 에러: 단지 두 곳을 한 칸에 넣으면 못 찾았을 때만 한 곳씩 안내(실제 이름의 쉼표는 그대로), 모호한 지역은 시·도 붙이는 예
from rt import several_names as _sn246
check("R246 두 단지 한 칸 감지", _sn246("래미안푸르지오, 마포자이") == ["래미안푸르지오", "마포자이"] and _sn246("래미안 vs 자이") == ["래미안", "자이"]
      and _sn246("평화주공1,2") == [] and _sn246("래미안푸르지오") == [])
_nf246 = _an.not_found("서울특별시 마포구", "래미안푸르지오, 마포자이", 36, [("마포자이", 0)])
check("R246 두 단지 not_found 안내", "한 번에 한 단지씩" in _nf246.get("hint", "") and '"서울특별시 마포구" "래미안푸르지오"' in _nf246["hint"]
      and _nf246["did_you_mean"] == ["마포자이"])
check("R246 모호 지역 시·도 붙이기 예", "시·도까지 붙여" in str(AmbiguousRegion("고성", [("48820", "경상남도 고성군"), ("51820", "강원특별자치도 고성군")]))
      and "'경상남도 고성군'" in str(AmbiguousRegion("고성", [("48820", "경상남도 고성군"), ("51820", "강원특별자치도 고성군")])))

_sit247 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R247 청약 잔금대출 공고일 경과조치(10·15 전 공고는 예전 규정 가능)", "2025-10-15까지" in _sit247 and "중도금 대출 은행에 확인" in _sit247 and "https://www.fsc.go.kr/po020201/85466" in (_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
# R248 코드 품질: 동 없는 곳이 먼저여도 --dong 안내에 실제 동 이름 · 금리·환율 하루 캐시 한 함수(_daily)
_wl248 = [{"area": "마포구", "apt": "현대", "size": 84}, {"area": "마포구", "apt": "현대", "size": 59, "dong": "아현동"}]
try: _wt.remove_items(_wl248, "현대"); check("R248 동 없는 곳 먼저 → --dong 아현동", False)
except SystemExit as e: check("R248 동 없는 곳 먼저 → --dong 아현동", "--dong 아현동처럼" in str(e))
with _tf.TemporaryDirectory() as _h:
    _oc = _rs177.CACHE_DIR; _rs177.CACHE_DIR = pathlib.Path(_h); _ou = _rs177.urllib.request.urlopen
    (_rs177.CACHE_DIR / "fx_usd.json").write_text('{"krw": "x"}', encoding="utf-8")
    _rs177.urllib.request.urlopen = lambda *a, **k: contextlib.nullcontext(io.BytesIO(b'{"StatisticSearch":{"row":[{"TIME":"20261211","DATA_VALUE":"1319.6"}]}}'))
    try: check("R248 모양 깨진 환율 캐시는 새로 받음", _rs177.get_fx("usd")["krw"] == 1319.6 and "stale" not in _rs177.get_fx("usd"))
    finally: _rs177.urllib.request.urlopen = _ou; _rs177.CACHE_DIR = _oc
check("R248 금리·환율 캐시 처리 한 곳", (_root / "scripts" / "rates.py").read_text(encoding="utf-8").count("접속하지 못했어요") == 1)
# R250 SKILL.md 다듬기: 트리거 중도금, 겹치는 「계약하려는데」 뺌, 본문·설명 여유
check("R250 트리거 중도금·계약하려는데 중복 없음·하나만 여쭤볼게요 예고 금지", "하나만) 여쭤볼게요" in skill and "중도금" in _desc and "\"계약하려는데\"" not in _desc)
check("R250 SKILL 본문 17.4KB 이하·설명 1020자 이하(여유)", len(skill.encode("utf-8")) <= 17400 and len(_desc) <= 1020)
# R251 스크립트 정확성: 최근 3건이 다 1~3층이면 low_floor_note(양평역한라비발디 84㎡), summary 최고가는 24개월이라고 붙임
_ms251 = _rt.months_back(36)
def _d251(i, amt, fl, d=10):
    return {"dealYear": int(_ms251[i][:4]), "dealMonth": int(_ms251[i][4:]), "dealDay": d, "dealAmount": f"{amt:,}", "ym": _ms251[i], "floor": str(fl), "dealingGbn": "중개거래", "excluUseAr": "84.9"}
_hi251 = [_d251(3, 50000, 10), _d251(3, 49000, 7, 5), _d251(4, 51000, 12)]
_pb251 = _an.price_block([_d251(0, 47700, 2), _d251(1, 48500, 2), _d251(1, 47500, 3, 3)] + _hi251, _ms251)
check("R251 최근 3건 저층이면 4층 이상 중위 안내", "2·2·3층" in _pb251.get("low_floor_note", "") and "5억이에요" in _pb251["low_floor_note"] and "3건" in _pb251["low_floor_note"])
check("R251 한 건이라도 4층 이상이면 저층 안내 없음", "low_floor_note" not in _an.price_block([_d251(0, 47700, 2), _d251(1, 48500, 9), _d251(1, 47500, 3, 3)] + _hi251, _ms251))
check("R251 4층 이상 거래 3건 미만이면 저층 안내 없음", "low_floor_note" not in _an.price_block([_d251(0, 47700, 2), _d251(1, 48500, 2), _d251(1, 47500, 3, 3)] + _hi251[:2], _ms251))
check("R251 summary 최고가는 24개월", "24개월 최고가 10.00억 대비" in _s45)
check("R251 리포트에 저층 안내", "low_floor_note" in (_root / "scripts" / "report.py").read_text(encoding="utf-8") and "low_floor_note" in skill)
# R252 대출 규칙 최신성: 다주택자 수도권·규제지역 아파트 주담대 만기연장 제한(금융위 2026-04-01, 2026-04-17 시행)
_lr252 = _j.loads((_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
check("R252 multi_home_note 만기연장 제한·출처", "2026-04-17" in _lr252["multi_home_note"] and "만기" in _lr252["multi_home_note"] and "https://www.fsc.go.kr/no010101/86606" in _lr252["sources"])
check("R252 용어집 전입·처분 조건에 만기 연장", "2026-04-17부터 만기 때 연장" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))
# R253 청약 해당지역 경쟁률은 해당지역 배정 물량 기준(청약홈 CMPET_RATE와 같게): 세종·인천처럼 해당지역 몫이 일부인 곳
def _cr253(ty, sup, req, rate, sec="01"):
    return {"HOUSE_TY": ty, "SUBSCRPT_RANK_CODE": 1, "RESIDE_SECD": sec, "SUPLY_HSHLDCO": sup, "REQ_CNT": str(req), "CMPET_RATE": rate}
_r253 = _sb.rank1_rates([_cr253("084.9442A", 114, 989, "14.54"), _cr253("084.9442A", 114, 639, "33.91", "02"),
                         _cr253("084.8890B", 157, 10, "(△69)"), _cr253("059.1000C", 20, 0, "-")])
check("R253 해당지역 경쟁률 = 청약홈 발표값", _r253 == {"84A": 14.54, "84B": 0.13, "59C": 0.0})
check("R253 해당지역 공급은 배정 물량(전체 넘지 않음)", _sb.rank1_counts([_cr253("084.9442A", 114, 989, "14.54")])[1] == {"84A": 68.0}
      and _sb.local_supply(5, 10, "0.1") == 10 and _sb.local_supply(7, 10, "(△ 3)") == 10)
# R254 대화 품질(페르소나): find 후보는 위에서부터(골라 빼지 않기), 「안팎」 같은 어림말 금지, 초급 원칙 줄은 숫자 하나
check("R254 find 후보 건너뛰지 않음·어림말·초급 원칙 숫자 하나", "위에서부터 3~5곳(건너뛰지 않고" in skill and "「안팎」" in skill and "3개(줄마다 숫자 하나" in skill)
# R256 README·설치: 사람이 치는 키 저장은 명령을 먼저 치고 키를 붙여넣는 방식(명령을 복사하면 클립보드의 키가 바뀜),
# pbpaste·Get-Clipboard는 Claude가 「키 복사했어」 뒤에 치는 줄에만 / FAQ는 인증키도 보낸다고 정확히 / doctor 승인 문구 그대로
_rd256 = open("README.md", encoding="utf-8").read()
_quick256 = _rd256.split("### 직접 설치하기")[1].split("## 이런 분께")[0]
_step4_256 = _rd256.split("4. 키를 파일 한 줄로 저장해요")[1].split("### 3. 확인")[0]
check("R256 사람이 치는 키 저장에 클립보드 명령 없음", all("pbpaste" not in t and "Get-Clipboard" not in t and ("read -rs KEY" in t or "Read-Host" in t) for t in (_quick256, _step4_256)))
check("R256 키 입력 기다림을 문구로 보여 줌", _rd256.count("인증키 붙여넣고 엔터") >= 2 and "인증키 붙여넣고 엔터" in open("k-realestate/rules/setup.md", encoding="utf-8").read())
check("R256 FAQ 인증키·대화 전달 정확히", "공공데이터포털에는 인증키와 지역 코드" in _rd256 and "Claude에게 전달돼요" in _rd256)
_doc256 = open("k-realestate/scripts/doctor.py", encoding="utf-8").read()
check("R256 에러표 doctor 승인 문구 = doctor.py", "활용신청이 안 됐거나 승인 대기 중이에요" in _doc256 and "`활용신청이 안 됐거나 승인 대기 중이에요`(doctor)" in _rd256)
check("R256 README 명령 블록에 「# 설명」 없음(맥 zsh는 붙여넣은 줄의 #을 주석으로 안 봄)", not [l for b in __import__("re").findall(r"```bash\n(.*?)\n *```", _rd256, __import__("re").S) for l in b.splitlines() if " # " in l or l.lstrip().startswith("#")])
# R257 용어·원칙: 분양가상한제 용어(실거주 의무 3년 유예), 확정일자 문장 풀기, 원칙 23 일시적 2주택 2년 조건
_g257 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R257 분양가상한제 용어·분양권에서 연결", "**분양가상한제 (분상제)**" in _g257 and "2024-03-19" in _g257 and "「분양가상한제」" in _g257)
check("R257 확정일자 이중 부정 문장 없음", "경기도 밖 도의 군 지역만 빼고" not in _g257)
check("R257 원칙 23 일시적 2주택 2년은 2026-08-04 이후", "2026-08-04 이후 조정대상지역" in (_root / "rules" / "principles.md").read_text(encoding="utf-8"))
# R258 에러·예외: 띄어 쓴 여러 지역은 나누되 한 지역(수원 영통)은 그대로, 「국평」 = 84, 못 읽은 면적 조사, rates 통화만 쓰면 --fx 안내
check("R258 띄어 쓴 여러 지역 나눔", _fd.split_area_words(["마포구 서대문구"]) == ["마포구", "서대문구"] and _fd.split_area_words(["수원 영통"]) == ["수원 영통"]
      and _fd.split_area_words(["마포구 마표구"]) == ["마포구 마표구"])
check("R258 국평·국민평형 = 84", _an.parse_area("국평") == 84 and _an.parse_area("국민 평형") == 84)
def _msg258(f, *a):
    try: f(*a)
    except SystemExit as e: return str(e)
    return ""
check("R258 못 읽은 면적 조사", "'대형'을 못 읽었어요" in _msg258(_an.parse_area, "대형") and "'abc'를 못 읽었어요" in _msg258(_an.parse_area, "abc"))
import subprocess as _sp258
_r258 = _sp258.run([sys.executable, str(pathlib.Path(_rts.__file__)), "usd"], capture_output=True, text=True)
_x258 = _sp258.run([sys.executable, str(pathlib.Path(_rts.__file__)), "--x"], capture_output=True, text=True)
check("R258 rates 통화만 → --fx 안내·모르는 옵션", "--fx usd" in _r258.stderr and _r258.returncode == 1 and "모르는 옵션이에요: --x" in _x258.stderr)
# R259: 작업 알림 첫 줄 예시·평형 보기 개수
_sit259 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R259 작업 알림 조회 끝·구분선 금지", "「조회를 마쳤어요」·구분선도 X" in skill)
check("R259 평형 보기 가까운 순 4개", "가까운 순으로 4개까지" in _sit259 and "가까운 순 4개까지" in skill)
# R260: 코드 품질 - 같은 이름 다른 동작 함수 금지·상수는 쓰기 전에·죽은 except 없음
import ast as _ast260, collections as _co260
_dir260 = pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "scripts"
_defs260 = _co260.defaultdict(list)
for _f in _dir260.glob("*.py"):
    for _n in _ast260.parse(_f.read_text(encoding="utf-8")).body:
        if isinstance(_n, _ast260.FunctionDef): _defs260[_n.name].append(_f.name)
_dup260 = {k: v for k, v in _defs260.items() if len(v) > 1 and k not in ("main", "check_args", "fetch")}
check("R260 스크립트끼리 같은 이름 함수 없음", not _dup260)
_bsrc260 = (_dir260 / "budget.py").read_text(encoding="utf-8")
check("R260 TINY는 report보다 먼저", _bsrc260.index("TINY = ") < _bsrc260.index("def report("))
check("R260 load_spec 인코딩 except 한 번", (_dir260 / "report.py").read_text(encoding="utf-8").count("except UnicodeDecodeError") == 1)
import report as _rp260, tempfile as _tf260
with _tf260.TemporaryDirectory() as _d260:
    _bad260 = pathlib.Path(_d260) / "s.json"; _bad260.write_bytes("{\"a\": \"한\"}".encode("cp949"))
    try: _rp260.load_spec(_bad260); _m260 = ""
    except SystemExit as e: _m260 = str(e)
check("R260 UTF-8 아닌 spec 친절한 한 줄", "UTF-8로 저장한" in _m260)
from common import josa as _js260, ro as _ro260
check("R260 숫자 조사", [_js260(w, "은", "는") for w in ("2", "3", "10", "0", "84")] == ["는", "은", "은", "은", "는"]
      and [_ro260(w) for w in ("7", "3", "2")] == ["로", "으로", "로"])
check("R260 unit_note 「2는」", "--cash 2는 2만 원" in (budget.unit_note(ns(cash=2)) or ""))
# R261 괄호 안 단지 번호('DMC센트럴자이(1단지)'·'매그놀리아(1차)')도 같은 동이면 합산, 공통 이름은 괄호 없이, 다른 동이면 따로
_r261 = [{"aptNm": f"DMC센트럴자이({i}단지)", "umdNm": "증산동"} for i in (3, 1, 2, 4)]
_c261 = [(r["aptNm"], 1) for r in _r261]
_p261 = pick_names(_r261, "센트럴자이", _c261)
check("R261 괄호 단지 번호 4개 합산", len(_p261) == 4 and len(pick_names(_r261, "DMC센트럴자이", _c261)) == 4)
check("R261 괄호 단지 공통 이름", _ml(_p261, "센트럴자이") == "DMC센트럴자이")
_r261b = [{"aptNm": "텐즈힐(1단지)", "umdNm": "하왕십리동"}, {"aptNm": "텐즈힐(2단지)", "umdNm": "상왕십리동"}]
check("R261 다른 동 괄호 단지는 따로", pick_names(_r261b, "텐즈힐", [("텐즈힐(1단지)", 2), ("텐즈힐(2단지)", 1)]) == ["텐즈힐(1단지)"])
_r261c = [{"aptNm": "매그놀리아(1차)", "umdNm": "오금동"}, {"aptNm": "매그놀리아(2차)", "umdNm": "오금동"}, {"aptNm": "매그놀리아힐", "umdNm": "오금동"}]
check("R261 (1차)(2차) 합산, 다른 이름은 안 합침", sorted(pick_names(_r261c, "매그놀리아", [(r["aptNm"], 1) for r in _r261c])) == ["매그놀리아(1차)", "매그놀리아(2차)"])
# R262: SKILL.md 다듬기 - 트리거 분양권·양도세, 이름 반복 뺌, 리포트 저장 위치, 분양권 범위 밖 줄
_s262 = skill
_d262 = re.search(r"^description: (.*)$", _s262, re.M).group(1)
check("R262 트리거 분양권·양도세, 이름 반복 없음", "분양권" in _d262 and "양도세" in _d262 and not _d262.startswith("K-부동산"))
check("R262 리포트 저장은 대화하던 폴더", "대화하던 폴더의 `k-realestate-reports/" in _s262)
_sit262 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R262 분양권 줄: 한도 숫자·예측 X, 주변 단지 비교", "분양권이면 빌라 줄 대신" in _sit262 and "잔금대출 한도·비율 숫자는 말하지 않고" in _sit262)
# R263 비슷한 이름 안내: 번호 형제 단지는 공통 이름 먼저 + 번호 순(4·3·2단지 거꾸로 X), 형제 아닌 이름은 그대로
from rt import suggest_names as _sg263
check("R263 형제 단지 공통 이름·번호 순", _sg263(["마포래미안푸르지오4단지", "마포래미안푸르지오3단지", "마포래미안푸르지오2단지", "마포래미안푸르지오1단지", "마포한강푸르지오"])
      == ["마포래미안푸르지오", "마포래미안푸르지오1단지", "마포래미안푸르지오2단지", "마포래미안푸르지오3단지", "마포래미안푸르지오4단지", "마포한강푸르지오"])
check("R263 괄호 번호 형제·단독 이름", _sg263(["DMC센트럴자이(2단지)", "DMC센트럴자이(1단지)"]) == ["DMC센트럴자이", "DMC센트럴자이(1단지)", "DMC센트럴자이(2단지)"]
      and _sg263(["현대", "현대2차"]) == ["현대", "현대2차"] and _sg263(["래미안", "자이"]) == ["래미안", "자이"])
# R264 생애최초 기준: 대출은 세대, 취득세는 본인·배우자 / 8·13 불가피 사유 예외는 출처와 함께
_rd264 = (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
check("R264 --first 설명: 대출 세대·취득세 본인·배우자", "대출은 같은 세대 모두, 취득세 감면은 본인·배우자" in _rd264
      and "부부 모두 집을" not in (_root / "scripts" / "budget.py").read_text(encoding="utf-8"))
check("R264 생애최초 불가피 사유 예외 + 출처", "여신심사위원회" in budget.R["ltv_note"] and "여신심사위원회" in _gt
      and "https://www.fnnews.com/news/202608130755450095" in budget.R["sources"])
# R265 지역: 같은 시·도 안 후보(제주시·서귀포시)엔 「시·도까지 붙여」 대신 하나 고르라고, 거꾸로 쓴 '중구 인천'도 개편 안내
_jj265 = str(AmbiguousRegion("제주", [("50110", "제주특별자치도 제주시"), ("50130", "제주특별자치도 서귀포시")]))
check("R265 같은 시·도 모호 지역 안내", "시·도까지" not in _jj265 and "이 중 하나의 이름으로" in _jj265)
try: resolve_sgg("중구 인천"); _rv265 = ""
except AmbiguousRegion as e: _rv265 = str(e)
check("R265 거꾸로 쓴 인천 옛 구", "제물포구" in _rv265 and "영종구" in _rv265 and "개편" in _rv265
      and [n for _, n in resolve_sgg("동구 인천")] == ["인천광역시 제물포구"])
# R266 대화 품질: 예산 표의 「빌리는 돈 + 현금」이 집값+세금과 맞게(cash_used), cash_needed는 최소 현금
for _c266 in (60000, 200000, 10000):
    _a266 = types.SimpleNamespace(cash=_c266, income=15000, debt_yearly=600, region="11200", first=True, price=115500, rate=4.98, years=30,
                                  sell_price=None, sell_loan=None)
    _p266 = budget.price_check(_a266, "11200")
    check(f"R266 borrow+cash_used = 집값+세금 (현금 {_c266})", _p266["borrow"] + _p266["cash_used"] == _p266["price"] + _p266["acq_cost"]
          and _p266["cash_used"] >= _p266["cash_needed"])
check("R266 SKILL 표 현금 줄은 cash_used", "현금 줄은 `cash_used`" in skill and "`cash_used`" in _readme)
_h267 = _rp123.render(_spec123)
_em267 = _h267.split('<section class="budget">')[1].split("</div>\n  </div>")[0]
check("R267 예산 칸 설명은 줄마다(줄 끝 「·」 없음)·필요한 현금", " ·</span>" not in _em267 and "빌릴 때 · " not in _em267 and "살 때 · " not in _em267
      and "필요한 현금 <span class=\"nw\">24억 5,379만</span>" in _h267 and {"cash_used", "acq_source"} <= set(_spec123["budget"]))
check("R267 마지막 점선 줄 밑줄 없음(섹션 선과 겹침)", "li:last-child{border-bottom:0}" in (_root / "templates/report.css").read_text(encoding="utf-8"))
# R268 README·설치: budget 출력 키가 README에 다 설명돼 있는지, 리포트 예산 칸 설명, 키 없는 첫 사용자 안내
_b268 = budget.price_check(types.SimpleNamespace(cash=30000, income=9000, debt_yearly=0, region="11380", first=True, price=69400, rate=4.98,
                                                 years=30, sell_price=None, sell_loan=None), "11380")
_miss268 = [k for k in _b268 if f"`{k}`" not in _readme and k not in ("as_of_rules", "region", "regulated", "price", "rate_source", "acq_cost", "monthly_payment")]
check(f"R268 budget --price 출력 키가 README에 설명됨 {_miss268}", not _miss268)
check("R268 README 리포트 예산 칸: 필요한 현금·한도 셋 중 X", "필요한 현금" in _readme.split("## 결정 리포트")[1].split("## 설치")[0] and "셋 중 가장 낮은" not in _readme)
check("R268 doctor 키 없음 안내에 활용신청", "활용신청부터" in (_root / "scripts/doctor.py").read_text(encoding="utf-8"))
# R269 용어·원칙: 신축·준신축·구축 용어, 토허 유예 4개월 등기, 인지세 가산세 과장 X
_g269 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R269 신축/준신축/구축 용어·상급지", "**신축 / 준신축 / 구축**" in _g269 and "상급지" in _g269.split("**급지**")[1].split("\n\n")[0] and "--since 10년" in _g269)
check("R269 토허 유예 4개월 안 등기", "4개월 안에 잔금·등기까지" in _g269)
check("R269 인지세 가산세 「몇 배」 단정 없음", "몇 배" not in _g269.split("**인지세")[1].split("\n\n")[0])

# R270 에러·예외: 값만 넣었을 때 값 모양에 맞는 옵션 예시, 따옴표 값 뒤 조사, 잘못 쓴 옵션 안내가 사용법보다 먼저
_e270 = lambda *a: _run(*a).stderr
check("R270 find 마포구만 → --areas 예시", "(예: --areas 마포구)" in _e270("find.py", "마포구") and "(예: --max 90000)" in _e270("find.py", "90000"))
check("R270 budget 마포구만 → --region 예시", "(예: --region 마포구)" in _e270("budget.py", "마포구") and "(예: --cash 9000)" in _e270("budget.py", "9000"))
check("R270 조사: '0원'은·'삼년'은·'99999'를", "'0원'은 1만원도" in _e270("budget.py", "--cash", "0원", "--income", "5000")
      and "'삼년'은 준공" in _e270("find.py", "--max", "9억", "--areas", "마포구", "--since", "삼년")
      and "'3'은 3%인지" in _e270("find.py", "--max", "9억", "--areas", "마포구", "--min-ratio", "3"))
check("R270 rt 단지 후보 조사 josa", "'{apt}'{josa(apt, '과', '와')}" in (_scripts / "rt.py").read_text(encoding="utf-8"))
_s270 = _run("subscription.py", "--region"); _a270 = _run("analyze.py", "--region", "마포구", "--apt", "래미안")
check("R270 잘못 쓴 옵션 → 사용법보다 모르는 옵션 안내", "모르는 옵션이에요: --region" in _s270.stderr and "모르는 옵션이에요: --region --apt" in _a270.stderr
      and _run("analyze.py", "-h").returncode == 0 and _run("subscription.py", "--help").returncode == 0)

_sit271 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R271 정책대출: 지역 모르면 「볼게요」 뒤 질문만 X·사전심사 안내 한 번", "「볼게요」라고 해 놓고 질문만 하지 말고" in _sit271 and "또 붙이지 않는다" in _sit271)

# R272 코드 품질: watch 옵션 떼기 take_opts 하나로, find 0곳 안내 덧붙이기 zero_note 분리, score 배우자 점수 이름 정리
_t272 = _w244.take_opts(["remove", "래미안", "--area", "마포구", "--dong", "공덕"], _w244.CMD_OPTS["remove"])
check("R272 take_opts remove --area·--dong", _t272 == ({"--area": "마포구", "--dong": "공덕"}, ["remove", "래미안"]))
check("R272 add는 --area 안 뗌", _w244.take_opts(["add", "--area", "마포구"], _w244.CMD_OPTS["add"])[1] == ["add", "--area", "마포구"])
try: _w244.take_opts(["remove", "래미안", "--dong"], ("--dong",)); _m272 = ""
except SystemExit as e: _m272 = str(e)
check("R272 take_opts 값 빠짐 안내", _m272 == "--dong 뒤에 동 이름을 넣어 주세요. 예: --dong 공덕동")
check("R272 zero_note --since 거른 뒤 0곳", "2016년 이후 준공 단지가 없어요" in _fd42.zero_note("x", [[{"a": 1}]], [[]], 2016, 84, [])
      and _fd42.zero_note("x", [[{"a": 1}]], [[{"a": 1}]], 2016, 84, []) == "x(2016년 이후 준공 단지만 봤어요)")
_s272 = _sc81.calc(_d93.date(1985, 1, 1), 3, _d93.date(2005, 1, 1), spouse_since=_d93.date(2010, 1, 1), on=_d93.date(2026, 12, 1))
check("R272 score 배우자 점수 17점 상한", _s272["items"]["청약통장"]["score"] == 17 and _s272["items"]["청약통장"]["spouse_bonus"] == 0
      and "배우자 점수 중 3점은" in " ".join(_s272["notes"]))

# R273 새 기능: find --areas에 시·도 이름만(부산·경남) 넣으면 그 안 시군구 전부, 경기(47곳)는 좁혀 달라는 한 줄
check("R273 시·도 이름 알아봄", [_rt.province_name(q) for q in ("부산", "부산광역시", "경남", "제주도", "서울")]
      == ["부산광역시", "부산광역시", "경상남도", "제주특별자치도", "서울특별시"])
check("R273 시·도 아님", [_rt.province_name(q) for q in ("광주", "세종", "마포구", "중구", "충청", "부산 해운대구")] == [None] * 6)
_p273 = _rt.province_sgg("경상남도")
check("R273 구 있는 시는 구로만(창원시 코드 뺌)", len(_p273) == 22 and not any(n == "경상남도 창원시" for _, n in _p273)
      and any(n.startswith("경상남도 창원시 ") for _, n in _p273))
check("R273 시·도 통째 이름표", _fd42.area_label(_rt.province_sgg("부산광역시")) == "부산광역시")
_r = _run("find.py", "--max", "9억", "--areas", "경기")
check("R273 경기는 좁혀 달라는 한 줄", _r.returncode != 0 and "47곳" in _r.stderr and "--areas" in _r.stderr and "Traceback" not in _r.stderr)
check("R273 situations·README에 시·도 전체 안내", "--areas 부산" in (_root / "rules" / "situations.md").read_text(encoding="utf-8") and "--areas 부산" in _readme)

# R274 SKILL.md 다듬기: 넓은 지역 「find 금지」와 시·도 전체 find가 부딪히지 않게, --first 가정은 뜻까지 밝히기
_s274 = (_root / "SKILL.md").read_text(encoding="utf-8")
check("R274 SKILL 넓은 지역 find 예외", "(find 금지)" not in _s274 and "`--areas 부산`처럼 시·도 이름만" in _s274.split("2. **후보")[1])
check("R274 situations 첫 답장 find 예외", "첫 답장에 find 금지(시·도 전체" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
check("R274 경기처럼 구마다 규칙 다르면 한 숫자 X", "한 숫자로 「○억까지예요」라고 하지 않는다" in (_root / "rules" / "situations.md").read_text(encoding="utf-8") and "이유 문장까지 빌리는 돈은 `borrow`만" in _s274)
check("R274 SKILL --first 가정 뜻", "`--first`로 계산·「생애최초(세대원 모두 집을 가진 적 없음) 기준이에요」" in _s274)

# R275 스크립트 정확성: 단위 없이 34·24(평 숫자)를 넣으면 전용 34㎡로 읽혔다고 한 줄(analyze·find·watch)
_h275 = _an.pyeong_small_hint("34")
check("R275 34 → 34평(84㎡) 안내", "34평(전용 약 84㎡)" in _h275 and "34평 또는 84로" in _h275 and "34는" in _h275)
check("R275 24 → 59㎡, 대표 평형 아니면 없음", "24평(전용 약 59㎡)" in _an.pyeong_small_hint("24")
      and [_an.pyeong_small_hint(x) for x in ("84", "59", "34평", "84㎡", "28", "40", "")] == [""] * 7)
check("R275 find·watch가 안내를 씀", "pyeong_small_hint(size_raw)" in (_root / "scripts" / "find.py").read_text(encoding="utf-8")
      and "pyeong_small_hint(size_raw)" in (_root / "scripts" / "watch.py").read_text(encoding="utf-8"))

# R276 대출·세금 규칙 최신성: 위험가중치 상향은 내부등급법(자체 위험 모형) 은행만 대상(세계일보·비즈워치 2026-12-10) - 규칙·용어·budget 안내가 같게
_rw276 = budget.risk_weight_note(20000, 15140, ns(cash=5000, income=4000, region="", price=20000, debt_yearly=0, rate=4.98, years=30))
check("R276 위험가중치 내부등급법 은행만", "내부등급법" in budget.R["bank_capital_note"] and "내부등급법" in _g132
      and _rw276 and "자체 위험 모형" in _rw276 and "두 곳 이상" in _rw276 and any("segye.com/newsView/20261210509156" in u for u in budget.R["sources"]))

# R277 스크립트 정확성: 갈아타기 모자란 돈 억 표기·find 예산이 지역 최고가의 몇 배면 금액 확인·띄어쓰기 오류 예시는 실제 옵션으로
_s277 = budget.sale_plan(50000, 60000, 3000)
check("R277 매도 모자란 돈 억 표기", "1억 220만원이 모자라요" in _s277["note"] and "10,220" not in _s277["note"]
      and "1억 2,220만원이 더 모자라서" in budget.sale_plan(50000, 65000, 3000)["note"])
_f277 = _fd.pick([[{"median": 533000, "n6m": 4}]], 5000000, 0.75, 84, 12)
check("R277 find 예산이 너무 크면 금액 확인", "53억 3,000만원으로 예산(500억원)의 11%예요" in _f277["note"] and "만원 단위로 다시" in _f277["note"]
      and "만원 단위로 다시" not in _fd.pick([[{"median": 94000, "n6m": 4}]], 200000, 0.75, 84, 12)["note"])
_r = _run("find.py", "--max", "20억", "--areas", "청주", "흥덕")
check("R277 find 띄어쓰기 예시 --areas", '--areas "청주 흥덕"' in _r.stderr and "--region" not in _r.stderr.splitlines()[0])
_r = _run("budget.py", "--cash", "3억", "5천", "--income", "9000")
check("R277 budget 띄어쓰기 예시 --cash", '--cash "3억 5천"' in _r.stderr and "Traceback" not in _r.stderr)

# R278 대화 품질: 머리말(「아래가 답장이에요」) 금지, 1주택자도 수도권 추가 매수 주담대 원칙 불가
_lr278 = _j.loads((_root / "rules" / "loan_rules.json").read_text(encoding="utf-8"))
check("R278 머리말 금지 예시", "「아래가 답장이에요」" in skill)
check("R278 multi_home_note 수도권 한 채라도", "집이 한 채라도" in _lr278["multi_home_note"] and "2주택 이상이면 안 나와요" not in _lr278["multi_home_note"])

# R279 모바일 꼬리말 줄끝에 「·」가 남지 않게 구분점은 뒤 출처 쪽에 붙임 · 청약 마지막 줄 밑줄과 섹션 선이 겹쳐 두 줄 X
check("R279 꼬리말 구분점이 줄끝에 안 남음", '</span> · <span' not in _html.split("<footer>")[1] and '<i class=sep>· </i>대출 규제 기준일' in _html)
check("R279 청약 목록 마지막 줄 밑줄 없음", ".plain li:last-child{border-bottom:0}" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate/templates/report.css").read_text(encoding="utf-8"))

# R280 README·설치 경험: 「키 복사했어」 직접 치기·허락 창·새로 열기(/exit)·API 전부 거절이어도 방금 신청이면 기다리기
_rd280 = (pathlib.Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
_st280 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
check("R280 README 키 복사했어 직접 치기·허락·/exit", "**직접 쳐서**" in _rd280 and "허락(Yes)" in _rd280 and "`/exit`" in _rd280
      and "직접 쳐 달라고" in _rd280 and "직접 쳐서 보내 달라고" in _st280)
check("R280 전부 거절 → 방금 신청이면 1~2시간 뒤", "전부 거절됐어요」 줄이 같이 나와도" in _rd280 and "그 줄들의 API 이름을 모두" in _rd280
      and "방금 활용신청했다면" in pathlib.Path(_dr.__file__).read_text(encoding="utf-8") and "키를 다시 받게 하지 말고" in _st280)

# R281 용어·원칙: 원칙의 「㎡당 가격 추세」는 analyze에 없음 → region_trend.yoy_pct, 1순위 2년은 조정대상지역도, 추첨제
_pr281 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
_gl281 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R281 원칙에 ㎡당 추세 없음·region_trend", "㎡당" not in _pr281 and _pr281.count("region_trend.yoy_pct") >= 4)
check("R281 1순위 2년 조정대상지역·추첨제", "투기과열지구·조정대상지역(청약과열지역) 2년" in _gl281 and "- 추첨제:" in _gl281)

# R282 에러·예외: find --min 7억(금액) → 넣을 비율, 깨진 관심 목록 → 들어 있던 단지, 짧은 키 → 끝까지 복사
_r = _run("find.py", "--max", "9억", "--areas", "마포구", "--min", "7억")
check("R282 find --min 금액 → 비율 안내", _r.returncode != 0 and "--min-ratio 77%" in _r.stderr and "Traceback" not in _r.stderr)
_r = _run("find.py", "--max", "90000", "--areas", "마포구", "--min-ratio", "100000")
check("R282 find --min-ratio 예산보다 큰 금액", "이상이에요" in _r.stderr and "Traceback" not in _r.stderr)
with _tf.TemporaryDirectory() as _h:
    _cfg = pathlib.Path(_h) / ".config" / "k-realestate"; _cfg.mkdir(parents=True)
    (_cfg / "watch.json").write_text('[{"area":"마포구","apt":"마포래미안푸르지오","size":84},{"area":"성남 분당","apt":"파크뷰","size":84,},]', encoding="utf-8")
    _r = _run("watch.py", "list", home=_h)
    check("R282 깨진 관심 목록 → 들어 있던 단지", "깨졌어요" in _r.stderr and "마포구 마포래미안푸르지오 84, 성남 분당 파크뷰 84" in _r.stderr)
_oe282 = _os.environ.get("DATA_GO_KR_KEY"); _os.environ["DATA_GO_KR_KEY"] = "abc"
try: check("R282 짧은 키 → 끝까지 복사", "3글자로 너무 짧아요" in _cm.key_error("https://x/RTMSDataSvcAptTradeDev/get"))
finally:
    if _oe282 is None: _os.environ.pop("DATA_GO_KR_KEY", None)
    else: _os.environ["DATA_GO_KR_KEY"] = _oe282

# R283 대화 품질: 「갈아타려는데 양도세」 → 일시적 2주택 한 줄 + 남은 대출, 청약 당첨 표 앞 줄글 반복 X
_sit283 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R283 갈아타기 양도세 → 일시적 2주택·남은 대출", "「갈아타려는데 양도세」" in _sit283 and "「일시적 2주택」 한 줄" in _sit283 and "**일시적 2주택**" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))
check("R283 청약 당첨 표 앞 줄글 반복 X", "표 앞에 같은 순서를 줄글로 한 번 더 쓰지 않는다" in _sit283)

# R284 코드 품질: summary 마지막 거래·find 예산과 먼 안내·budget 최대가 0 안내를 함수로 분리(동작 그대로)
_ld284 = [_mk45("202606", 9, 94000), _mk45("202606", 10, 90000), _mk45("202606", 10, 60000)]
check("R284 last_deal_text 같은 날 여러 건·특이 섞임", _wt.last_deal_text(_ld284, 90000) == " · 마지막 거래 2026.06.10 9.00억·6.00억(같은 날 2건)(시세와 20% 넘게 차이 나는 특이 거래 섞임)")
check("R284 last_deal_text 한 건", _wt.last_deal_text(_ld284[:1], 94000) == " · 마지막 거래 2026.06.09 9.40억")
check("R284 far_note 예산 3배·평형 줄여도 X", "예산의 3.0배라" in _fd.far_note([{"median": 90000, "over_budget_pct": 200.0}], [], 30000, 84)
      and "평형을 줄여도" in _fd.far_note([{"median": 90000, "over_budget_pct": 200.0}], [], 30000, 84))
check("R284 far_note 금액 오타·가까우면 빈칸", "만원 단위로" in _fd.far_note([], [{"median": 100000}], 5000000, 84) and _fd.far_note([{"median": 31000, "over_budget_pct": 3.3}], [], 30000, 84) == "")
check("R284 max_price_note 갈아타기 빚·0·작음·정상", "팔아도" in budget.max_price_note(0, {"net_from_sale": -5000, "other_cash": 1000})
      and "현금이 없거나" in budget.max_price_note(0) and "300만원뿐" in budget.max_price_note(300) and budget.max_price_note(50000) is None)

# R285 새 기능: 시·도 이름만 + 단지 이름이면(analyze 부산 엘시티) 그 안에서 단지가 거래된 구를 찾는다
_oc285 = _rt.collect
_by285 = {"26350": [{"aptNm": "엘시티"}, {"aptNm": "래미안"}], "26260": [{"aptNm": "래미안"}, {"aptNm": "래미안"}]}
_rt.collect = lambda kind, code, n: _by285.get(code, [])
try:
    import io as _io285, contextlib as _cl285
    with _cl285.redirect_stderr(_io285.StringIO()) as _er285:
        _one285 = _rt.locate_complex("부산", "엘시티")
    check("R285 시·도 + 단지 → 한 구", _one285 == ("26350", "부산광역시 해운대구") and "해운대구에만" in _er285.getvalue())
    try:
        with _cl285.redirect_stderr(_io285.StringIO()): _rt.locate_complex("부산", "래미안"); _m285 = None
    except _rt.AmbiguousRegion as e: _m285 = e
    check("R285 여러 구면 거래 수와 예시", _m285 is not None and "동래구 2건, 해운대구 1건" in str(_m285) and "예: 부산 동래구" in str(_m285)
          and _m285.names == ["부산광역시 동래구", "부산광역시 해운대구"])
    try:
        with _cl285.redirect_stderr(_io285.StringIO()): _rt.locate_complex("부산", "없는이름"); _n285 = None
    except _rt.AmbiguousRegion as e: _n285 = str(e)
    check("R285 못 찾으면 한 줄", _n285 and "거래를 못 찾았어요" in _n285)
    try: _rt.locate_complex("경기", "래미안"); _g285 = None
    except _rt.AmbiguousRegion as e: _g285 = str(e)
    check("R285 경기는 넓다고 API 부르기 전에 멈춤", _g285 and "47곳" in _g285 and "수원" in _g285)
    try: _rt.locate_complex("중구", "래미안"); _j285 = None
    except _rt.AmbiguousRegion as e: _j285 = str(e)
    check("R285 시·도 아닌 모호한 지역은 원래 안내", _j285 and "여러 곳이에요" in _j285)
finally: _rt.collect = _oc285
_sk285 = (_root / "SKILL.md").read_text(encoding="utf-8")
check("R285 SKILL·README에 시·도 + 단지 사용법", "부산 엘시티" in _sk285 and "부산 엘시티" in (_root.parent / "README.md").read_text(encoding="utf-8"))

# R286 SKILL.md 다듬기: 수준 질문엔 「모르겠어요」 안 붙임, 오피스텔 첫 문장 예고 X, 생애최초 괄호 정리, 설명 길이
check("R286 수준 질문엔 모르겠어요 안 붙임", "끝엔 항상 「모르겠어요」(1번은 빼고)" in skill)
check("R286 오피스텔 첫 문장 결론", "「먼저 따져 볼 게 있어요」 같은 예고 X" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
check("R286 생애최초 괄호 한 문장", "`--first` 없는 금액 한 줄" in skill and "없는 값도 한 줄" not in skill)
check("R286 description 1024자 안", len(skill.split("description: ", 1)[1].split("\n", 1)[0]) <= 1024)

# R287 스크립트 정확성: 이름이 「단지」로 끝나면 「단지」를 또 붙이지 않음(가재마을6단지 단지는 X)
import common as _cm287
check("R287 apt_word 단지 겹침 X", _cm287.apt_word("가재마을6단지") == "가재마을6단지" and _cm287.apt_word("청구3") == "청구3 단지"
      and _cm287.apt_word("가재마을6단지", quote=True) == "'가재마을6단지'")
_ns287 = _wt.no_size_msg({"apt": "가재마을6단지", "area": "세종", "size": 59.0}, [{"excluUseAr": "84.9"}])
check("R287 watch 평형 없음 안내에 단지 겹침 X", "단지 단지" not in _ns287 and _ns287.startswith("가재마을6단지는"))

# R288 대출·세금 규칙 최신성: 전세대출 제한 문구는 「들어가 산 적 없는」(안 산=안 샀다로 읽힘 X), README 2027 줄에 전세대출, stress_type_note는 결과 키
_rules288 = (_root / "rules" / "loan_rules.json").read_text(encoding="utf-8")
_readme288 = (_root.parent / "README.md").read_text(encoding="utf-8")
check("R288 전세대출 문구 뜻 분명", "한 번도 안 산" not in _rules288 and "들어가 산 적 없는" in budget.R["jeonse_loan_note"])
check("R288 README 2027 줄에 전세대출·감면 기한", "전세대출이 원칙적으로 막힘" in _readme288 and "2028년 말까지 사는 집) |" in _readme288)
check("R288 stress_type_note는 loan_rules 키 아님", "stress_type_note" not in budget.R and "결과의 `stress_type_note`" in skill)

# R289 스크립트 정확성: 청약 '중구'·'남구'처럼 여러 시·도에 있는 이름이면 섞임 안내(광주는 기존 안내 그대로)
_mx289 = _sb.mixed_region_note("중구", [{"addr": "대구광역시 중구 동인동1가 9"}, {"addr": "서울특별시 중구 중림동 157-2"}, {"addr": "대구광역시 중구 x"}])
check("R289 청약 여러 시·도 섞임 안내", _mx289 is not None and "(대구, 서울)" in _mx289 and "'대구 중구'처럼" in _mx289 and "'중구'가" in _mx289)
check("R289 한 시·도면 안내 X·광주는 기존 문구", _sb.mixed_region_note("대구 중구", [{"addr": "대구광역시 중구 x"}]) is None
      and "경기 광주" in (_sb.mixed_region_note("광주", [{"addr": "경기도 광주시 x"}, {"addr": "전남광주통합특별시 북구 y"}]) or "")
      and _sb.short_province("전남광주통합특별시 북구 y") == "광주" and _sb.short_province("전남광주통합특별시 광양시 y") == "전남"
      and _sb.short_province("충청남도 천안시 x") == "충남" and _sb.short_province("강원특별자치도 춘천시") == "강원")

check("R289 unit_note 예시가 넣은 숫자로", "0.5억이면 5000 또는 0.5억으로" in (budget.unit_note(ns(cash=0.5)) or "")
      and "연봉 8천만 원이면 8000으로" in (budget.unit_note(ns(income=8)) or "")
      and "3억이면 30000 또는 3억, 연봉 6천만 원이면 6000으로" in (budget.unit_note(ns(cash=3, income=6)) or "")
      and "연봉 6천만 원이면 6000으로" in (budget.unit_note(ns(cash=50)) or ""))

# R290 페르소나(bank 5·6): 거래량 note 「신고가 끝난」이 신고가(최고가)로 읽혀 답장에 그대로 옮겨짐, 초급 원칙 줄 비교 숫자·특이 거래 줄
check("R290 거래량 note는 「신고 기한이 지난」(신고가 X)", "신고 기한이 지난 2026.05~2026.10" in _v93["note"] and "신고가" not in _v93["note"])
check("R290 초급 원칙 비교 숫자도 셈·특이 거래 줄 X", "숫자 하나, 비교값도" in skill and "→토허(유예·특이 거래 X)" in skill)

# R291 리포트 디자인: 360·390폭 휴대폰에서 월 상환 칸 「한국은행 주담대 평균금리 2026.10」이 통째로 안 끊겨 옆 칸 경계를 넘음
check("R291 긴 설명 줄은 끝 낱말만 붙임", _rp93.tail_nw("한국은행 주담대 평균금리 2026.10") == '한국은행 주담대 <span class="nw">평균금리 2026.10</span>'
      and _rp93.tail_nw("평균 2026.10") == '<span class="nw">평균 2026.10</span>' and _rp93.tail_nw("") == "")
_h291 = _rp93.render(_j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8")))
check("R291 예산 칸 금리 출처·현금·취득세 줄이 앞에서 줄바꿈 가능", '<span class="nw">한국은행' not in _h291 and '필요한 현금 <span class="nw">' in _h291 and '취득세·부대비 <span class="nw">' in _h291)
check("R291 3열 비교표 좁은 폭 글자 한 단계 작게", "@media (max-width:400px){.cmp.n3{font-size:12px" in (_root / "templates" / "report.css").read_text(encoding="utf-8"))

# R292 README·설치: 지역 수는 부모 시(수원시 등) 빼고 센 실제 조회 단위, 한계의 「신고가 끝난」(최고가로 읽힘), 업데이트는 pull 실패 시 지우기·복사 X
_r292 = (_root.parent / "README.md").read_text(encoding="utf-8")
_sgg292 = _j.loads((_root / "data" / "sgg.json").read_text(encoding="utf-8"))
_n292 = sum(1 for v in _sgg292.values() if not any(w != v and w.startswith(v + " ") for w in _sgg292.values()))
check("R292 README 지역 수 = 조회 단위(부모 시 제외)", f"전국 시·군·구 {_n292}곳" in _r292)
check("R292 README 「신고가 끝난」 없음", "신고가 끝난" not in _r292)
check("R292 README 업데이트는 pull && rm && cp 한 줄", "cd ~ && git -C k-realestate-skill pull && rm -rf ~/.claude/skills/k-realestate && cp -r" in _r292)

# R293 용어·원칙: 분양권에 나오던 전매제한·원칙 14의 리모델링 풀이, 원칙의 어려운 말(마지노선·레버리지·전이·전조·수급) 풀기
_g293 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_p293 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R293 용어집 전매제한 항목(2023-04-07 수도권 3년·비수도권 1년)", "**전매제한**" in _g293 and "2023-04-07" in _g293.split("**전매제한**")[1].split("\n\n")[0] and "최대 3년" in _g293)
check("R293 용어집 리모델링(15년·15%)", "리모델링: " in _g293 and "15년" in _g293.split("리모델링: ")[1].split("\n")[0])
check("R293 원칙 어려운 말 풀기", not any(w in _p293 for w in ("마지노선", "전이가", "전조", "무리한 레버리지")) and "(수급)" in _p293)

# R294 에러·예외: Ctrl+C면 Traceback 대신 한 줄, 모르는 옵션 뒤 음수 값(-3)은 옵션으로 안 셈·--debt-payment/--debt-monthly → --debt-yearly, 후보가 이름 글자뿐
_r294 = _run("-c", "import common; raise KeyboardInterrupt")
check("R294 Ctrl+C → 한 줄(Traceback X)", "중간에 멈췄어요" in _r294.stderr and "Traceback" not in _r294.stderr)
_r294 = _run("-c", "import common; raise ValueError('x')")
check("R294 다른 오류는 Traceback 그대로", "Traceback" in _r294.stderr and "중간에 멈췄어요" not in _r294.stderr)
_r294 = _run("budget.py", "--cash", "30000", "--income", "8000", "--debt-payment", "-3")
check("R294 모르는 옵션 뒤 -3은 값", "모르는 옵션이에요: --debt-payment." in _r294.stderr and "혹시 --debt-yearly인가요?" in _r294.stderr)
_r294 = _run("budget.py", "--cash", "30000", "--income", "8000", "--debt-monthly", "50")
check("R294 --debt-monthly → 1년 치로", "혹시 --debt-yearly인가요? 달마다 갚는 돈이면 12를 곱한" in _r294.stderr)
with _tf.TemporaryDirectory() as _h294:
    _s294 = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8")); _s294["candidates"] = ["마포"]
    (pathlib.Path(_h294) / "s.json").write_text(_j.dumps(_s294, ensure_ascii=False), encoding="utf-8")
    _r294 = _run("report.py", str(pathlib.Path(_h294) / "s.json"), str(pathlib.Path(_h294) / "o.html"))
    check("R294 후보가 이름 글자뿐 → 묶음 모양 안내", _r294.returncode == 1 and '1번째 후보가 { ... } 묶음이 아니에요("마포")' in _r294.stderr)

# R295 대화 품질: find 표의 「연한 임박」을 초급엔 풀이(노원 59 5억 답장에서 용어 그대로), glossary 기준(25년)과 같게
check("R295 초급 age_flag 풀이", "(초급은 「연한 임박(지은 지 25년+)」" in skill
      and "25년 넘으면 「연한 임박」" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate/rules/glossary.md").read_text(encoding="utf-8"))

# R296 코드 품질: 매매 선·전세 띠의 실선/점선/점 path를 line_paths 하나로, 연월 표기 ym_text 하나로, watch 「이미 감시 중」 한 함수
import report as _rp296
_X296, _Y296 = (lambda i: i * 10.0), (lambda v: v / 2)
check("R296 line_paths 실선·점선(건너뛴 달)·점", _rp296.line_paths([(0, 4), (1, 6), (3, 8)], _X296, _Y296)
      == ("M0.0,2.0L10.0,3.0", "M10.0,3.0L30.0,4.0", "M0.0,2.0h0M10.0,3.0h0M30.0,4.0h0"))
check("R296 ym_text·last_ym", _rp296.ym_text("202606") == "2026.06" and _rp296.last_ym([{"ym": "202605", "median": 1}, {"ym": "202606", "median": None}]) == "2026.05")
_src296 = (_root / "scripts" / "report.py").read_text(encoding="utf-8")
check("R296 report 선 그리기 한 곳", _src296.count("(solid if i1 - i0 == 1 else dashed)") == 1)
_buf296 = io.StringIO()
with contextlib.redirect_stdout(_buf296): _rc296 = _wt.say_watching({"area": "마포구", "apt": "마포래미안푸르지오", "size": 84})
check("R296 이미 감시 중 한 줄·종료코드 0", _rc296 == 0 and _buf296.getvalue().strip() == "이미 감시 중인 단지예요: 마포구 마포래미안푸르지오 84㎡"
      and (_root / "scripts" / "watch.py").read_text(encoding="utf-8").count("이미 감시 중인 단지예요") == 1)

# R297 새 기능: 시·도 안 단지 찾기가 6개월 0건이면 12개월로 한 번 더(거래 드문 단지)
_oc297 = _rt.collect
_seen297 = []
def _fake297(kind, code, n):
    _seen297.append(n)
    return [{"aptNm": "드문단지"}] if code == "26350" and n >= 12 else []
_rt.collect = _fake297
try:
    import io as _io297, contextlib as _cl297
    with _cl297.redirect_stderr(_io297.StringIO()) as _er297:
        _one297 = _rt.locate_complex("부산", "드문단지")
    check("R297 6개월 0건 → 12개월로 찾음", _one297 == ("26350", "부산광역시 해운대구") and "12개월로 넓혀" in _er297.getvalue()
          and "거래가 드문 단지" in _er297.getvalue() and set(_seen297) == {6, 12})
    _seen297.clear()
    try:
        with _cl297.redirect_stderr(_io297.StringIO()): _rt.locate_complex("부산", "없는이름"); _n297 = None
    except _rt.AmbiguousRegion as e: _n297 = str(e)
    check("R297 12개월도 없으면 12개월로 안내", _n297 and "최근 12개월" in _n297 and "못 찾았어요" in _n297)
    _rt.collect = lambda kind, code, n: ([{"aptNm": "엘시티"}] if code == "26350" else [])
    _seen297.clear()
    with _cl297.redirect_stderr(_io297.StringIO()) as _e2297: _rt.locate_complex("부산", "엘시티")
    check("R297 6개월에 있으면 넓히지 않음", "넓혀" not in _e2297.getvalue() and "드문" not in _e2297.getvalue())
finally: _rt.collect = _oc297
check("R297 README·regions에 12개월 재시도", "12개월까지" in (_root.parent / "README.md").read_text(encoding="utf-8")
      and "12개월로 한 번 더" in (_root / "rules" / "regions.md").read_text(encoding="utf-8"))

# R298 SKILL.md 다듬기: 「이제 답장을 적을게요」 예고 금지, 갈아타기 assumptions 줄이지 않기, 본문 17.4KB
_sit298 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R298 SKILL 답장 예고 문장 금지", "「이제 답장을 적을게요」" in skill)
check("R298 갈아타기 assumptions 전부·덧붙임 제한과 따로", "`assumptions`는 줄이지 말고 전부" in _sit298 and "초급 덧붙임 2줄 제한과 따로" in _sit298)
check("R298 SKILL 17.4KB 이하", len(skill.encode("utf-8")) <= 17400)

# R299 스크립트 정확성: 4층 이상이 더 싸면 저층 안내 없음(창원 무학 56㎡ 5층짜리), subscription 띄어 넣은 지역 합치기(화성 동탄)
_pb299 = _an.price_block([_d251(0, 49500, 3), _d251(1, 50900, 3), _d251(0, 46300, 1, 7)] + [_d251(3, 46500, 5), _d251(3, 45000, 5, 5), _d251(4, 46500, 4)], _ms251)
check("R299 4층 이상 중위가 시세보다 싸면 저층 안내 없음", "low_floor_note" not in _pb299)
import subscription as _sb299
_seen299, _on299 = [], _sb299.notices
_sb299.notices = lambda w, m=6: (_seen299.append(w), [])[1]
try:
    with contextlib.redirect_stdout(io.StringIO()): _sb299.main(["화성", "동탄", "--months", "3"])
finally: _sb299.notices = _on299
check("R299 subscription 따옴표 없이 띄어 넣은 지역을 합침", _seen299 == ["화성 동탄"])

# R300: 85㎡ 초과 집이 생애최초 감면을 받으면 감면액의 20%도 농특세(농어촌특별세법 5조 1항 1호)
_d300a, _d300b = budget.acq_detail(50000, True, True), budget.acq_detail(50000, True, False)
check("R300 85㎡ 초과+생애최초 5억 농특세 = 0.2% + 감면 200만의 20%", _d300a["농어촌특별세"] == 100 + 40 and _d300b["농어촌특별세"] == 100)
check("R300 85㎡ 이하는 감면받아도 농특세 0", budget.acq_detail(50000, False, True)["농어촌특별세"] == 0)
_r300 = budget.report(ns(cash=30000, income=8000, region="11440", first=True, price=80000))
check("R300 acq_over_85_extra에 감면분 농특세 포함(8억 160+40)", _r300["acq_over_85_extra"] == 200
      and budget.report(ns(cash=30000, income=8000, region="11440", first=False, price=80000))["acq_over_85_extra"] == 160)
check("R300 리포트 85㎡ 안내에 감면분 20% 포함·loan_rules 메모", "농어촌특별세 200만 원이 더 붙어요(감면받은 취득세의 20% 포함" in budget_block(_r300, over85=True)
      and "20%를 농어촌특별세" in budget.R["acq_relief_note"] and "감면받은 취득세의 20%" not in budget_block(budget.report(ns(cash=30000, income=8000, region="11440", first=False, price=80000)), over85=True))

# R301 오타에 번호가 있으면 그 번호 단지 먼저(watch는 3개만 보여줘 1단지가 잘렸다) / 지역 흐름 basis는 구·시·군 단위
check("R301 비슷한 이름: 물은 번호 단지 먼저", _sg263(["캐슬골드파크4단지", "캐슬골드파크1단지", "캐슬골드파크2단지"], "캐슬골드팍1단지")[:2] == ["캐슬골드파크1단지", "캐슬골드파크"]
      and _sg263(["래미안", "자이"], "래미안") == ["래미안", "자이"] and _sg263(["현대", "현대2차"], "현대") == ["현대", "현대2차"])
check("R301 지역 흐름 단위: 세종·삼척은 시, 울릉은 군, 마포는 구", [_an.region_unit(n) for n in ("세종특별자치시", "강원특별자치도 삼척시", "경상북도 울릉군", "서울특별시 마포구", "")] == ["시", "시", "군", "구", "구"]
      and _an.region_block(_rows37, _ms37, "세종특별자치시")["basis"].startswith("시 안 모든 평형"))

# R302 대화 품질: find 결과 더 있으면 말하기·초급 median은 중위가 풀이, 금리만 보인 답장엔 투자 권유 면책 X
_sit302 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "situations.md").read_text(encoding="utf-8")
check("R302 find 더 있으면 말하고·median 중위가 풀이", "더 있으면 말하고" in skill and "`median`은 중위가로 풀이" in skill)
check("R302 금리만 답장 면책 X·사전심사 O", "금리만 보여준 답장" in _sit302 and "붙이지 않는다(시세·예산 숫자를 냈을 때만)" in _sit302 and "중위가" in (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "rules" / "glossary.md").read_text(encoding="utf-8"))

# R303 리포트 디자인: 좁은 화면 꼬리말 출처는 한 줄씩 세우고 구분점 숨김(390폭에서 「· 청약:」이 줄 첫머리로 내려감)
_css303 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate/templates/report.css").read_text(encoding="utf-8")
check("R303 좁은 화면 꼬리말 출처 한 줄씩·구분점 숨김", "footer .src{display:block}footer .src .sep{display:none}" in _css303 and _html.split("<footer>")[1].count('class="nw src"') >= 2)

# R304 README·설치: 지우기에 받아 둔 원본(~/k-realestate-skill)·리포트 폴더, 스킬 안 setup.md에도 지우기(README는 스킬 폴더에 안 들어감)
_rd304 = open("README.md", encoding="utf-8").read().split("### 지우기")[1].split("## 직접 실행하기")[0]
_su304 = open("k-realestate/rules/setup.md", encoding="utf-8").read()
check("R304 README 지우기에 원본 폴더·리포트 폴더", "rm -rf ~/k-realestate-skill" in _rd304 and "$HOME\\k-realestate-skill" in _rd304 and "k-realestate-reports/" in _rd304)
check("R304 setup.md 지우기·SKILL 포인터", "## 스킬 지우기" in _su304 and "rm -rf ~/.claude/skills/k-realestate" in _su304 and "rm -rf ~/k-realestate-skill" in _su304 and "업데이트·삭제는 `rules/setup.md`" in open("k-realestate/SKILL.md", encoding="utf-8").read())

# R305 용어·원칙: 원칙의 지역 흐름 정의 한 번(시·군 포함, 「구 전체」 반복 X)·계약 전 중개사 등록·매도인 본인 확인·양도세 용어 이름
_p305 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
_c305 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_s305 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_g305 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R305 원칙 지역 1년 흐름 정의(시·군)·구 전체 반복 X", "구 전체" not in _p305 and "「지역 1년 흐름」 = analyze.py" in _p305 and "시·군" in _p305.split("「지역 1년 흐름」")[1][:80])
check("R305 계약 전 중개사 등록·매도인 본인 확인", "국가공간정보포털" in _c305 and "매도인 본인 확인" in _c305 and "인감증명서" in _c305)
check("R305 situations 용어 참조 이름이 용어집 제목과 같음", all(f"**{n}" in _g305 for n in re.findall(r"「([^」]+)」", " ".join(re.findall(r"glossary\.md`((?:[ ·]?「[^」]+」)+)", _s305 + _c305)))))

# R306 에러·예외: 주소처럼 동·읍·면까지 쓴 지역('마포구 아현동')은 그 시·군·구로(전엔 「혹시 안동시?」), 동 이름만이면 시·군·구를 달라고, 긴 입력은 30글자로 줄여 되풀이
def _err306(q):
    try: resolve_sgg(q); return ""
    except AmbiguousRegion as e: return str(e)
check("R306 동·읍·면까지 쓴 지역 → 시·군·구", [resolve_sgg(q)[0][0] for q in ("마포구 아현동", "서울 마포구 아현동", "분당구 정자동", "남양주 진접읍", "서울 중구 을지로3가")] == ["11440", "11440", "41135", "41360", "11140"]
      and resolve_sgg("안동")[0][0] == "47170")
import watch as _w306
check("R306 감시 목록도 '마포구 아현동' = '마포구'(중복 감시 X)", _w306.region_key("마포구 아현동") == _w306.region_key("마포구") == ("11440",))
check("R306 동 이름만이면 시·군·구 안내(안동시 짐작 X)·여의도 동네 안내 유지", "동·읍·면 이름 같아요" in _err306("아현동") and "안동" not in _err306("아현동") and "송파구" in _err306("잠실동"))
check("R306 긴 입력은 30글자+…로 되풀이", "…' 지역을 못 찾았어요" in _err306("가" * 100) and len(_err306("서울 마포구 아현동 래미안 사고 싶은데 어때요 정말로 궁금해요")) < 120)

_sit307 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R307 첫 줄 「답장」「조회」 예고 금지", "(첫 줄에 「답장」「조회」 말 X)" in skill)
check("R307 동네 흐름 「구 전체」는 첫 문장에 한 번", "○○구 전체(모든 평형)는" in _sit307 and "표 아래 글머리로 또 쓰지 않는다" in _sit307)

# R308 코드 품질: peak_deal 거래별 판정을 _peak_verdict로, 시·도 훑기 _province_scan·단지 거래 수 complex_count 하나로, score 배우자 점수·안내·날짜 검사 분리
import score as _sc308
def _d308(ym, day, price): return {"dealYear": ym[:4], "dealMonth": ym[4:], "dealDay": str(day), "ym": ym, "dealAmount": str(price)}
_srt308 = sorted([_d308(f"2025{m:02d}", 5, 60000) for m in range(1, 9)] + [_d308("202504", 9, 80000)], key=_rt.deal_order)
check("R308 _peak_verdict 혼자 튄 거래 skip·나머지 keep", [_rt._peak_verdict(_srt308, i) for i in range(len(_srt308))].count("skip") == 1
      and _rt.peak_deal(_srt308)[0]["dealAmount"] == "60000")
_srt308b = sorted([_d308("202510", d, 60000) for d in (1, 2, 3)] + [_d308("202511", 9, 80000)], key=_rt.deal_order)
check("R308 마지막 튄 거래는 확인 대기(pending)", _rt._peak_verdict(_srt308b, 3) == "pending" and len(_rt.peak_deal(_srt308b)[2]) == 1)
_oc308 = _rt.collect
_rt.collect = lambda kind, code, n: [{"aptNm": "래미안", "umdNm": "아현동"}] * (3 if code == "B" else 1)
try:
    with contextlib.redirect_stderr(io.StringIO()):
        _f308 = _rt._province_scan([("A", "가 A구"), ("B", "가 B구")], "래미안")
        _rt.collect = lambda kind, code, n: [{"aptNm": "래미안", "umdNm": "아현동"}] * (2 if code == "A" and n == 12 else 0)
        _g308 = _rt._province_scan([("A", "가 A구"), ("B", "가 B구")], "래미안")
finally: _rt.collect = _oc308
check("R308 _province_scan 많은 순·6개월 없으면 12개월", _f308 == ([(3, "B", "가 B구"), (1, "A", "가 A구")], 6) and _g308 == ([(2, "A", "가 A구")], 12))
_on308 = _sc308.datetime.date(2026, 12, 14)
check("R308 with_spouse 17점 막힘·배우자 3점", _sc308.with_spouse(16, _sc308.datetime.date(2010, 1, 1), _on308) == (17, 1, 2)
      and _sc308.with_spouse(5, None, _on308) == (5, 0, 0))

# R309 새 기능: 갈아타기 기한 달력 switch.py(주담대 처분 6개월·양도세/취득세 일시적 2주택 2~3년, 매도 잔금일 대조·메울 돈)
import switch as _sw309
_D = _sw309.datetime.date
_t309 = _D(2026, 12, 14)
_a309 = _sw309.plan(_D(2027, 3, 31), "11200", "성동구", "11350", "노원구", _t309, sell_date=_D(2027, 11, 30),
                    old_date=_D(2026, 6, 1), sell_price=90000, sell_loan=30000)
check("R309 규제→규제: 6개월·양도세 2년·취득세 2년", [(d["name"], d["date"]) for d in _sw309.plan(_D(2027, 3, 31), "11200", "", "11350", "", _t309)["deadlines"]] ==
      [("주담대 처분 조건", "2027-09-30"), ("양도세 일시적 2주택", "2029-03-31"), ("취득세 일시적 2주택", "2029-03-31")]
      and _a309["summary"].startswith("지금 집은 2027-09-30까지"))
check("R311 산 지 1년 안에 새 집이면 양도세 기한 빼기", [d["name"] for d in _a309["deadlines"]] == ["주담대 처분 조건", "취득세 일시적 2주택"]
      and any("양도세 기한은 뺐어요. 새 집 잔금을 2027-06-01 이후로" in n for n in _a309["notes"]))
check("R309 늦게 팔면 기한 넘김·메울 돈·1년/2년 보유 안내", _a309["bridge"]["days"] == 244 and _a309["bridge"]["checks"][0]["over_days"] == 61
      and _a309["bridge"]["bridge_amount"] == 90000 - 30000 - _sw309.sale_plan(90000, 30000, 0)["sell_brokerage"]
      and any("1년이 안 돼서" in n for n in _a309["notes"]) and any("2년 보유는 2028-06-01" in n for n in _a309["notes"]))
_b309 = _sw309.plan(_D(2026, 9, 15), "11200", "", "11350", "", _t309, contract=_D(2026, 7, 30))
check("R309 2026-08-03까지 계약·10-01 전 취득이면 3년", [d["rule"] for d in _b309["deadlines"]] == ["6개월", "3년", "3년"])
_c309 = _sw309.plan(_D(2027, 3, 31), "26350", "", "26500", "", _t309, sell_date=_D(2027, 3, 1))
check("R309 지방 비규제: 대출·취득세 기한 없음·먼저 팔면 두 채 아님", [d["name"] for d in _c309["deadlines"]] == ["양도세 일시적 2주택"]
      and not any("3주택부터" in n for n in _c309.get("notes", [])) and _c309["bridge"]["order"] == "먼저 팔기" and "걸리지 않아요" in _c309["summary"]
      and any("3주택부터" in n for n in _sw309.plan(_D(2027, 3, 31), "26350", "", "26500", "", _t309)["notes"]))
check("R309 --no-loan이면 6개월 빼기·말일 맞춤", "주담대 처분 조건" not in [d["name"] for d in _sw309.deadlines(_D(2027, 3, 31), "11200", "11350", loan=False)]
      and _sw309.add_months(_D(2027, 8, 31), 6) == _D(2028, 2, 29))
_r = _run("switch.py", "--new-date", "2027-03", "--new-region", "성동구", "--old-region", "노원구")
check("R309 일 없는 날짜 안내", _r.returncode == 2 and "일까지 넣어 주세요" in _r.stderr)
_r = _run("switch.py", "--new-date", "2027년 3월 31일", "--new-region", "성동구", "--old-region", "노원구", "--today", "2026-12-14")
check("R309 한글 날짜·실행", _r.returncode == 0 and '"2027-09-30"' in _r.stdout)
_r = _run("switch.py", "--new-date", "2027-03-31", "--new-region", "성동구", "--old-region", "노원구", "--sell-price", "9억")
check("R309 메울 돈은 매도 잔금일 같이", _r.returncode != 0 and "--sell-date" in _r.stderr)
# R311 스크립트 정확성: switch 1년 안 갈아타기·먼저 팔기·매도가보다 대출이 많을 때
_e311 = _sw309.plan(_D(2027, 1, 10), "26350", "", "26500", "", _t309, old_date=_D(2026, 3, 1))
check("R311 기한이 하나도 없으면 summary 안내(죽지 않음)", _e311["deadlines"] == [] and "정해진 처분 기한은 없어요" in _e311["summary"])
_f311 = _sw309.plan(_D(2027, 1, 10), "26350", "", "26500", "", _t309, sell_date=_D(2027, 1, 5), old_date=_D(2026, 3, 1))
check("R311 먼저 팔면 1년 일시적 2주택 안내 X·2년 보유 안내 O", not any("1년이 안 돼서" in n for n in _f311["notes"])
      and any("2년 보유는 2028-03-01" in n for n in _f311["notes"]) and _f311["summary"].endswith("두 채가 되는 기간이 없어요."))
_g311 = _sw309.plan(_D(2026, 10, 15), "11440", "", "11440", "", _t309, old_date=_D(2025, 10, 20))
check("R311 이미 지난 잔금일엔 잔금 미루라는 말 X", any("양도세 기한은 뺐어요" in n and "이후로" not in n for n in _g311["notes"]))
_h311 = _sw309.bridge(_D(2027, 3, 31), _D(2027, 6, 30), [], 150000, 200000)
check("R311 매도가보다 대출이 많으면 더 넣을 돈 안내", _h311["bridge_amount"] == 0 and "내 돈을 더 넣어야" in _h311["bridge_note"])
check("R309 SKILL·situations·README에 switch.py", "switch.py" in skill and "switch.py" in _readme
      and "switch.py" in (_root / "rules" / "situations.md").read_text(encoding="utf-8") and "언제 팔아야 해" in skill)

# R310 SKILL.md 다듬기: 잔금일 트리거, 금액 단위는 switch도 「3억」, description 여유
check("R310 트리거 잔금일·세금 합침·설명 1010자 이하", "잔금일 어떻게 맞춰" in _desc and "취득세·양도세·종부세 얼마" in _desc and len(_desc) <= 1010)
check("R310 금액 「3억」 안내가 스크립트 전부(switch 포함)", "금액은 만원(`3억`도 됨)" in skill and "type=man" in (_root / "scripts" / "switch.py").read_text(encoding="utf-8"))

# R312: 취득세 일시적 2주택 경과조치는 2026-08-26 계약금(양도세 8-03과 다름)
_a312 = _sw309.deadlines(_D(2027, 3, 31), "11200", "11350", contract=_D(2026, 8, 20))
check("R312 8-04~8-26 계약: 양도세 2년·취득세 3년", [(d["name"], d["rule"]) for d in _a312] ==
      [("주담대 처분 조건", "6개월"), ("양도세 일시적 2주택", "2년"), ("취득세 일시적 2주택", "3년")] and "2026-08-26까지 계약" in _a312[2]["why"])
check("R312 8-27 계약이면 취득세 2년", _sw309.deadlines(_D(2027, 3, 31), "11200", "11350", contract=_D(2026, 8, 27))[2]["rule"] == "2년")
check("R312 계약일 모르면 경과조치 안내·2028 잔금은 X", any("2026-08-26까지 냈으면 취득세" in n for n in _sw309.plan(_D(2027, 3, 31), "11200", "", "11350", "", _t309).get("notes", []))
      and not any("2026-08-26" in n for n in _sw309.plan(_D(2028, 3, 31), "11200", "", "11350", "", _t309).get("notes", []))
      and "2026-08-26까지 계약" in budget.R["tax_note_2027"] and "2026-08-26까지 계약" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))

# R313 스크립트 정확성: switch 매도가 12억 넘으면 고가주택 양도세 안내(가정 문장과 모순 X)
_a313 = _sw309.plan(_D(2027, 3, 31), "11200", "", "11440", "", _t309, sell_date=_D(2027, 6, 30), sell_price=200000, sell_loan=30000)
check("R313 매도가 12억 초과: 넘는 몫 양도세·메울 돈에 안 뺐다 안내, 「12억 이하 가정」 X",
      any("12억 넘는 몫" in n and "안 뺐어요" in n for n in _a313["notes"]) and not any("12억 이하라고 가정" in x for x in _a313["assumptions"]))
_b313 = _sw309.plan(_D(2027, 3, 31), "11200", "", "11440", "", _t309, sell_date=_D(2027, 2, 1), sell_price=200000)
_c313 = _sw309.plan(_D(2027, 3, 31), "11200", "", "11440", "", _t309, sell_date=_D(2027, 6, 30), sell_price=90000)
check("R313 먼저 팔면 메울 돈 말 X·12억 이하면 안내 X", any("12억 넘는 몫" in n and "안 뺐어요" not in n for n in _b313["notes"])
      and not any("12억 넘는 몫" in n for n in _c313.get("notes", [])) and any("12억 이하라고 가정" in x for x in _c313["assumptions"]))

check("R314 집 하나 더 첫 문장 = multi_home_note(결론 요약 줄 X)", "답장 첫 문장이 곧 `multi_home_note` 첫 문장" in _sit)
# R315 결정 리포트 디자인: 결론·할 일이 비면 제목만 남지 않게, 3열 표 머리 끝 한 글자 혼자 줄 X
_s315 = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_s315["recommendation"], _s315["checklist"] = {}, []
_rp159.written_problem(_s315); _h315 = _rp159.render(_s315)
check("R315 결론·할 일 비면 「결론」·「계약 전에 할 일」 제목 X", 'eyebrow">결론' not in _h315 and "계약 전에 할 일" not in _h315 and "한눈에 비교" in _h315)
check("R315 표 머리 끝 두 글자 묶기", keep_paren("마포래미안푸르지오") == '마포래미안푸르<span class="nw">지오</span>' and keep_paren("파크뷰") == "파크뷰")
# R316 README·설치 경험: 빠른 시작 뒤 ## 제목은 전부 목차에, 지역 흐름은 「평균」「구 전체」가 아니라 지역 전체(같은 단지끼리 가운데값)
_rm316 = (_root.parent / "README.md").read_text(encoding="utf-8")
_toc316 = set(_r88.findall(r"\]\(#([^)]+)\)", _rm316.split("## 빠른 시작")[0]))
_h2_316 = [h for h in _r88.findall(r"^## (.+)$", _rm316.split("## 빠른 시작", 1)[1], _r88.M)]
_miss316 = [h for h in ["빠른 시작"] + _h2_316 if h.strip().lower().replace(" ", "-").translate(str.maketrans("", "", "().,·")) not in _toc316]
check("R316 README ## 제목 전부 목차에" + (f" (빠짐: {', '.join(_miss316)})" if _miss316 else ""), not _miss316)
check("R316 README 지역 흐름 설명이 analyze와 같음(동네 평균·구 전체 흐름 X)", "동네 평균" not in _rm316 and "구 전체 흐름" not in _rm316 and "지역 전체" in _h315)
# R317 용어·원칙: subscription 미달 안내가 말하는 기타지역·2순위·무순위가 용어 사전에 있고, 취득세 일시적 2주택 기한에 8-26 경과조치, 등기부 압류·가압류 풀이
_g317 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_sub317 = (_root / "scripts" / "subscription.py").read_text(encoding="utf-8")
check("R317 미달 안내 용어(기타지역·2순위·무순위)가 용어 사전에", all(w in _sub317 and w in _g317 for w in ("기타지역", "2순위", "무순위")) and "2025-06-10" in _g317)
_acq317 = _g317.split("**취득세**")[1].split("**주택 수")[0]
check("R317 취득세 일시적 2주택 기한에 8-26 경과조치(용어 「일시적 2주택」과 같게)", "2026-08-26까지 계약" in _acq317)
check("R317 등기부 압류·가압류 풀이", "압류·가압류:" in _g317)
check("R317 원칙 23 일시적 2주택 8-04는 양도세, 취득세는 용어로", "양도세는 2년. 취득세는 기준 날짜가 달라" in (_root / "rules" / "principles.md").read_text(encoding="utf-8"))
# R318 에러·예외: switch 빈 지역·없는 날짜·먼 날짜·지난 날짜, report 빈 경로
_swp318 = str(pathlib.Path(_sw309.__file__))
def _run318(*a, script=_swp318): return _sp258.run([sys.executable, script, *a], capture_output=True, text=True)
_e318 = _run318("--new-date", "2027-03-31", "--new-region", "", "--old-region", "노원구")
_f318 = _run318("--new-date", "2027-02-30", "--new-region", "성동구", "--old-region", "노원구")
_g318 = _run318("--new-date", "2027-03-31", "--new-region", "성동구", "--old-region", "노원구", "--sell-date", "2099-01-01")
_h318 = _run318("--new-date", "2027-03-31", "--new-region", "성동구", "--old-region", "노원구", "--old-date", "1900-01-01")
check("R318 switch 빈 지역(지방으로 짐작 X)·없는 날짜 년-월-일 예시·매도일 10년·옛날 산 날 안내",
      _e318.returncode == 1 and "--new-region이 비어 있어요" in _e318.stderr and "없는 날짜예요" in _f318.stderr and "2016-03" not in _f318.stderr
      and "10년 넘게" in _g318.stderr and "너무 옛날" in _h318.stderr)
_p318 = _sw309.plan(_D(2026, 10, 15), "11200", "", "11350", "", _t309, sell_date=_D(2026, 11, 1))
_q318 = _sw309.plan(_D(2027, 3, 31), "11200", "", "11350", "", _t309, sell_date=_D(2027, 6, 30))
check("R318 switch 지난 잔금일·매도일 안내(앞날이면 X)", any("이미 지났어요" in n for n in _p318["notes"]) and any("오늘보다 앞" in n for n in _p318["notes"])
      and not any("이미 지났어요" in n or "오늘보다 앞" in n for n in _q318.get("notes", [])))
_r318 = _run318("", "/tmp/x.html", script=str(pathlib.Path(_rp159.__file__)))
check("R318 report 빈 spec 경로 → 비어 있어요(폴더 . 안내 X)", "spec JSON 파일 경로가 비어 있어요" in _r318.stderr and "폴더" not in _r318.stderr)
_sit319 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R319 빌라 답장 환금성 첫 문장 뒤 「팔기」 글머리 반복 X", "본문에 「팔기」 글머리로 또 쓰지 않는다" in _sit319)
check("R319 억 섞인 금액 되짚기 띄어쓰기(2억 5,000만 원)", "「현금 2억 5,000만 원」" in skill)
# R320 코드 품질: 말일 계산 common.month_end 하나로(rt·switch), 일시적 2주택 2·3년 규칙 two_home_rule 하나로
import common as _cm320
check("R320 month_end 말일(윤년 2월·12월)", _cm320.month_end(2028, 2) == _D(2028, 2, 29) and _cm320.month_end(2026, 12) == _D(2026, 12, 31)
      and _cm320.month_end(2027, 2) == _D(2027, 2, 28))
check("R320 pending_months 말일+30일 그대로", _rt173.pending_months(_D(2026, 12, 13)) == ["202612", "202611"] and _rt173.pending_months(_D(2026, 12, 31)) == ["202612"])
_r320 = _sw309.two_home_rule("양도세 일시적 2주택", _D(2027, 3, 31), True, _sw309.CGT_2Y_FROM, _sw309.CGT_OLD_CONTRACT, _D(2026, 8, 1), "2년이에요", ".")
check("R320 two_home_rule 경과조치 3년 문구", _r320["rule"] == "3년" and _r320["date"] == "2030-03-31" and "2026-08-03까지 계약" in _r320["why"])
check("R320 switch plan 함수 분리(요약·안내·가정)", all(hasattr(_sw309, f) for f in ("summary_text", "plan_notes", "assumptions", "check_args")))

# R321 새 기능: 결정 리포트에 「갈아타기 기한」 칸(spec의 switch = switch.py 결과 그대로)
import copy as _cp321, report as _rp321
def _swp321(**k):
    _c = lambda r: _sw309.resolve_region(r)
    return _sw309.plan(k.pop("new"), *_c(k.pop("nr")), *_c(k.pop("or_")), _D(2026, 12, 14), **k)
_s321 = _cp321.deepcopy(_spec); _s321["switch"] = _swp321(new=_D(2027, 3, 31), nr="성동구", or_="노원구", sell_date=_D(2027, 10, 31), sell_price=140000, sell_loan=30000)
_h321 = render(_s321)
check("R321 리포트 갈아타기 칸·기한 넘김 표시", "<h2>갈아타기 기한</h2>" in _h321 and "31일 늦어요" in _h321 and "2027.09.30" in _h321 and "그동안 메울 돈" in _h321)
check("R321 switch 없으면 칸 없음", "갈아타기 기한" not in render(_spec))
_s321["switch"] = _swp321(new=_D(2027, 3, 31), nr="성동구", or_="노원구", sell_date=_D(2027, 3, 1))
_h321b = render(_s321)
check("R321 먼저 팔기 = 순서·남은 날 대신 지킴 표 X", "먼저 팔기" in _h321b and "30일 먼저 팔아요" in _h321b and "남은 날" in _h321b and "None" not in _h321b)
_s321["switch"] = _swp321(new=_D(2027, 3, 31), nr="창원시 성산구", or_="창원시 의창구", loan=False, old_date=_D(2026, 10, 1))
_h321c = render(_s321)
check("R321 기한 0개(비수도권·현금)면 표 없이 한 줄", "처분 기한은 없어요" in _h321c and 'class="dl"' not in _h321c)
check("R321 days_text", _rp321.days_text(290) == "290일 남음" and _rp321.days_text(0) == "오늘까지" and _rp321.days_text(-12) == "12일 지남")
for _bad321 in ("성동구 2027-09-30", {"deadlines": "x", "summary": "a"}, {"summary": "a"}):
    _sb321 = _cp321.deepcopy(_spec); _sb321["switch"] = _bad321
    check(f"R321 모양 틀린 switch 안내({str(_bad321)[:12]})", "switch.py 결과" in (_rp321.written_problem(_sb321) or ""))
with _tf.TemporaryDirectory() as _d321:
    _p321 = pathlib.Path(_d321) / "s.json"; _s321["switch"] = _swp321(new=_D(2027, 3, 31), nr="성동구", or_="노원구")
    _p321.write_text(_j.dumps(_s321, ensure_ascii=False), encoding="utf-8")
    _r = _run("report.py", str(_p321), str(pathlib.Path(_d321) / "o.html"))
    check("R321 report CLI switch 칸", _r.returncode == 0 and "갈아타기 기한" in (pathlib.Path(_d321) / "o.html").read_text(encoding="utf-8"))
check("R321 SKILL·README switch 칸 안내", '"switch"' in skill and '"switch"' in (_repo / "README.md").read_text(encoding="utf-8"))

# R322: SKILL.md 다듬기 - 트리거 「임장」「영끌」이 본문 경로를 가짐
_sit322 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R322 SKILL 임장 경로", "「임장 가면 뭐 봐」" in skill.split("---", 2)[2] and "## 임장(" in _sit322 and "16번" in _sit322)
check("R322 SKILL 영끌은 매수 시점", "「영끌해도 돼?」): 버틸 수 있는지" in skill and "「영끌해도 돼?」, 숫자 없이" in _sit322)
# R323: 스크립트 정확성 - 직거래뿐이면 시세 비운 이유, 면적 범위 밖 안내가 작은지 큰지
_dir323 = [_d35(i, 4000 + i * 100, "직거래") for i in (1, 4, 9)]
_pb323 = _an.price_block(_dir323, _ms35)
check("R323 직거래뿐이면 no_broker_note", _pb323["recent_median"] is None and "직거래 3건" in _pb323.get("no_broker_note", ""))
check("R323 중개거래 있으면 no_broker_note 없음", "no_broker_note" not in _pb35)
def _msg323(v):
    try: _an.parse_area(v)
    except SystemExit as e: return str(e)
    return ""
check("R323 면적 작아요·커요 구분", "너무 작아요" in _msg323("5") and "너무 커요" in _msg323("999") and "전용 약 497㎡" in _msg323("200평"))
check("R323 SKILL·README no_broker_note", "no_broker_note" in skill and "no_broker_note" in (_repo / "README.md").read_text(encoding="utf-8"))
import importlib as _il323
_rp323 = _il323.import_module("report")
_c323 = {"analysis": {"region": "강원특별자치도 정선군", "dong": "사북읍", "apt": "도사곡주공", "area_m2": 52, "price": _pb323,
         "area_note": "전용 59㎡ 거래가 없어서 가장 가까운 52㎡로 봤어요. 다른 평형은 areas를 보고 다시 골라 주세요"}, "checks": []}
try: _h323 = _rp323.candidate(_c323)
except Exception as _e323: _h323 = "ERR " + repr(_e323)
check("R323 리포트 직거래뿐 안내·3건 미만 안 겹침·areas 키 안 보임", "직거래 3건" in _h323 and "3건 미만" not in _h323 and "areas" not in _h323)
# R324: 세금 일정 노트 - 「그 밖은 3년」이 두 번 나와 경과조치와 기본 기한이 헷갈리던 것, 양도세 8-03 경과조치 빠짐
_tn = budget.R["tax_note_2027"]
check("R324 세금 노트 기본 3년·경과조치 구분", "그 밖은 3년" not in _tn and "2026-08-03까지 계약" in _tn
      and "2026-08-26까지 계약" in _tn and _tn.count("처분 기한") == 2)

# R325 스크립트 정확성: 지방 40년 넘는 만기는 DSR을 40년으로 본다는 안내(계산은 그대로)·아주 작은 금액 억 짐작 X
_a325 = ns(years=50, region="50110"); _n325 = budget.cap_term(_a325)
check("R325 지방 50년 만기 DSR 40년 안내", _a325.years == 50 and "DSR을 40년" in (_n325 or "") and "--years" not in _n325
      and budget.cap_term(ns(years=50, region="")) is not None and "30년으로" in (budget.cap_term(ns(years=50, region="11440")) or ""))
check("R325 0.0001 억 짐작 안 함", budget.unit_example("--cash", 0.0001) is None and budget.unit_example("--cash", 0.5) == "0.5억이면 5000 또는 0.5억")

# R326 대화 품질: 동네+현금만 첫 답장에 LTV 비율·실거주 유예를 미리 풀지 않음(bank 36)
check("R326 동네만이면 규제·토허 한 줄+다음 질문", "동네만이면 규제·토허 한 줄+다음 질문(LTV·실거주 유예 X)" in skill)

# R327 결정 리포트 디자인: 비교표 끊긴 단지 시세에 마지막 달만 쓰면 그달 거래 하나가 시세처럼 읽혀서, 카드와 같은 기간을 보여요
_rp327 = _il323.import_module("report")
check("R327 비교표 마지막 시세 기간", _rp327.basis_span(["2026.06", "2026.05", "2026.05"]) == "2026.05~06"
      and _rp327.basis_span(["2026.01", "2025.12"]) == "2025.12~2026.01" and _rp327.basis_span(["2026.06"]) == "2026.06"
      and _rp327.basis_span(None) == "")
_spec327 = _j.loads((_repo / "k-realestate/templates/spec_example.json").read_text(encoding="utf-8"))
check("R327 예시 리포트 파크뷰 칸 (2026.05~06 거래)", "(2026.05~06 거래)" in _rp327.price_cell(_spec327["candidates"][1]["analysis"]))

# R328 README·설치 경험: 리포트 설명이 R327 비교표 표기(거래 기간)와 맞음, 지역 수·경기 수 = sgg.json
_rd328 = (_root.parent / "README.md").read_text(encoding="utf-8")
check("R328 README 비교표 끊긴 단지 = 거래 기간", "비교표에 그 달을 붙여요" not in _rd328 and "그 시세를 낸 거래 기간" in _rd328)
import json as _js328; _sg328 = _js328.loads((_root / "data" / "sgg.json").read_text(encoding="utf-8")); _nm328 = list(_sg328.values())
_leaf328 = [n for n in _nm328 if not any(o != n and o.startswith(n + " ") for o in _nm328)]
check("R328 README 시·군·구 수·경기 수 = sgg.json", f"시·군·구 {len(_leaf328)}곳" in _rd328
      and f"시·군·구가 {sum(n.startswith('경기') for n in _leaf328)}곳인 경기" in _rd328)

# R329 용어·원칙: 전입세대확인서 용어·잔금일 확인, 주담대 만기(30년·DSR 40년)
_g329 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_c329 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R329 용어에 전입세대확인서·타임라인 잔금일 연결", "**전입세대확인서**" in _g329 and "「전입세대확인서」" in _c329.split("## 잔금·입주")[1])
check("R329 주담대 만기 30년·DSR 40년 = budget 상수", "최대 30년" in _g329 and "DSR은 40년 만기" in _g329)

# R330 에러·예외: 손으로 고친 관심 목록 한 항목만 틀리면 그 항목만(전부 지우라고 X), 숫자 단지명·목록 값 트레이스백 X, analyze 지역만
with _tf.TemporaryDirectory() as _h:
    _cf = pathlib.Path(_h) / ".config" / "k-realestate"; _cf.mkdir(parents=True)
    _ok330 = '{"area": "노원구", "apt": "래미안", "size": 84}'
    for _bad, _want in ((f'[{_ok330}, {{"area": "마포구"}}]', "2번째 항목에 빠진 게 있어요(단지 이름·전용면적)"),
                        (f'[{_ok330}, "x"]', "2번째 항목에 빠진 게 있어요(지역·단지 이름·전용면적)"),
                        ('[{"area": ["x"], "apt": "래미안", "size": 84}]', "1번째 항목의 지역 값([\"x\"])을 못 읽었어요"),
                        ('[{"area": "마포구", "apt": "래미안", "size": 84, "dong": true}]', "1번째 항목의 동 값(true)")):
        (_cf / "watch.json").write_text(_bad, encoding="utf-8")
        for _cmd in ("list", "summary"):
            _r = _run("watch.py", _cmd, home=_h)
            check(f"R330 watch.json 한 항목 틀림 {_cmd} {_bad[-30:]}", _r.returncode != 0 and _want in _r.stderr
                  and "파일을 지우고" not in _r.stderr and "Traceback" not in _r.stderr)
    (_cf / "watch.json").write_text('[{"area": "마포구", "apt": 5, "size": 84}]', encoding="utf-8")
    _r = _run("watch.py", "list", home=_h)
    check("R330 watch.json 따옴표 없는 숫자 단지명 → 글자로", _r.returncode == 0 and "1. 마포구 5 84㎡" in _r.stdout)
    _r = _run("watch.py", "add", home=_h); check("R330 watch add 사용법에 --dong", "[--dong 동]" in _r.stderr)
_r = _run("analyze.py", "마포구"); check("R330 analyze 지역만 → 단지 이름 빠짐 한 줄", _r.returncode != 0 and "단지 이름이 빠졌어요" in _r.stderr and "python3 analyze.py 마포구 래미안푸르지오 84" in _r.stderr)
_r = _run("analyze.py", "마포구", "--size", "84"); check("R330 analyze 지역+--size → 단지 이름 빠짐", _r.returncode != 0 and "단지 이름이 빠졌어요" in _r.stderr)
_r = _run("analyze.py", "--help"); check("R330 analyze --help는 사용법 그대로", _r.returncode == 0 and "사용법" in (_r.stdout + _r.stderr))

# R331 대화 품질: 동네 흐름 첫 문장 오르내림은 말로·「빠졌다며」 짐작에 먼저 답, 중위가 풀이 두 번 X(bank 35·12)
_sit331 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R331 동네 흐름 부호만 X·짐작에 먼저 답", "1년 새 +" not in _sit331 and "부호만 X" in _sit331 and "빠지지 않고 1.1% 올랐어요" in _sit331)
check("R331 중위가 풀이 한 번", "「중위가, 가운데값」처럼 같은 말을 두 번" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))

# R332 코드 품질: 파일 저장은 임시 파일에 다 쓴 뒤 바꿔 끼우기(common.write_atomic) - 쓰다 멈춰도 관심 목록·캐시·리포트 원본 그대로
with _tf.TemporaryDirectory() as _h:
    _p332 = pathlib.Path(_h) / "watch.json"; _p332.write_text("[원본]", encoding="utf-8"); _p332.chmod(0o600)
    _ow332 = pathlib.Path.write_text
    def _boom332(self, *a, **k):
        if self.name.endswith(".tmp"): _ow332(self, "반쯤", encoding="utf-8"); raise OSError(28, "No space left on device")
        return _ow332(self, *a, **k)
    pathlib.Path.write_text = _boom332
    try:
        try: _cm.write_atomic(_p332, "[새것]"); _e332 = None
        except OSError as _e: _e332 = _e
        _cm.save_cache(pathlib.Path(_h) / "c.json", "{}")   # 캐시는 못 써도 조용히 넘어간다
    finally: pathlib.Path.write_text = _ow332
    check("R332 쓰다 멈추면 원본 그대로·임시 파일 X", _e332 is not None and _p332.read_text(encoding="utf-8") == "[원본]"
          and not list(pathlib.Path(_h).glob(".*.tmp")) and not (pathlib.Path(_h) / "c.json").exists())
    _cm.write_atomic(_p332, "[새것]")
    check("R332 바꿔 끼운 뒤 내용·권한 600 유지", _p332.read_text(encoding="utf-8") == "[새것]" and (_p332.stat().st_mode & 0o777) == 0o600
          and not list(pathlib.Path(_h).glob(".*.tmp")))
    _cm.write_atomic(pathlib.Path(_h) / "새폴더" / "r.html", "x")
    check("R332 없는 폴더도 만들어 저장", (pathlib.Path(_h) / "새폴더" / "r.html").read_text(encoding="utf-8") == "x")
_src332 = {f: (_scripts / f).read_text(encoding="utf-8") for f in ("watch.py", "report.py", "common.py")}
check("R332 저장 세 곳이 write_atomic 하나로", all("write_atomic(" in t for t in _src332.values())
      and ".write_text(" not in _src332["watch.py"] and "write_text(page" not in _src332["report.py"])

# R333 새 기능: watch summary --json(같은 숫자를 칸으로) → 결정 리포트 spec "watch" = 「감시 중인 단지」 표
_d333 = _wt.summary_data(_it45, _rows45, {"jeonse_median": 52000, "n": 4, "ratio_pct": 56.5, "basis_note": "x",
                                         "trend": {"from_months": "2026.01~2026.03", "from": 50000, "to_months": "2026.10~2026.12", "to": 52000, "change_pct": 4.0}}, 2)
check("R333 summary_data = summary_line 숫자", _d333["price"] == 93000 and _d333["peak"] == 100000 and _d333["from_peak_pct"] == -7.0
      and _d333["last_date"] == "2026.06.09" and _d333["last_prices"] == [94000] and _d333["trades_24m"] == 6 and _d333["direct_24m"] == 1
      and _d333["price_basis"] == "2026.04~06" and _d333["line"].startswith("2. 마포구 래미안 84㎡") and "9.30억" in _d333["line"]
      and _d333["jeonse"]["mixed_renewals"] and _d333["jeonse"]["trend"]["change_pct"] == 4.0)
_n333 = _wt.summary_data(_it45, [_mk45("202606", 1, 9000, "직거래")], None, 1)
check("R333 중개거래 없으면 no_broker·직거래 수", _n333.get("no_broker") and _n333["direct_24m"] == 1 and "price" not in _n333)
check("R333 basis_span 해 넘김", _wt.basis_span(["2025.12", "2026.01"]) == "2025.12~2026.01" and _wt.basis_span(["2026.05"]) == "2026.05")
import copy as _cp333
_s333 = _cp333.deepcopy(_spec)
_s333["watch"] = {"date": "2026-12-14", "note": "시세는 중개거래만", "items": [_d333, _n333, {"num": 3, "label": "강남구 없는단지 84㎡", "error": "단지를 찾지 못했어요"}]}
_h333 = render(_s333)
check("R333 리포트 감시 단지 표", "<h2>감시 중인 단지" in _h333 and "9억 3,000만" in _h333 and "-7.0%" in _h333 and "56.5%" in _h333
      and "새 전세 +4.0% · 갱신 섞임" in _h333 and "직거래 1건만 있음" in _h333 and "단지를 찾지 못했어요" in _h333
      and "2026.12.14 기준" in _h333 and "None" not in _h333 and "시세는 중개거래만" in _h333)
check("R333 watch 없거나 비면 칸 없음", "감시 중인 단지" not in _html and "감시 중인 단지" not in render({**_spec, "watch": {"items": []}}))
for _bad333 in ("래미안", [{"label": "a"}], {"items": [{"price": 1}]}, {"error": "감시 중인 단지가 없어요"}):
    _sb333 = _cp333.deepcopy(_spec); _sb333["watch"] = _bad333
    check(f"R333 모양 틀린 watch 안내({str(_bad333)[:10]})", "summary --json" in (_rp321.written_problem(_sb333) or ""))
with _tf.TemporaryDirectory() as _h:
    _r = _run("watch.py", "summary", "--json", home=_h); check("R333 summary --json 옵션 받음(빈 목록 안내)", "감시 중인 단지가 없어요" in _r.stderr and "옵션이 없어요" not in _r.stderr)
    _r = _run("watch.py", "add", "마포구", "래미안", "84", "--json", home=_h); check("R333 --json은 summary에만", "summary 명령에서 써요" in _r.stderr)
    _r = _run("watch.py", "--help", home=_h); check("R333 사용법에 --json", "summary [번호|단지명] [--json]" in _r.stdout)
check("R333 문서에 summary --json·spec watch", all("summary --json" in t for t in (
    (_repo / "README.md").read_text(encoding="utf-8"), (_root / "SKILL.md").read_text(encoding="utf-8"), (_root / "rules" / "situations.md").read_text(encoding="utf-8")))
    and "감시 중인 단지" in (_repo / "README.md").read_text(encoding="utf-8"))

# R334: SKILL.md 다듬기 - 상황 트리거·situations 참조 이름·리포트 spec 키 표기
_d334 = re.search(r"^description: (.*)$", skill, re.M).group(1)
_sit334 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
_heads334 = [l for l in _sit334.splitlines() if l.startswith("## ") or l.startswith("- **")]
_refs334 = set(re.findall(r"situations 「([^」]+)」", skill)) | {"집 있는데 하나 더", "가계약이 깨짐", "청약 가점", "청약 당첨 뒤", "임장"}
check("R334 트리거 전세 만기", "전세 만기" in _d334 and len(_d334) <= 1024)
check("R334 SKILL이 부르는 situations 이름 존재", all(any(r in h for h in _heads334) for r in _refs334))
check("R334 리포트 spec 키 표기 통일", '`"analysis"`·`"budget"`·`"switch"`·`"watch"`(`watch.py summary --json`)' in skill)

# R335: 스크립트 정확성 - 끝자리까지 같은 보증금이 3번 넘게 나오는 공공임대(장기전세) 묶음을 전세 시세에서 뺀다
def _j335(dep, ct="신규", pre="", ym="202611", area="59.98"):
    return {"aptNm": "가", "umdNm": "갑동", "excluUseAr": area, "deposit": f"{dep:,}", "monthlyRent": "0", "contractType": ct,
            "preDeposit": pre, "ym": ym, "dealYear": ym[:4], "dealMonth": str(int(ym[4:])), "dealDay": "5"}
_ms335 = [f"2026{m:02d}" for m in range(12, 0, -1)]
_rows335 = [_j335(95940) for _ in range(5)] + [_j335(130000), _j335(140000), _j335(135000)]
_jb335 = _an.jeonse_block(_rows335, {"가"}, 59, 365000, _ms335, "갑동")
check("R335 공공임대 묶음 빼고 전세 중위", _jb335["jeonse_median"] == 135000 and _jb335["n"] == 3 and _jb335["public_excluded"] == 5
      and "9억 5,940만" in _jb335["public_note"] and "공공임대" in _jb335["public_note"])
_mk335 = [_j335(99750, "갱신", "95,000") for _ in range(4)] + [_j335(73368, "갱신", "69,875") for _ in range(3)] + [_j335(85020), _j335(85020)]
check("R335 시장 5% 갱신·2건뿐인 금액은 그대로, 끝자리 갱신 재계약은 묶음", _an.bulk_deposits(_mk335) == {73368}
      and _an.bulk_deposits([_j335(130000) for _ in range(5)]) == set())
check("R335 새 전세 흐름도 묶음 뺌", [r["deposit"] for r in _an.fresh_jeonse(_rows335, {"가"}, 59, "갑동")] == ["130,000", "140,000", "135,000"])
check("R335 watch 한 줄에 뺀 건수", "공공임대로 보이는 같은 금액 5건 뺌" in _wt.jeonse_text(_jb335))

# R336→R468: 2025-12-31 개정(2026-01-01 시행)으로 「3개월 안 입주」「3개월 안 추가 취득」 추징이 빠지고, 산 날(세 낀 집은 남은 계약 1년 이내면 만료일)부터 3년 안 매각·증여·임대만 남음
_r468_docs = [budget.RELIEF_STAY_NOTE, budget.R["acq_relief_note"], _gt, skill, _readme,
              (_root / "rules" / "situations.md").read_text(encoding="utf-8")]
check("R468 옛 추징 조건(3개월 안 입주·추가 취득) 남은 곳 없음",
      not any(s in d for d in _r468_docs for s in ("3개월 안에 들어가", "3개월 안에 입주", "3개월 안 입주·", "집을 하나 더 사거나", "추가로 사거나(상속")))
check("R468 세 낀 집은 남은 계약 1년 이내만 만료일부터 3년", "1년 이내" in budget.RELIEF_STAY_NOTE and "1년 이내" in budget.R["acq_relief_note"]
      and "1년 이내" in _gt and "2026-01-01 시행" in budget.R["acq_relief_note"])

# R337: 물은 평형이 고른 단지에 없으면 이름이 비슷한 다른 단지 중 그 평형이 있는 곳을 알려 준다(수성 '힐스테이트 59')
def _t337(name, area, n): return [{"aptNm": name, "excluUseAr": str(area), "umdNm": "황금동"} for _ in range(n)]
_tr337 = _t337("힐스테이트황금엘포레", 84.9, 5) + _t337("힐스테이트황금엘포레", 75.5, 2) + _t337("힐스테이트황금동", 59.9, 3) + _t337("힐스테이트범어", 62.0, 6)
_cd337 = [("힐스테이트황금엘포레", 7), ("힐스테이트황금동", 3), ("힐스테이트범어", 6)]
check("R337 다른 단지 같은 평형: 정확한 평형 먼저(건수 적어도)", _an.other_with_area(_tr337, _cd337, ["힐스테이트황금엘포레"], 59) == ("힐스테이트황금동", 59, 3))
check("R337 다른 단지 없음·평형 안 물음 → None", _an.other_with_area(_tr337, _cd337, ["힐스테이트황금엘포레"], 114) is None
      and _an.other_with_area(_tr337, _cd337, ["힐스테이트황금엘포레"], None) is None
      and _an.other_with_area(_tr337, [("힐스테이트황금엘포레", 7)], ["힐스테이트황금엘포레"], 59) is None)

check("R338 한쪽이 동네뿐이면 평형 차이 줄은 다음 답장", "두 단지가 한 표에 놓이는 다음 답장에서" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))
check("R338 단지 첫 답장 토허 줄에 실거주 유예 X", "토허(유예·특이 거래 X)" in skill)

# R339: 결정 리포트 - 판단 배지 색 값 정리, 최고가 0%는 「최고가 수준」(감시 표와 같게), 빠르게 오른 단지의 시세 거래를 특이로 X
import report as _rp339
check("R339 배지 색: good·caution·비추천 → ok·warn·bad", [_rp339.norm_tone(t) for t in ("good", "Caution", "비추천", "ok")] == ["ok", "warn", "bad", "ok"])
check("R339 배지 색 비면 판단 말로 짐작", [_rp339.norm_tone("", v) for v in ("관심 유지", "지켜보기", "비추천", "보류", "글쎄")] == ["ok", "warn", "bad", "warn", ""])
check("R339 최고가 대비 -0.5% 안은 최고가 수준", _rp339.peak_gap(0.0) == "최고가 수준" and _rp339.peak_gap(-0.4) == "최고가 수준" and _rp339.peak_gap(-2.3) == "-2.3%" and _rp339.peak_gap(None) == "-")
_sp339 = _j.loads((_root / "templates" / "spec_example.json").read_text(encoding="utf-8"))
_sp339["candidates"][0]["verdict_tone"] = "good"; _sp339["candidates"][0]["analysis"]["price"]["from_peak_pct"] = 0.0
_h339 = render(_sp339)
check("R339 리포트: good 배지가 초록(ok)·카드와 비교표 둘 다 최고가 수준", 'class="verdict ok"' in _h339 and _h339.count("최고가 수준") == 2 and "0.0%" not in _h339)
_ms339 = _rt.months_back(12)
def _d339(i, amt, day=10):
    y, m = int(_ms339[i][:4]), int(_ms339[i][4:])
    return {"dealYear": y, "dealMonth": m, "dealDay": day, "dealAmount": f"{amt:,}", "ym": _ms339[i], "floor": 5, "dealingGbn": "중개거래", "excluUseAr": "84.9"}
_rows339 = [_d339(0, 114000), _d339(0, 109100, 5), _d339(1, 117000), _d339(1, 102500, 3), _d339(3, 109500)] + [_d339(4, 91000 + 500 * k, k + 1) for k in range(6)]
_pb339 = _an.price_block(_rows339, _ms339)
check("R339 빠르게 오른 단지: 시세 근처 최근 거래는 특이 X(6개월 중위만 보면 특이)", not any(d.get("unusual") for d in _pb339["last_deals"][:4]))
check("R339 시세와도 6개월 중위와도 먼 거래는 여전히 특이", _an.price_block(_rows339 + [_d339(0, 60000, 20)], _ms339)["last_deals"][0].get("unusual") is True)

# R340 README·설치: doctor가 내는 키 안내 첫 말도 README 「막히면」 표에서 찾을 수 있게
_rd340 = (_root.parent / "README.md").read_text(encoding="utf-8")
_dc340 = (_root / "scripts" / "doctor.py").read_text(encoding="utf-8")
_ph340 = ["인증키 파일이 없어요", "키 파일이 비어 있어요", "키가 너무 짧아요"]
check("R340 doctor 키 안내 첫 말이 doctor에 그대로 있음", all(x in _dc340 for x in _ph340))
check("R340 README 막히면 표에 doctor 키 안내", all(f"`{x}" in _rd340 for x in _ph340))

# R341 용어·원칙: 역전세 용어(67개)·인지세 비과세 조항·전입 6개월 예시 날짜
_g341 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R341 역전세 용어·계약 타임라인 연결", "**역전세**" in _g341 and "「역전세」" in (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8"))
check("R341 인지세 1억 이하 비과세는 제6조", "제6조 제5호" in _g341 and "7월 15일까지" in _g341)

# R342 에러·예외: summary --json 도중 인터넷 끊김 → 못 본 단지도 하나씩 error(리포트 표에서 빠지지 않게), 빈 목록 remove 안내
with _tf.TemporaryDirectory() as _h:
    (pathlib.Path(_h) / ".config" / "k-realestate").mkdir(parents=True)
    (pathlib.Path(_h) / ".config" / "k-realestate" / "watch.json").write_text(
        _j.dumps([{"area": "마포구", "apt": "가", "size": 84}, {"area": "송파구", "apt": "나", "size": 59}], ensure_ascii=False))
    def _down342(*a, **k): raise SystemExit(_NET)
    _oc, _oh, _oa = _rtm.collect, _os2.environ.get("HOME"), sys.argv
    _rtm.collect, _os2.environ["HOME"], sys.argv = _down342, _h, ["watch.py", "summary", "--json"]
    _o, _code = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(_o): runpy.run_path(str(_scripts / "watch.py"), run_name="__main__")
    except SystemExit as e: _code = e.code
    finally: _rtm.collect, _os2.environ["HOME"], sys.argv = _oc, _oh, _oa
    _w342 = _j.loads(_o.getvalue())["items"]
    check("R342 summary --json 끊김 → 두 단지 다 error·[중단] 없음·종료코드 1",
          _code == 1 and [x["num"] for x in _w342] == [1, 2] and all(x["error"] == _NET for x in _w342) and "[중단]" not in _o.getvalue())
with _tf.TemporaryDirectory() as _h:
    _r = _run("watch.py", "remove", "래미안", home=_h); _r2 = _run("watch.py", "remove", "1", home=_h)
    check("R342 빈 목록 remove → 뺄 단지 없음 안내", all("뺄 단지도 없어요" in x.stderr and "Traceback" not in x.stderr for x in (_r, _r2)))

# R343 기준금리 풀이가 「기준 금리」 반복이 아니라 대출 금리와의 관계로
check("R343 기준금리 풀이 같은 말 반복 X", "한국은행이 정하는 기준 금리)" not in _sit139 and "대출 금리가 대체로 이걸 따라 움직여요" in _sit139)

# R344 코드 품질: summary_line·summary_data가 summary_facts 하나를 같이 쓴다(숫자가 따로 놀지 않게), 시·도 예시 시 이름 하나로
_f344 = _wt.summary_facts(_it45, _rows45)
_d344 = _wt.summary_data(_it45, _rows45)
check("R344 summary_facts = summary_data 숫자", _d344["price"] == _f344["ref"] and _d344["peak"] == _f344["peak"]
      and _d344["from_peak_pct"] == round(_f344["gap"], 1) and _wt.summary_line(_it45, _rows45, facts=_f344) == _d344["line"] == _s45)
check("R344 summary_facts 중개거래 없으면 brk만", _wt.summary_facts(_it45, [_mk45("202606", 1, 9000, "직거래")]) == {"trade_size": None, "brk": []})
check("R344 last_day_deals 같은 날 3건까지", len(_wt.last_day_deals([_mk45("202606", 9, 1)] * 5)) == 3)
_h344 = [("1", "경기도 수원시 장안구"), ("2", "경기도 수원시 권선구"), ("3", "경기도 성남시 분당구"), ("4", "경기도 가평군")]
check("R344 province_city_examples 시·군 이름 겹치지 않게", _rt.province_city_examples(_h344, 3) == ["수원", "성남", "가평"])

# R345 갈아타기 예시 spec(갈아타기 기한 칸·감시 중인 단지 표)
_sw345 = _j.loads((_root / "templates" / "spec_switch_example.json").read_text(encoding="utf-8"))
with _tf.TemporaryDirectory() as _d345:
    _r = _run("report.py", str(_root / "templates" / "spec_switch_example.json"), str(pathlib.Path(_d345) / "s.html"), home=_d345)
    _h345 = (pathlib.Path(_d345) / "s.html").read_text(encoding="utf-8") if _r.returncode == 0 else ""
check("R345 갈아타기 예시 spec → 기한 칸·감시 표·후보 카드", all(x in _h345 for x in ('<section class="switch">', '<section class="watch">', "대림e-편한세상", "한화꿈에그린", "나중에 팔기")))
_r = _run("switch.py", "--new-date", "2027-04-30", "--new-region", "성동구", "--old-region", "노원구", "--sell-date", "2027-06-30", "--old-date", "2019-05-20", "--sell-price", "94000", "--sell-loan", "30000", "--today", "2026-12-14")
check("R345 예시 switch = switch.py 지금 결과(규칙 바뀌면 예시도 다시)", _r.returncode == 0 and _j.loads(_r.stdout) == _sw345["switch"])
check("R345 예시 토허 안내 = loan_rules", _sw345["budget"]["land_permit"] == budget.R["land_permit_note"])
check("R345 예시 숫자 맞물림(매도가·감시 시세·예산 가격·후보 시세)", _sw345["budget"]["sale"]["sell_price"] == _sw345["watch"]["items"][1]["price"] and _sw345["budget"]["price"] == _sw345["candidates"][0]["analysis"]["price"]["recent_median"] == _sw345["watch"]["items"][0]["price"])
check("R345 README·situations에 갈아타기 예시 안내", "spec_switch_example.json" in _readme and "spec_switch_example.json" in (_root / "rules" / "situations.md").read_text(encoding="utf-8"))

# R346: SKILL.md 다듬기 - 단지 하나의 고점 질문도 72개월, 구 흐름 basis는 「구 전체(모든 평형)」까지(묶음 수 풀이 X)
_s346 = skill.split("3. **단지 진단**")[1].split("4. **근처 청약**")[0]
check("R346 단지 고점 질문은 --months 72", "고점 질문은 `--months 72`" in _s346 and "peak_when" in _s346)
check("R346 region_trend는 구 전체(모든 평형)·묶음 수 X", "「○○구 전체(모든 평형)」" in _s346 and "묶음 수 X" in _s346)

# R347: 최근 6개월 거래가 없어 옛 거래로 시세를 잡으면 그 거래를 1년 전 값에도 쓰지 않는다(헬리오시티 150㎡ yoy 0.0%)
_ms347 = _rt.months_back(24)
def _d347(i, amt):
    y, m = int(_ms347[i][:4]), int(_ms347[i][4:])
    return {"dealYear": y, "dealMonth": m, "dealDay": 9, "dealAmount": f"{amt:,}", "ym": _ms347[i], "floor": 29, "dealingGbn": "중개거래", "excluUseAr": "150.9"}
_p347 = _an.price_block([_d347(10, 450000)], _ms347)
check("R347 옛 거래 한 건이 시세면 yoy 비움", _p347["recent_median"] == 450000 and _p347["yoy_pct"] is None and _p347["year_ago_median"] is None)
_p347b = _an.price_block([_d347(10, 450000), _d347(12, 400000)], _ms347)
check("R347 옛 시세 거래 빼고 남은 1년 전 거래로 비교", _p347b["recent_median"] == 425000 and _p347b["yoy_pct"] is None)
_p347c = _an.price_block([_d347(1, 500000), _d347(11, 400000)], _ms347)
check("R347 평소엔 1년 전 대비 그대로", _p347c["year_ago_median"] == 400000 and _p347c["yoy_pct"] == 25.0)

# R347: 중개거래 1건뿐이면 최고가 비교를 비운다(시세와 최고가가 같은 거래) - watch 한 줄·--json·리포트 감시 표·analyze
_one347 = [_mk45("202602", 9, 450000)]
_l347 = _wt.summary_line(_it45, _one347); _w347 = _wt.summary_data(_it45, _one347, None, 1)
check("R347 watch 1건이면 「최고가 수준」 대신 비교 없음", "거래가 1건뿐이라 최고가 비교 없음" in _l347 and "최고가 수준" not in _l347
      and _w347["from_peak_pct"] is None and _w347["peak"] == 450000)
check("R347 watch 2건부터는 최고가 대비 그대로", _wt.summary_data(_it45, _one347 + [_mk45("202601", 9, 500000)])["from_peak_pct"] == -5.0)
_wr347 = _rp93.watch_row(_w347)
check("R347 리포트 감시 표 1건 행은 비교 없음·행 태그 짝", "비교 없음" in _wr347 and "거래 1건뿐" in _wr347 and _wr347.startswith("<tr>")
      and _rp93.watch_row(_wt.summary_data(_it45, _rows45)).startswith("<tr>"))
check("R347 analyze 중개 1건이면 from_peak_pct 비움", _an.price_block([_d347(10, 450000)], _ms347)["from_peak_pct"] is None
      and _an.price_block([_d347(1, 450000), _d347(3, 500000)], _ms347)["from_peak_pct"] == -5.0)

# R348: 1주택자 수도권·규제지역 전세대출 이자 DSR 반영(10·15 대책, 2025-10-29 시행)이 규칙·용어·상황에 같이
_st348 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R348 전세대출 이자 DSR 규칙·용어·상황 일치", all("2025-10-29" in t and "이자가 DSR" in t for t in (budget.R["jeonse_loan_note"], _gt, _st348))
      and "한 번도 그 집에 안 산" not in _gt and any("NISX20251015_0003362810" in u for u in budget.R["sources"]))

# R349: 지역·단지·면적을 따옴표 하나로 묶어 넣어도(analyze "송파구 헬리오시티 84") 나눠 읽는다(전엔 「단지 이름이 빠졌어요」에 엉뚱한 예시)
_rg = _an.regroup_lumped
check("R349 한 덩어리 → 지역·단지·면적", _rg(["송파구 헬리오시티 84"]) == ["송파구", "헬리오시티", "84"]
      and _rg(["창원 의창 유니시티 34평"]) == ["창원 의창", "유니시티", "34평"] and _rg(["송파구 헬리오시티"]) == ["송파구", "헬리오시티"])
check("R349 제대로 넣은 인자는 그대로", _rg(["마포구", "래미안", "84"]) == ["마포구", "래미안", "84"] and _rg(["마포구", "래미안"]) == ["마포구", "래미안"]
      and _rg(["마포구", "래미안", "abc"]) == ["마포구", "래미안", "abc"] and _rg(["마포구"]) == ["마포구"])
check("R349 따옴표 없이 띄어 씀·이름 끝 숫자", _rg(["창원", "의창", "유니시티"]) == ["창원 의창", "유니시티"]
      and _rg(["마포구 래미안 2단지"]) == ["마포구", "래미안 2단지"] and _an.is_size_word("84A") and _an.is_size_word("국평") and not _an.is_size_word("2단지"))
_r = _run("analyze.py", "송파구", "--months", "abc")
check("R349 지역만 넣으면 여전히 빠진 칸 안내", _r.returncode != 0 and "Traceback" not in _r.stderr)

# R350 대화 품질: 「포기할까」 첫 문장 앞 공감 한 줄 X·경매 권리분석 「직접 챙겨야」 X
_sit350 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R350 포기할까 공감 한 줄 X", "공감 한 줄도 두지 않는다" in _sit350.split("## 매수 시점")[1].split("\n## ")[0])
check("R350 경매 혼자 하라는 말 X", "직접 챙겨야 해요" in _sit350.split("**경매**")[1].split("\n- **")[0])

# R351 결정 리포트 디자인: 모바일 감시 표 카드(칸 겹침 X)·예시 spec 금액은 리포트 표기(6.2억 X, 손계산 차이 X)
_css351 = (_root / "templates" / "report.css").read_text(encoding="utf-8")
_m351 = [b for b in _css351.split("@media (max-width:560px)") if ".wt thead{display:none}" in b]
check("R351 모바일 감시 표는 카드(머리줄 숨김·칸 이름 붙임)", bool(_m351) and 'content:"최고가 대비"' in _m351[0]
      and ".wt small.nw{white-space:normal}" in _m351[0] and ".wt tr.miss td:nth-child(2)::before{content:none}" in _m351[0])
_ex351 = "".join((_root / "templates" / f).read_text(encoding="utf-8") for f in ("spec_example.json", "spec_switch_example.json"))
check("R351 예시 spec 금액 소수점 억 X", not re.search(r"\d\.\d억", _ex351) and "4.8억" not in _ex351)

# R352 README·설치: smoke 시간 표기가 실제(스크립트 200번 실행, 바쁠 때 2분)와 맞게, 「30초 안」 X
_rd352 = open("README.md", encoding="utf-8").read()
check("R352 smoke 시간 30초 X", "30초 안" not in _rd352 and "키 없이 1~2분" in _rd352 and "30초" not in open(__file__, encoding="utf-8").read().splitlines()[0])

# R354 에러·예외: 오류 응답은 캐시에 남기지 않고(60일 박힘 X), 청약 이상한 응답은 한 줄, 경쟁률만 막혀도 공고는 보여 준다
import rt as _rt354, subscription as _sb354
_g354, _cd354 = _cm._get, _cm.CACHE_DIR
_bad354 = '{"response":{"header":{"resultCode":"99","resultMsg":"SERVICE ERROR"}}}'
_ok354 = '{"response":{"header":{"resultCode":"000"},"body":{"items":{"item":[{"aptNm":"A"}]},"totalCount":1}}}'
with _tf.TemporaryDirectory() as _h:
    _cm.CACHE_DIR = pathlib.Path(_h)
    try:
        _cm._get = lambda u, p, retries=3: _bad354
        try: _rt354.fetch("trade", "11440", "202001"); _e354 = ""
        except SystemExit as e: _e354 = str(e)
        _cm._get = lambda u, p, retries=3: _ok354
        check("R354 실거래 오류 응답 캐시 X", "SERVICE ERROR" in _e354 and _rt354.fetch("trade", "11440", "202001") == [{"aptNm": "A"}])
        _msgs = []
        for _b in ('[1,2]', '{"data":null}', '{"code":-500,"msg":"Server Error"}'):
            _cm._get = lambda u, p, retries=3, b=_b: b
            try: _sb354._all(_sb354.DETAIL, {"x": _b}, 0.5); _msgs.append("")
            except SystemExit as e: _msgs.append(str(e))
        check("R354 청약 이상한 응답 → 한 줄", all("청약홈이 분양 자료 대신 오류" in m for m in _msgs) and "Server Error" in _msgs[2])
        _cm._get = lambda u, p, retries=3: '{"data":[{"x":1}],"matchCount":"abc"}'
        check("R354 matchCount 못 읽어도 멈춤 X", _sb354._all(_sb354.DETAIL, {"y": 1}, 0.5) == [{"x": 1}])
        def _net354(u, p, retries=3): raise _cm.Unreachable("공공데이터포털에 접속하지 못했어요")
        _cm._get = _net354
        _ns354 = [{"no": "1", "rank1": "2026-01-10"}, {"no": "2", "rank1": "2026-01-05"}]
        with contextlib.redirect_stderr(io.StringIO()): _sb354.attach_all(_ns354, "2026-12-14")
        check("R354 경쟁률만 막혀도 공고 유지", all(n["competition_rank1"] == {} for n in _ns354) and "접속하지 못했어요" in _ns354[0]["competition_note"]
              and "위 공고와 같은 이유" in _ns354[1]["competition_note"])
    finally: _cm._get, _cm.CACHE_DIR = _g354, _cd354
_r = _run("find.py", ""); check("R354 빈 값 → 빈 예시 X", "(예: --areas )" not in _r.stderr and "빠졌어요" in _r.stderr)
# R355 대화 품질: 가계약 깨짐 「합의로 보일 말」 예시를 깬 쪽(집주인·나)에 맞게 하나만
_brk355 = (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("**가계약이 깨짐**")[1].split("\n- **")[0]
check("R355 가계약 깨짐 합의 말 예시 양쪽", "돌려받고 끝낼게요" in _brk355 and "가계약금은 포기할게요" in _brk355 and "그 쪽 하나만" in _brk355)
# R356 코드 품질: 응답 검사는 call_json 한 곳에서만(fetch·_all이 같은 검사를 두 번 하지 않게), 지역 코드 파일은 write_atomic으로
_g356, _cd356, _rte356, _ode356 = _cm._get, _cm.CACHE_DIR, _rt354.rt_error, _sb354.odcloud_error
_n356 = []
with _tf.TemporaryDirectory() as _h:
    _cm.CACHE_DIR = pathlib.Path(_h)
    try:
        _rt354.rt_error = lambda j: (_n356.append("rt"), _rte356(j))[1]
        _sb354.odcloud_error = lambda u, j: (_n356.append("sb"), _ode356(u, j))[1]
        _cm._get = lambda u, p, retries=3: _ok354
        _f356 = _rt354.fetch("trade", "11440", "202002")
        _cm._get = lambda u, p, retries=3: '{"data":[{"x":1}],"matchCount":1}'
        _s356 = _sb354._all(_sb354.DETAIL, {"z": 1}, 0.5)
        check("R356 응답 검사 한 번씩", _f356 == [{"aptNm": "A"}] and _s356 == [{"x": 1}] and _n356 == ["rt", "sb"])
    finally: _cm._get, _cm.CACHE_DIR, _rt354.rt_error, _sb354.odcloud_error = _g356, _cd356, _rte356, _ode356
_bs356 = (_root / "scripts" / "build_sgg.py").read_text(encoding="utf-8")
check("R356 지역 코드 파일 write_atomic", "write_atomic(DATA_DIR / \"sgg.json\"" in _bs356 and ".write_text(" not in _bs356)
# R357 새 기능: watch summary --jeonse-months(12~36) → 새 전세 흐름 기간, JSON jeonse_months, 리포트 「새 전세 3년 +○%」
check("R357 summary 안내 기간", "새 전세 흐름 = 3년 중" in _wt.summary_note(36) and "1년 중" in _wt.summary_note() and "18개월 중" in _wt.summary_note(18))
_s357 = _cp333.deepcopy(_s333); _s357["watch"]["jeonse_months"] = 36
check("R357 리포트 새 전세 기간", "새 전세 3년 +4.0%" in render(_s357) and "새 전세 +4.0%" in _h333 and "새 전세 1년" not in _h333)
with _tf.TemporaryDirectory() as _h:
    for _a357, _ok357 in ((["--jeonse-months", "36"], "감시 중인 단지가 없어요"), (["--jeonse-months", "5"], "12~36 사이"),
                          (["--jeonse-months"], "12~36 사이"), (["--jeonse-months 40"], "12~36 사이"), (["--json", "--jeonse-months", "24"], "감시 중인 단지가 없어요")):
        _r = _run("watch.py", "summary", *_a357, home=_h)
        check(f"R357 summary {' '.join(_a357)}", _ok357 in _r.stderr and "옵션이 없어요" not in _r.stderr and "Traceback" not in _r.stderr)
    _r = _run("watch.py", "add", "마포구", "래미안", "84", "--jeonse-months", "24", home=_h); check("R357 --jeonse-months는 summary에만", "summary 명령에서 써요" in _r.stderr)
    _r = _run("watch.py", "--help", home=_h); check("R357 사용법에 --jeonse-months", "--jeonse-months 36" in _r.stdout)
_jw357 = _wt.jeonse_of.__code__.co_varnames[:5]
check("R357 jeonse_of 기간 인자", _jw357[4] == "jm")
check("R357 문서에 summary --jeonse-months", all("summary --jeonse-months 36" in t for t in (
    (_repo / "README.md").read_text(encoding="utf-8"), (_root / "rules" / "situations.md").read_text(encoding="utf-8")))
    and "situations 「관심 단지 감시」" in (_root / "SKILL.md").read_text(encoding="utf-8"))   # SKILL은 17.4KB 한도라 situations로 넘김
# R358 SKILL.md 다듬기(페르소나 58): 갈아타기 보증금은 질문 한 문장 안 괄호로, 날짜만 낸 답장엔 면책 줄 X
_sit358 = (_root / "rules" / "situations.md").read_text(encoding="utf-8")
check("R358 갈아타기 보증금 질문 하나로", "남은 대출(세입자가 있으면 보증금까지)은 얼마예요?" in _sit358)
check("R358 날짜만 낸 답장 면책 X", "날짜·세율만 낸 답장" in _sit358)
# R359 스크립트 정확성: '대치은마'·'대치동은마'·'여의도시범'처럼 동 이름을 붙인 단지명 → 그 동의 '은마'·'시범', 다른 동 같은 이름은 X
_mc359 = [{"aptNm": "은마", "umdNm": "대치동"}, {"aptNm": "은마", "umdNm": "대치동"}, {"aptNm": "시범", "umdNm": "여의도동"},
          {"aptNm": "시범", "umdNm": "대치동"}, {"aptNm": "롯데캐슬파크", "umdNm": "성수동2가"}, {"aptNm": "아파트", "umdNm": "대치동"}]
check("R359 대치은마", _rt.match_complex(_mc359, "대치은마") == [("은마", 2)])
check("R359 대치동은마", _rt.match_complex(_mc359, "대치동은마") == [("은마", 2)])
check("R359 여의도시범", _rt.match_complex(_mc359, "여의도시범") == [("시범", 2)])
check("R359 성수동2가 → 성수", _rt.match_complex(_mc359, "성수롯데캐슬") == [("롯데캐슬파크", 1)])
check("R359 동 이름 뒤가 '아파트'·한 글자면 X", _rt.dong_prefixed_hits(_mc359, "대치아파트", lambda q: [("아파트", 1)]) == []
      and all(k == 0 for _, k in _rt.match_complex(_mc359, "대치은")))
check("R359 동 붙인 이름은 그 동으로(같은 이름 다른 동 X)", _rt.prefixed_dong(_mc359, "여의도시범") == "여의도동"
      and _rt.prefixed_dong(_mc359, "대치은마아파트") == "대치동" and _rt.prefixed_dong(_mc359, "은마") is None and _rt.prefixed_dong(_mc359, "없는이름") is None)
check("R359 watch도 동 붙인 이름이면 그 동 저장", "or prefixed_dong(rows, item[\"apt\"]): item[\"dong\"] = dong" in (_root / "scripts" / "watch.py").read_text(encoding="utf-8"))
check("R359 나눠 읽기 조사(76으로·84로)", "ro(fixed[2] if len(fixed) > 2 else fixed[1])" in (_root / "scripts" / "analyze.py").read_text(encoding="utf-8"))
# R360 대출·세금 규칙 최신성: 위험가중치 상향 대상은 내부등급법 은행 16곳(5대·지방·국책, 한국경제 2026-12-10) - 「은행만」처럼 일부 은행 얘기로 읽히지 않게
check("R360 위험가중치 대상 은행 16곳", "16곳" in budget.R["bank_capital_note"] and "16곳" in _g132 and _rw276 and "16곳" in _rw276
      and "5대 은행" in _rw276 and "은행만 대상" not in _rw276 and any("hankyung.com/article/2026121026261" in u for u in budget.R["sources"]))
# R361 스크립트 정확성: 씨티/시티·케슬/캐슬·펠리스/팰리스 섞어 써도 같은 단지('헬리오씨티'가 못 찾음으로 끝나던 것)
check("R361 씨티=시티·케슬=캐슬·펠리스=팰리스", _rt.name_key("헬리오씨티") == _rt.name_key("헬리오시티")
      and _rt.name_key("롯데케슬") == _rt.name_key("롯데캐슬") and _rt.name_key("래미안대치펠리스") == _rt.name_key("래미안대치팰리스"))
_mc361 = [{"aptNm": "헬리오시티", "umdNm": "가락동"}, {"aptNm": "씨티극동1", "umdNm": "송파동"}]
check("R361 오타 이름으로 단지 찾기", [n for n, _ in _rt.match_complex(_mc361, "헬리오씨티")] == ["헬리오시티"]
      and [n for n, _ in _rt.match_complex(_mc361, "씨티극동")] == ["씨티극동1"])
# R362 대화 품질: 영끌 첫 문장에 소득 되짚기를 「~이면,」으로 붙이던 것·LTV 집값은 매매가와 KB시세 중 낮은 쪽
_tm362 = (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("## 매수 시점")[1].split("\n## ")[0]
check("R362 영끌 첫 문장·되짚기 따로", "영끌해도 되는지는 시점보다" in _tm362 and "첫 문장에 붙이지 않는다" in _tm362 and "갚을 만한 금액은 아니에요" in _tm362)
_ltv362 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8").split("**LTV (주택담보인정비율)**")[1].split("\n\n")[0]
check("R362 LTV 집값=매매가·KB시세 중 낮은 쪽", "중 낮은 쪽" in _ltv362 and "내가 산 값이 아니라" not in _ltv362)
# R363 리포트 디자인: 거래량 칸 신고 끝난 비교에 건수(「6건·직전 7건」 옆 「+60%」만 X), 제목 낱말 안 줄바꿈 X(84㎡·대림e-편한세상)
import report as _rp363
_vs363 = _rp363.vol_sub({"last6m": 6, "prev6m": 7, "settled": {"months": "2026.05~2026.10", "last6m": 8, "prev6m": 5, "change_pct": 60.0}})
check("R363 신고 끝난 비교에 두 구간 건수", "신고 끝난 5~10월 8건" in _vs363 and "그 전 6개월 5건</span> <span class=\"nw\">대비 +60.0%</span>" in _vs363 and "직전보다" not in _vs363)
_t363 = _rp363.title_html("노원 한화꿈에그린에서 성동 대림e-편한세상으로, 84㎡ 갈아타기")
check("R363 제목 낱말 묶음", '<span class="nw">84㎡</span>' in _t363 and '<span class="nw">대림e-편한세상으로,</span>' in _t363
      and '<span class="nw">' not in _rp363.title_html("가" * 13) and "&lt;" in _rp363.title_html("<b>"))
check("R363 제목 묶음 CSS", "h1 .nw{white-space:nowrap}" in (_root / "templates" / "report.css").read_text(encoding="utf-8"))
# R364 README·설치: 배지·비교표 기준월·지역 수가 loan_rules·sgg.json과 따로 놀지 않게, 빈 감시 목록 안내는 그대로 칠 수 있는 예시, 빠른 시작에 여는 법
_rd364 = open("README.md", encoding="utf-8").read()
_asof364 = budget.R["as_of"]
check("R364 배지 대출 기준일 = loan_rules as_of", "대출_기준-" + _asof364.replace("-", "--") + "-" in _rd364)
check("R364 비교표 규제 기준월 = as_of 연월", f"{_asof364[:7]} 대출 규제" in _rd364)
_sgg364 = _j.load(open("k-realestate/data/sgg.json", encoding="utf-8"))
_par364 = {c for c in _sgg364 if c[4] == "0" and any(o != c and o[:4] == c[:4] and o[4] != "0" and _sgg364[o].startswith(_sgg364[c]) for o in _sgg364)}
check("R364 README 시·군·구 수 = sgg.json(구 있는 시는 구로)", f"시·군·구 {len(_sgg364) - len(_par364)}곳" in _rd364)
import watch as _w364
check("R364 빈 감시 목록 안내는 예시 명령 그대로", _w364.EMPTY_MSG.endswith("예: python3 watch.py add 마포구 마포래미안푸르지오 84") and "<전용㎡> 로" not in _w364.EMPTY_MSG + _w364.REMOVE_EMPTY_MSG)
check("R364 빠른 시작 여는 법·직접 할 일", "`claude`를 쳐서 Claude Code를 연 뒤" in _rd364 and "직접 해야 하는 건 인증키 받기뿐이에요" in _rd364)
# R365 용어·원칙: 하자담보책임 용어(6개월·제582조)·타임라인 연결, 공동명의 비거주 2027년분 12억
_g365 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_ct365 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
check("R365 하자담보책임 용어", "**하자담보책임" in _g365 and "제582조" in _g365 and "6개월" in _g365.split("**하자담보책임")[1].split("\n\n")[0])
check("R365 타임라인 하자 연결", _ct365.count("「하자담보책임」") >= 2)
check("R365 공동명의 비거주 12억", "둘이 합쳐 12억" in _g365.split("**부부 공동명의**")[1].split("\n\n")[0])
# R366 에러·예외: 인증서 확인 실패(맥 python.org 파이썬)는 「인터넷 확인」이 아니라 인증서 안내·재시도 없이, 금리 「연 4.5%」, 점수 「90년5월」, 설정 폴더 자리에 파일
import rates as _rt366, common as _cm366, ssl as _ssl366, urllib.error as _ue366, urllib.request as _ur366, argparse as _ap366, score as _sc366, tempfile as _tf366
def _cert366(*a, **k): raise _ue366.URLError(_ssl366.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"))
_sl366, _uo366, _env366, _naps366 = _cm366.time.sleep, _ur366.urlopen, _cm366.os.environ.get("DATA_GO_KR_KEY"), []
_cm366.time.sleep, _ur366.urlopen, _cm366.os.environ["DATA_GO_KR_KEY"] = (lambda s: _naps366.append(s)), _cert366, "x" * 60
try: _cm366._get("https://apis.data.go.kr/x/RTMSDataSvcAptTradeDev", {}); _e366 = ""
except _cm366.Unreachable as e: _e366 = str(e)
_rp366 = _rt366.urllib.request.urlopen
try:
    _rt366.urllib.request.urlopen = _cert366
    with _tf366.TemporaryDirectory() as _td366:
        try: _rt366._daily(pathlib.Path(_td366) / "r.json", lambda j: True, lambda: _rt366.latest(*_rt366.SERIES["mortgage"])); _re366 = ""
        except _rt366.RatesError as e: _re366 = str(e)
finally:
    _cm366.time.sleep, _ur366.urlopen, _rt366.urllib.request.urlopen = _sl366, _uo366, _rp366
    if _env366 is None: _cm366.os.environ.pop("DATA_GO_KR_KEY", None)
    else: _cm366.os.environ["DATA_GO_KR_KEY"] = _env366
check("R366 인증서 실패는 인증서 안내·재시도 X", "Install Certificates.command" in _e366 and "인터넷 연결을 확인" not in _e366 and not _naps366)
check("R366 한국은행도 인증서 안내", _re366.startswith("한국은행 보안 인증서") and "Install Certificates" in _re366)
check("R366 doctor 인증서면 나머지 API 멈춤", '"인증서" in err' in (_root / "scripts" / "doctor.py").read_text(encoding="utf-8"))
check("R366 금리 연·프로", all(_cm366.num(v) == 4.5 for v in ("연4.5", "연 4.5%", "4.5프로", "4.5퍼센트", "4.5%")))
check("R366 두 자리 연도 년월", _sc366.day("90년5월") == _sc366.datetime.date(1990, 5, 1) and _sc366.day("16년 3월") == _sc366.datetime.date(2016, 3, 1))
with _tf366.TemporaryDirectory() as _td366:
    _f366 = pathlib.Path(_td366) / "k-realestate"; _f366.write_text("KEY")
    try: _cm366.read_key_file(_f366 / "data_go_kr.key"); _k366 = ""
    except SystemExit as e: _k366 = str(e)
    import watch as _w366
    try: _w366._write(_f366 / "watch.json", "[]", "관심 단지 목록"); _ww366 = ""
    except SystemExit as e: _ww366 = str(e)
check("R366 키 폴더 자리에 파일", "폴더가 아니라 파일이에요" in _k366 and "data_go_kr.key" in _k366)
check("R366 감시 저장 폴더 자리에 파일", "같은 이름의 파일이 있어요" in _ww366 and "File exists" not in _ww366)
# R368 코드 품질: 캐시 읽기 한 곳(read_json)·광주 통합시 판정 한 곳·--amount 무한대·NaN 판정
import common as _cm368, subscription as _sb368, rates as _rt368, tempfile as _tf368
with _tf368.TemporaryDirectory() as _td368:
    _p368 = pathlib.Path(_td368)
    (_p368 / "ok.json").write_text('{"a": 1}', encoding="utf-8"); (_p368 / "bad.json").write_text("{깨짐", encoding="utf-8")
    check("R368 read_json 정상·깨짐·없음", _cm368.read_json(_p368 / "ok.json") == {"a": 1} and _cm368.read_json(_p368 / "bad.json") is None
          and _cm368.read_json(_p368 / "none.json") is None)
    check("R368 rates 캐시도 read_json", _rt368._read_cache(_p368 / "bad.json", lambda j: True) is None and _rt368._read_cache(_p368 / "ok.json", lambda j: True) == {"a": 1})
check("R368 옛 광주 구 판정", _sb368.short_province("전남광주통합특별시 북구 용두동") == "광주" and _sb368.short_province("전남광주통합특별시 광양시") == "전남"
      and "광주광역시" in _sb368.addr_parts("전남광주통합특별시 광산구 신창동") and "전라남도" in _sb368.addr_parts("전남광주통합특별시 순천시")
      and _sb368.short_province("세종특별자치시 반곡동") == "세종" and _sb368.short_province("경기도 성남시") == "경기")
_am368 = []
for _v368 in ("inf", "nan", "abc", "0", "30만"):
    try: _am368.append(_rt368.parse_amount(_v368))
    except SystemExit as e: _am368.append(str(e))
check("R368 --amount 판정", all("못 읽었어요" in str(x) for x in _am368[:3]) and "0보다 큰" in _am368[3] and _am368[4] == 300000)
import budget as _bg368, switch as _sw368
check("R368 매도 대출 문구 한 곳", _sw368.SELL_LOAN_ALONE is _bg368.SELL_LOAN_ALONE and '"--sell-loan은' not in (_root / "scripts" / "switch.py").read_text(encoding="utf-8"))
# R371 스크립트 정확성: 모든 주택형이 몇 세대뿐이면 「공급이 많은 주택형 경쟁률로 보세요」라고 하지 않는다(제주 삼도이동 1지구)
_cnt371 = ({"49A": 9, "59A": 13}, {"49A": 2, "59A": 5})
_n371 = _sb368.small_supply_note([], _cnt371)
_m371 = _sb368.small_supply_note([], ({"49A": 9, "84A": 300}, {"49A": 2, "84A": 120}))
check("R371 전부 소형 공급 안내", "49A 2세대, 59A 5세대로 주택형마다" in _n371 and "공급이 많은" not in _n371
      and "공급이 많은 주택형" in _m371 and "84A" not in _m371)
# R372 대출·세금 최신성: 인구감소지역 2026-10-07 재지정 89→92곳(금정·동두천·통영 추가)
_bsrc372 = (_root / "scripts" / "budget.py").read_text(encoding="utf-8")
check("R372 인구감소지역 92곳 반영", "92곳" in budget.R["acq_relief_note"] and "92곳" in _gt and "92곳" in _bsrc372
      and "89곳" not in _bsrc372 and "89곳→92곳" in budget.R["acq_relief_note"])
check("R372 동두천·통영 300만 안내", all("300만" in budget.report(ns(cash=20000, income=6000, region=c, first=True, price=30000)).get("acq_relief_note", "") for c in ("41250", "48220")))
# R373 스크립트 정확성: 여러 지역 중 한 곳만 예산 범위 단지가 없으면 말없이 빠지지 않고 가장 가까운 단지를 알린다(분당,수지 12억)
_hg373 = [[("41135", "경기도 성남시 분당구")], [("41465", "경기도 용인시 수지구")]]
_pa373 = [[{"apt": "판교A", "median": 136000}, {"apt": "판교B", "median": 140000}], [{"apt": "수지A", "median": 110000}]]
_g373 = _fd.out_of_range_notice(_hg373, _pa373, _pa373, 120000, 0.75, None) or ""
_c373 = _fd.out_of_range_notice(_hg373, [[{"apt": "싼곳", "median": 50000}], _pa373[1]], [[{"apt": "싼곳", "median": 50000}], _pa373[1]], 120000, 0.75, None) or ""
_s373 = _fd.out_of_range_notice(_hg373, _pa373, [[], _pa373[1]], 120000, 0.75, 2016) or ""
check("R373 find 예산 범위 밖 지역 알림", "분당구는 예산 안 단지가 없어요(가장 가까운 판교A 13억 6,000만원, 예산보다 13% 비싸요)" in _g373
      and "수지구" not in _g373 and "가장 비싼 싼곳" in _c373 and "--min-ratio" in _c373 and "2016년 이후 준공 단지가 없어요" in _s373
      and _fd.out_of_range_notice(_hg373, [[], _pa373[1]], [[], _pa373[1]], 120000, 0.75, None) is None)
# R374 대화 품질: 전세가율 「좋아 나빠?」에 없으면 줄·관점별 답·기준선 두 개만(60~70% 구간 지어내기 X)
_jr374 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8").split("**전세가율**")[1].split("\n\n")[0]
check("R374 전세가율 용어 없으면·기준선", "- 없으면:" in _jr374 and "40% 이하·80% 넘음 둘만" in _jr374 and "같은 동네 단지와 견준다" in _jr374)
# R375 결정 리포트 디자인: 「+60.0%」만 혼자 줄 X·안내 줄 마침표 섞임 X·결론 금액 「6억 / 3,483만」 갈라짐 X
_n375 = _rp363.note_lines(["두 채예요. 메워야 해요", "기준은 (대출 받은 날이에요)", "확인하세요"])
check("R375 안내 줄마다 마침표 맞춤", "해요.</span>" in _n375 and "날이에요)." in _n375 and "확인하세요.</span>" in _n375
      and _rp363.note_lines("한 문장이면 그대로예요") == "한 문장이면 그대로예요")
_m375 = _rp363.money_nw("그동안 6억 3,483만을 메워요. 4억에 막혀 14억 5,512만원 중")
check("R375 결론 금액 묶음", '<span class="nw">6억 3,483만</span>을' in _m375 and '<span class="nw">4억</span>' in _m375
      and '<span class="nw">14억 5,512만원</span>' in _m375)
_h375 = _rp363.render(_j.loads((_root / "templates" / "spec_switch_example.json").read_text(encoding="utf-8")))
check("R375 갈아타기 예시 렌더", '<span class="nw">6억 3,483만</span>을 메울' in _h375 and '<span class="nw">- 중개보수</span>' in _h375 and "끝내야\u00a0해요.</span>" in _h375)
# R376 README·설치 경험: 지우기는 단계마다 따로 복사, doctor 성공 예시와 스크립트 출력 분리, 윈도우 ZIP 업데이트, rm -rf 설명, 윈도우 PATH·diff 없을 때
_rd376 = (_root.parent / "README.md").read_text(encoding="utf-8")
_del376 = _rd376.split("### 지우기")[1].split("## 직접 실행하기")[0]
_blocks376 = _re.findall(r"```bash\n(.*?)```", _del376, _re.S)
check("R376 지우기는 블록마다 rm 한 줄", len(_blocks376) == 3 and all(b.count("rm -rf") == 1 for b in _blocks376))
_doc376 = [b for b in _re.split(r"^```[a-z]*$", _rd376, flags=_re.M)[1::2] if "다 됐어요. Claude Code를 새로" in b]
check("R376 doctor 성공 예시에 JSON 안 섞임", len(_doc376) == 1 and "{" not in _doc376[0])
_up376 = _rd376.split("### 업데이트")[1].split("### 지우기")[0]
check("R376 윈도우 ZIP 업데이트 블록", "Invoke-WebRequest" in _up376 and "Remove-Item -Recurse -Force \"$HOME\\.claude\\skills\\k-realestate\"" in _up376)
check("R376 rm -rf 설명에 ZIP 원본·윈도우 PATH·diff 없을 때", "ZIP으로 받을 때(git이 없거나 예전에 ZIP으로 받아 둔 경우) 홈 폴더에 받아 둔 옛 원본" in _rd376 and "PowerShell을 닫았다 다시 열어" in _rd376
      and "`diff`·`ls -ld`를 못 쓸 때도" in _rd376 and "`diff`·`ls -ld`를 못 쓸 때도" in (_root / "rules" / "setup.md").read_text(encoding="utf-8"))

# R377 용어·원칙: 다운계약 용어(70개, 제28조 10%)·자금조달 토허 증빙(2026-02-10)·원칙 표 전세가율 기준선 glossary와 맞춤
_g377 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_ct377 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_pr377 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
_dn377 = _g377.split("**다운계약 / 업계약")[1].split("\n\n")[0] if "**다운계약 / 업계약" in _g377 else ""
check("R377 다운계약 용어", "제28조 제3항" in _dn377 and "10% 이하" in _dn377 and "「다운계약 / 업계약」" in _ct377)
check("R377 용어 수 README와 맞음", sum(1 for l in _g377.splitlines() if l.startswith("**")) == _gl and f"용어 사전 {_gl}개" in (_root.parent / "README.md").read_text(encoding="utf-8"))
check("R377 자금조달 토허 증빙", "2026-02-10" in _g377.split("**자금조달계획서**")[1].split("\n\n")[0] and "토지거래허가구역 허가 거래는 증빙" in _ct377)
check("R377 원칙 표 전세가율 60~70 기준선 X", "| 전세가율 60~70% 이상 |" not in _pr377 and "| 전세가율 40% 이하 / 80% 넘음 |" in _pr377)

# R378 에러·예외: 지역·단지·면적 순서 뒤바뀜 안내(analyze·watch add), watch 한글·다른 영어 명령 짐작, 다른 명령 옵션 안내, 키 없음 첫 안내
import analyze as _an378, watch as _wt378, common as _cm378
def _msg378(f, *a):
    try: f(*a); return ""
    except SystemExit as e: return str(e)
check("R378 순서 뒤바뀜 analyze", "예: python3 analyze.py 마포구 마포래미안푸르지오 84" in _msg378(_an378.main, ["마포래미안푸르지오", "마포구", "84"])
      and "예: python3 analyze.py 마포구 래미안 84" in _msg378(_an378.main, ["84", "마포구", "래미안"])
      and "예: python3 analyze.py 마포구 래미안 84" in _msg378(_an378.main, ["마포구", "84", "래미안"]))
check("R378 바른 순서·오타 지역은 그대로", _an378.order_mixup(["마포구", "래미안", "84"], "analyze.py") == ""
      and _an378.order_mixup(["마퍼구", "래미안", "84"], "analyze.py") == "" and _an378.order_mixup(["아현동", "래미안", "84"], "analyze.py") == ""
      and _an378.order_mixup(["창원 의창", "유니시티", "84"], "analyze.py") == "")
check("R378 순서 뒤바뀜 watch add", "python3 watch.py add 마포구 마포래미안푸르지오 84" in _msg378(_wt378.cmd_add, [], ["마포래미안푸르지오", "마포구", "84"]))
check("R378 watch 한글 명령 짐작", "혹시 remove인가요? 명령은 영어로 넣어 주세요. 예: python3 watch.py remove 1" in _msg378(_wt378.main, ["삭제", "1"])
      and "혹시 remove인가요?" in _msg378(_wt378.main, ["delete", "1"])
      and "python3 watch.py add 마포구 래미안 84" in _msg378(_wt378.main, ["추가", "마포구", "래미안", "84"]))
check("R378 watch 다른 명령 옵션", _msg378(_wt378.main, ["--json"]) == "--json 옵션은 summary 명령에서 써요. 예: python3 watch.py summary --json"
      and "add·remove 명령에서 써요" in _msg378(_wt378.main, ["list", "--dong", "아현동"])
      and "remove 명령에서 써요" in _msg378(_wt378.main, ["add", "마포구", "래미안", "84", "--area", "마포구"])
      and "watch.py에는 --옵션이 없어요: --days" in _msg378(_wt378.main, ["--days", "3"]))
_old378 = (_cm378.KEY_FILE, _cm378.os.environ.pop("DATA_GO_KR_KEY", None)); _cm378.KEY_FILE = pathlib.Path("/nonexistent/k378/key")
check("R378 키 없음 첫 안내", "필수 API 4개 활용신청" in _msg378(_cm378.service_key) and "doctor.py" in _msg378(_cm378.service_key))
_cm378.KEY_FILE = _old378[0]
if _old378[1] is not None: _cm378.os.environ["DATA_GO_KR_KEY"] = _old378[1]

# R379: 두 단지 비교 - 첫 줄에 한쪽 손 X, 줄임말 X·합산 이름, 다른 구 전세가율 차이를 장점으로 X
_sit379 = (_root / "rules" / "situations.md").read_text(encoding="utf-8").split("## 두 단지 비교")[1].split("\n## ")[0]
check("R379 두 단지 비교 한쪽 손 X(situations·SKILL)", "한쪽 손을 들지 않는다" in _sit379 and "한쪽 손 X" in skill)
check("R379 두 단지 비교 줄임말 X·합산 이름", "줄임말" in _sit379 and "included_names" in _sit379)
check("R379 두 단지 비교 전세가율 기준선", "40% 이하·80% 넘음" in _sit379 and "40% 이하·80% 넘음 둘만" in (_root / "rules" / "glossary.md").read_text(encoding="utf-8"))

# R380: 코드 품질 - 일반 이름이면 옆 구 훑기(구마다 API 12번) 안 함, 옆 구 안내 한 곳(본 개월 수), summary 시세 한 번만
_an380 = _an
check("R380 옆 구 안내 개월 수", _an380.sibling_gu_text({"region": "전북특별자치도 전주시 덕진구", "apt": "에코시티더샵", "n": 3, "months": 6})
      == ("전주시", "덕진구", "같은 전주시의 덕진구에 '에코시티더샵' 거래가 있어요(최근 6개월 3건)"))
_o380 = (_an380.locate_complex, _an380.collect, _an380.sale_rows, _an380.sibling_gu_hit)
_calls380 = []
_an380.locate_complex = lambda a, b, probe_months=12: ("52111", "전북특별자치도 전주시 완산구")
_an380.collect = lambda k, c, n: [{"aptNm": "효자현대", "umdNm": "효자동"}]
_an380.sale_rows = lambda rows: rows
_an380.sibling_gu_hit = lambda *a, **k: _calls380.append(a) or {"region": "전북특별자치도 전주시 덕진구", "region_code": "52113", "apt": "에코시티더샵", "n": 3, "months": a[3]}
try:
    _g380 = _an380.analyze("완산구", "아파트")
    _s380 = _an380.analyze("완산구", "에코시티", months=6)
finally: _an380.locate_complex, _an380.collect, _an380.sale_rows, _an380.sibling_gu_hit = _o380
check("R380 일반 이름이면 옆 구 안 훑음", len(_calls380) == 1 and "elsewhere" not in _g380)
check("R380 --months 6이면 옆 구 안내도 6개월", "(최근 6개월 3건)" in _s380.get("hint", ""))
_wt380 = _wt164
_cnt380 = []
_of380 = _wt380.summary_facts
_wt380.summary_facts = lambda *a: _cnt380.append(1) or _of380(*a)
_oc380 = (_wt380.complex_pick, _wt380.jeonse_of)
_wt380.complex_pick = lambda it: ("11440", [], [], [], [])
_wt380.jeonse_of = lambda *a: None
try:
    with contextlib.redirect_stdout(io.StringIO()): _wt380.cmd_summary([{"area": "마포구", "apt": "래미안", "size": 84}], as_json=True)
finally: _wt380.summary_facts, (_wt380.complex_pick, _wt380.jeonse_of) = _of380, _oc380
check("R380 summary 시세 한 번만 계산", _cnt380 == [1])

import subprocess
# R382: SKILL.md 다듬기 - 「중구」「서구」만 쓰면 인천 옛 구도 보기에(수도권 규칙이 달라 지방으로 몰래 계산하지 않게)
from rt import resolve_sgg as _rs382, AmbiguousRegion as _AR382
def _names382(q):
    try: _rs382(q); return []
    except _AR382 as e: return e.names
_n382 = _names382("중구")
check("R382 「중구」 보기에 인천 제물포구·영종구", "인천광역시 제물포구" in _n382 and "인천광역시 영종구" in _n382 and "서울특별시 중구" in _n382)
check("R382 「서구」 보기에 서해구·검단구, 「남구」는 그대로", "인천광역시 검단구" in _names382("서구") and not any("인천" in n for n in _names382("남구")))
_e382 = subprocess.run([sys.executable, str(_root / "scripts" / "budget.py"), "--cash", "20000", "--income", "8000", "--region", "서구"], capture_output=True, text=True)
check("R382 budget 「서구」는 지방 규칙으로 몰래 계산 X", '"candidates"' in _e382.stdout and "서해구·검단구로 바뀌었어요" in _e382.stdout)
check("R382 SKILL 트리거 「살고 싶어」·regions 인천 옛 구", "살고 싶어" in _desc and "인천 옛 구" in (_root / "rules" / "regions.md").read_text(encoding="utf-8"))

# R383: 스크립트 정확성 - 「9억5천5백만」 금액, 6개월 안 거래가 없을 때 해가 다른 거래를 섞은 시세
from common import man as _man383
check("R383 금액 「9억5천5백만」「2억3천5백」「5천5백만원」", (_man383("9억5천5백만"), _man383("2억3천5백"), _man383("5천5백만원"), _man383("3억 5천 5백"), _man383("9억5")) == (95500, 23500, 5500, 35500, 95000))
import analyze as _an383, datetime
def _d383(y, m, price): return {"dealYear": str(y), "dealMonth": str(m), "dealDay": "10", "ym": f"{y}{m:02d}", "dealAmount": f"{price:,}", "dealingGbn": "중개거래"}
_b383 = [_d383(2024, 11, 390000), _d383(2025, 11, 570000)]
_p383 = _an383.price_block(_b383, _an383.months_back(36, datetime.date(2026, 12, 14)))
check("R383 6개월 안 거래 없으면 마지막 거래 둘레로만 시세(1년 전 거래 안 섞음)", _p383["recent_median"] == 570000 and _p383["recent_basis"] == ["2025.11"] and _p383["from_peak_pct"] == 0.0)
_q383 = _an383.recent_price([_d383(2025, 3, 100000), _d383(2025, 5, 110000), _d383(2025, 8, 120000)], _an383.months_back(36, datetime.date(2026, 12, 14)))
check("R383 마지막 거래부터 6개월 안이면 같이 묶음", _q383[0] == 110000 and len(_q383[1]) == 3)

# R384: 대출·세금 규칙 최신성 - README 규칙표 취득세 줄이 코드 상수와 맞는지, 토허 연장 상태가 세 곳에서 같은지
_row384 = next(l for l in _readme.splitlines() if l.startswith("| 취득세(1주택)"))
check("R384 README 취득세 줄 = 코드(농특 0.2%·교육세 10%·감면 200만·12억)",
      f"농어촌특별세 집값의 {budget.AGRI_RATE * 100:g}%" in _row384 and "취득세의 10%" in _row384
      and f"{budget.R['acq_tax_first_home_relief_cap']}만 원까지" in _row384 and f"{budget.R['acq_tax_first_home_relief_price_max'] // 10000}억 이하" in _row384)
_gl384 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
check("R384 토허 연장 「확정 발표 전·1년 연장 가닥 보도」 loan_rules·glossary·README 같은 상태",
      "확정 발표 전" in budget.R["land_permit_note"] and "확정 발표되지 않았고" in _gl384 and "확정 전" in _readme
      and all("가닥" in t for t in (budget.R["land_permit_note"], _gl384, _readme)))

# R385: 스크립트 정확성 - 긴 이름 속 한 글자 오타('힐스테이드')·시·도 이름 오타('인청'), 한 글자만 겹치는 짧은 이름 짐작 X, 같은 시 옆 구 오타 짐작
_mc385 = [{"aptNm": "힐스테이트청주센트럴2차", "umdNm": "복대동"}, {"aptNm": "센트럴힐데스하임", "umdNm": "용암동"}, {"aptNm": "나래", "umdNm": "봉명동"}]
check("R385 힐스테이드 → 힐스테이트청주센트럴2차(긴 이름 속 오타)", _rt.match_complex(_mc385, "힐스테이드") == [("힐스테이트청주센트럴2차", 0)]
      and _rt.typo_names(_mc385, "힐스테이드") == ["힐스테이트청주센트럴2차"])
check("R385 래미안에 「나래」(한 글자만 겹침) 짐작 X", _rt.match_complex(_mc385, "래미안") == [] and _rt.typo_names(_mc385, "아파트") == [])
check("R385 시·도 이름 오타 짐작", _rt.suggest_sgg("인청") == ["인천광역시"] and _rt.suggest_sgg("대젼") == ["대전광역시"]
      and _rt.suggest_sgg("강낭구")[0] == "서울특별시 강남구")
_o385 = (_an.collect, _an.load_sgg)
try:
    _an.load_sgg = lambda: {"43111": "충청북도 청주시 상당구", "43113": "충청북도 청주시 흥덕구", "11680": "서울특별시 강남구"}
    _an.collect = lambda kind, c, m: _mc385[:1] if c == "43113" else _mc385[1:]
    _s385 = _an.sibling_gu_hit("43111", "충청북도 청주시 상당구", "힐스테이드", typo=True)
    _t385 = _an.sibling_gu_text(_s385) if _s385 else ("", "", "")
    check("R385 같은 시 옆 구 오타 짐작(typo=True일 때만)", _s385 and _s385["typo"] == ["힐스테이트청주센트럴2차"] and _s385["n"] == 0
          and "흥덕구에 비슷한 이름 '힐스테이트청주센트럴2차'가 있어요" in _t385[2]
          and _an.sibling_gu_hit("43111", "충청북도 청주시 상당구", "힐스테이드") is None)
finally: _an.collect, _an.load_sgg = _o385

# R386 대화 품질: 「동탄 실거래 확인을 끝내고 답장을 정리했어요」 첫 줄 작업 알림, 동네 흐름 예시가 실제 숫자(동탄 32.9%)라 옮겨 쓸 위험
check("R386 작업 알림 「확인을 끝내고」 금지", "「확인을 끝내고 정리했어요」" in skill)
check("R386 동네 흐름 예시 숫자 자리표시", "32.9%" not in _sit307 and "예시 숫자를 옮겨 쓰지 않는다" in _sit307)

# R387 리포트 디자인: 좁은 화면에서 원칙·할 일 끝 낱말(「크다」)만 혼자 줄 X, 거래량 칸 「그 전 6개월 / 5건보다」로 갈림 X
_css387 = (pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "templates" / "report.css").read_text(encoding="utf-8")
check("R387 본문 text-wrap:pretty", "overflow-wrap:anywhere;text-wrap:pretty" in _css387.split("body{", 1)[1].split("}", 1)[0])
check("R387 거래량 칸 「6개월 N건」 한 덩어리", '<span class="nw">그 전 6개월 5건</span>' in _vs363 and "5건보다" not in _vs363)

# R388 README·설치: PowerShell 명령은 $HOME 전체 경로(Claude Code는 명령마다 처음 폴더로 돌아감), 윈도우 파이썬은 64-bit 설치본(맨 위 install manager는 PATH 체크칸 없음),
# 파이썬 설치 뒤 새 대화에서 설치 요청 다시, 윈도우 curl.exe, 「아니」면 안 바꿨다고 알림
_rd388 = (_root.parent / "README.md").read_text(encoding="utf-8"); _su388 = (_root / "rules" / "setup.md").read_text(encoding="utf-8")
_ps388 = "\n".join(b.split("```")[0] for b in _rd388.split("```powershell")[1:])
check("R388 PowerShell 블록은 cd ~ 없이 $HOME 전체 경로", _ps388.count("```") == 0 and "cd ~" not in _ps388 and "Set-Location ~" not in _ps388
      and all(l.count("$HOME") >= 1 for l in _ps388.splitlines() if l.strip() and not l.startswith("Rename-Item k"))
      and "cd ~;" not in _su388 and 'Copy-Item -Recurse "$HOME\\k-realestate-skill\\k-realestate"' in _su388)
check("R388 윈도우 파이썬 64-bit 설치본·install manager 아님", _rd388.count("https://www.python.org/downloads/windows/") == 2 and _rd388.count("「Windows installer (64-bit)」") == 2
      and _rd388.count("「Python install manager」") == 2)
check("R388 파이썬 설치 뒤 설치 요청 다시·curl.exe·안 바꿨다고 알림", "「이거 설치해 줘」를 한 번 더 보내야" in _rd388 and "`curl.exe -fsSL …`" in _rd388
      and "「새 버전으로 바꾸지 않았어요」" in _rd388)
# R389 용어·원칙: 매도인/매수인·소유권 이전 등기(60일·과태료) 용어(72개)·깡통전세 예시·거주 기간 11.5년
_g389 = (_root / "rules" / "glossary.md").read_text(encoding="utf-8")
_t389 = (_root / "rules" / "contract_timeline.md").read_text(encoding="utf-8")
_p389 = (_root / "rules" / "principles.md").read_text(encoding="utf-8")
check("R389 매도인/매수인 용어", "**매도인 / 매수인 (파는 사람 / 사는 사람)**" in _g389)
check("R389 소유권 이전 등기 60일·과태료·법 조문", "**소유권 이전 등기 (등기)**" in _g389 and "부동산등기 특별조치법 제2조·제11조" in _g389 and "「소유권 이전 등기」" in _t389 and "넘기면 과태료" in _t389)
check("R389 타임라인이 가리키는 용어가 glossary에 다 있음", all(f"**{n}" in _g389 for n in _re.findall(r"`glossary.md` 「([^」]+)」", _t389)))
check("R389 깡통전세 예시 합이 집값을 넘음", "1억 2,000만 원이 있고 전세보증금이 4억이면, 합쳐 5억 2,000만 원" in _g389)
check("R389 거주 기간 11.5년과 본문 맞춤", "약 11년" not in _p389 and "11년 반쯤" in _p389 and "약 11.5년" in _p389)

# R464 코드 품질: watch add 인자 정리 add_item 분리(인터넷 없이)·rt.py 실행부 main/peek·리포트 예산 칸 껍데기 한 곳
import watch as _w464, rt as _rt464, report as _rp464
_it464, _raw464 = _w464.add_item(["마포구 마포래미안푸르지오 34평"], " 101동 ")
check("R464 add_item 따옴표 하나·동 정리", _it464 == {"area": "마포구", "apt": "마포래미안푸르지오", "size": _w464.parse_area("34평"), "dong": "101동"} and _raw464 == "34평")
try: _w464.add_item(["마포구", "래미안"]); _m464 = ""
except SystemExit as e: _m464 = str(e)
check("R464 add_item 면적 빠짐 한 줄", _m464.startswith("전용면적(㎡)이 빠졌어요"))
check("R464 rt.py main·peek 함수", callable(_rt464.main) and callable(_rt464.peek) and "사용법" in _rt464.USAGE)
_b464 = {"max_price": 50000, "rate_pct": 4.2, "rate_source": "기본값"}
_h464a, _h464b = _rp464.budget_block(_b464), _rp464.budget_block({**_b464, "price": 45000, "loan_limit": 20000, "limits": {"LTV": 20000}})
check("R464 예산 칸 껍데기 한 번씩", all(h.count('<section class="budget"><h2>우리 예산</h2>') == 1 and h.endswith("</section>") for h in (_h464a, _h464b))
      and "nums one" in _h464a and "nums one" not in _h464b)

# R465 새 기능: report.py --pdf(같은 이름 A4 PDF, 크롬·엣지 headless). 가짜 브라우저로 인터넷 없이
_d465 = pathlib.Path(_tf.mkdtemp())
_fake465 = _d465 / "fakebrowser"
_fake465.write_text("#!" + sys.executable + "\nimport sys,pathlib\na=sys.argv[1:]\n"
                    "o=[x.split('=',1)[1] for x in a if x.startswith('--print-to-pdf=')][0]\n"
                    "pathlib.Path(o).write_bytes(b'%PDF-1.4 ' + ' '.join(a).encode())\n", encoding="utf-8")
_fake465.chmod(0o755)
_rep465 = str(_root / "scripts" / "report.py"); _spec465 = str(_root / "templates" / "spec_example.json")
_env465 = {**_os.environ, "K_REALESTATE_BROWSER": str(_fake465)}
_r465 = _sp.run([sys.executable, _rep465, _spec465, str(_d465 / "리포트.html"), "--pdf"], capture_output=True, text=True, env=_env465)
_pdf465 = _d465 / "리포트.pdf"
_args465 = _pdf465.read_bytes().decode() if _pdf465.is_file() else ""
check("R465 --pdf 같은 이름 PDF·안내", _r465.returncode == 0 and (_d465 / "리포트.html").is_file() and _args465.startswith("%PDF")
      and f"PDF도 만들었어요: {_pdf465}" in _r465.stdout)
check("R465 --pdf 머리말 없이·HTML 파일 주소·따로 프로필", "--no-pdf-header-footer" in _args465 and "--headless" in _args465
      and (_d465 / "리포트.html").resolve().as_uri() in _args465 and "--user-data-dir=" in _args465)
_r465b = _sp.run([sys.executable, _rep465, "--pdf", _spec465, str(_d465 / "b.html")], capture_output=True, text=True, env=_env465)
_r465c = _sp.run([sys.executable, _rep465, _spec465, str(_d465 / "c.html"), "pdf"], capture_output=True, text=True, env=_env465)
check("R465 --pdf 앞에 넣어도·「pdf」만 써도", _r465b.returncode == 0 and (_d465 / "b.pdf").is_file() and _r465c.returncode == 0 and (_d465 / "c.pdf").is_file())
_r465d = _sp.run([sys.executable, _rep465, _spec465, str(_d465 / "d.html"), "--pdf"], capture_output=True, text=True,
                 env={**_os.environ, "K_REALESTATE_BROWSER": str(_d465 / "없는브라우저")})
check("R465 브라우저 없으면 HTML은 남기고 인쇄 안내 한 줄", _r465d.returncode == 0 and (_d465 / "d.html").is_file() and not (_d465 / "d.pdf").exists()
      and "크롬이나 엣지를 못 찾아서 PDF는 못 만들었어요" in _r465d.stdout and "「PDF로 저장」" in _r465d.stdout)
_r465e = _sp.run([sys.executable, _rep465, _spec465, str(_d465 / "e.html")], capture_output=True, text=True, env=_env465)
check("R465 --pdf 없으면 PDF 안 만듦·옵션 안내", _r465e.returncode == 0 and not (_d465 / "e.pdf").exists() and "--pdf를 붙이거나" in _r465e.stdout)
_h465 = _sp.run([sys.executable, _rep465, "-h"], capture_output=True, text=True)
check("R465 사용법·SKILL·README에 --pdf", "[--pdf]" in _h465.stdout and "끝에 `--pdf`" in skill
      and "~/리포트-예시.html --pdf" in (_root.parent / "README.md").read_text(encoding="utf-8")
      and "**리포트를 PDF로 받을 수 있나요?**" in (_root.parent / "README.md").read_text(encoding="utf-8"))

# R466 SKILL.md 다듬기: 「계산을 마쳐서 답장을 정리했어요」「옮기는 중이에요」 작업 상태 문장이 낱말 목록을 빠져나감 → 일반 원칙, 설명에 PDF, 설치 줄은 setup.md로
check("R466 작업 상태 문장 어느 줄에도 금지", "스크립트 뒤 첫 글자부터 답장이다" in skill and "어느 줄에도 작업 알림" in skill and "「계산은 끝났고」" in skill)
check("R466 설명에 리포트 PDF·키 경로는 setup.md", "결정 리포트(PDF도)" in _desc and "data_go_kr.key" not in skill and "data_go_kr.key" in (_root / "rules" / "setup.md").read_text(encoding="utf-8"))

# R467 스크립트 정확성: 감시 요약에서 마지막 거래가 곧 최고가면 「(마지막 거래)」(도룡에스케이뷰), analyze --months 짧을 때 평형 안내에 기간, budget 코드 자릿수
_r467 = [_mk45(_ms121[3], 1, 60000), _mk45(_ms121[2], 1, 61000), _mk45(_ms121[1], 1, 64000)]
_s467 = _wt.summary_line(_it45, _r467)
check("R467 summary 마지막 거래가 최고가면 표시", "최고가 6.40억(마지막 거래) 대비 -4.7%" in _s467 and "(마지막 거래)" not in _s45)
_n467 = _an128.area_notes(76, 84, [(84, [1])], 1)[0]
check("R467 area_notes --months 짧으면 기간·늘리기 안내", _n467.startswith("최근 1개월에 전용 76㎡ 거래가 없어서") and "--months를 빼면(기본 36개월)" in _n467
      and "최근" not in _an128.area_notes(76, 84, [(84, [1])])[0])
check("R467 budget 시군구 코드 자릿수 안내·법정동코드 10자리", budget.resolve_region("1144010100")[0] == "11440"
      and "5자리 숫자예요" in _msg258(budget.resolve_region, "11") and "5자리" not in _msg258(budget.resolve_region, "99999"))

# R469 스크립트 정확성: 최근 6개월 거래가 없어 옛 거래로 시세를 잡으면 1년 전 창도 그 거래 달 기준(반포자이 194㎡: 4~8개월 차이를 1년 전으로 -2.1%, 바로 잡으면 +1.2%)
_ms469 = _rt.months_back(36)
def _d469(i, amt):
    return {"dealYear": int(_ms469[i][:4]), "dealMonth": int(_ms469[i][4:]), "dealDay": 10, "dealAmount": f"{amt:,}", "ym": _ms469[i], "floor": 5, "dealingGbn": "중개거래", "excluUseAr": "194"}
_pb469 = _an.price_block([_d469(6, 100000), _d469(7, 100000), _d469(8, 100000), _d469(12, 120000), _d469(17, 90000), _d469(18, 90000)], _ms469)
check("R469 옛 시세면 1년 전도 그 거래 달 기준", _pb469["year_ago_median"] == 90000 and _pb469["yoy_pct"] == 11.1
      and _rt.ym_label(_ms469[6]) + " 거래" in _pb469.get("yoy_note", ""))
_pb469b = _an.price_block([_d469(0, 100000), _d469(12, 90000)], _ms469)
check("R469 최근 시세면 yoy_note 없음·오늘 기준 그대로", _pb469b["year_ago_median"] == 90000 and "yoy_note" not in _pb469b)
check("R469 옛 시세가 너무 오래돼 1년 전 창이 모자라면 비움", _an.price_block([_d469(25, 100000), _d469(30, 90000)], _ms469)["yoy_pct"] is None)
_s469 = _cp.deepcopy(_spec); _s469["candidates"][0]["analysis"]["price"]["yoy_note"] = _pb469["yoy_note"]
check("R469 리포트·SKILL에 yoy_note", _pb469["yoy_note"] in render(_s469) and "`yoy_note`" in skill)

# R470 페르소나: 갈아타기 대출 지방 비규제 뒤 「지방이라도」 뒤집기 X, 재건축 단계 이름 재건축진단
check("R470 갈아타기 처분 조건 뒤집는 말 X", "뒤집는 말을 덧붙이지 않고" in _sit and "파는 조건이 붙을 수 있어 은행 사전심사에서 확인하라고" not in _sit)
check("R470 재건축 단계 재건축진단(옛 안전진단)", "재건축진단(옛 안전진단) → 조합설립" in _sit)

print(f"smoke: {len(fails)}건 실패" + (" → " + ", ".join(fails) if fails else ""))
sys.exit(1 if fails else 0)
