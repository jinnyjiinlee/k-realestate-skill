"""실거래 데이터: 지역 찾기, 아파트 매매·전월세 N개월 수집, 단지 이름 매칭.
usage: python3 rt.py "분당구" "파크뷰" [개월수=36]"""
import collections, json, sys, datetime, difflib, functools, re, statistics, unicodedata
from common import call_json, DATA_DIR, usage, josa, month_end

BASE = "https://apis.data.go.kr/1613000"
EP = {"trade": f"{BASE}/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev",
      "rent": f"{BASE}/RTMSDataSvcAptRent/getRTMSDataSvcAptRent",
      "offi": f"{BASE}/RTMSDataSvcOffiTrade/getRTMSDataSvcOffiTrade",
      "silv": f"{BASE}/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade"}

ALIASES = {"광주광역시": "전남광주통합특별시", "전라남도": "전남광주통합특별시", "전남": "전남광주통합특별시",
           "서울시": "서울특별시", "부산시": "부산광역시", "대구시": "대구광역시", "인천시": "인천광역시",
           "대전시": "대전광역시", "울산시": "울산광역시", "세종시": "세종특별자치시", "제주도": "제주특별자치도",
           # 도 줄임말: '경남 김해'·'충북 청주'가 「못 찾았어요」가 되지 않게(전북·강원은 앞부분으로 이미 맞는다)
           "경남": "경상남도", "경북": "경상북도", "충남": "충청남도", "충북": "충청북도",
           "강원도": "강원특별자치도", "전라북도": "전북특별자치도"}

# 시·군·구가 아닌 잘 알려진 동네·신도시 이름 → 그 동네가 있는 시군구(못 찾았을 때 「혹시 ○○인가요?」 안내에만 쓴다)
NEIGHBORHOODS = {
    "여의도": ["서울특별시 영등포구"], "잠실": ["서울특별시 송파구"], "문정": ["서울특별시 송파구"], "가락": ["서울특별시 송파구"],
    "목동": ["서울특별시 양천구"], "반포": ["서울특별시 서초구"], "잠원": ["서울특별시 서초구"], "방배": ["서울특별시 서초구"],
    "압구정": ["서울특별시 강남구"], "대치": ["서울특별시 강남구"], "도곡": ["서울특별시 강남구"], "개포": ["서울특별시 강남구"],
    "청담": ["서울특별시 강남구"], "마곡": ["서울특별시 강서구"], "상암": ["서울특별시 마포구"], "공덕": ["서울특별시 마포구"],
    "성수": ["서울특별시 성동구"], "왕십리": ["서울특별시 성동구"], "옥수": ["서울특별시 성동구"], "이촌": ["서울특별시 용산구"],
    "한남": ["서울특별시 용산구"], "상계": ["서울특별시 노원구"], "중계": ["서울특별시 노원구"], "신도림": ["서울특별시 구로구"],
    "고덕": ["서울특별시 강동구"], "둔촌": ["서울특별시 강동구"], "흑석": ["서울특별시 동작구"], "은평뉴타운": ["서울특별시 은평구"],
    "판교": ["경기도 성남시 분당구"], "위례": ["서울특별시 송파구", "경기도 성남시 수정구", "경기도 하남시"],
    "광교": ["경기도 수원시 영통구", "경기도 용인시 수지구"], "평촌": ["경기도 안양시 동안구"], "산본": ["경기도 군포시"],
    "미사": ["경기도 하남시"], "다산": ["경기도 남양주시"], "운정": ["경기도 파주시"],
    "송도": ["인천광역시 연수구"], "청라": ["인천광역시 서해구"], "센텀": ["부산광역시 해운대구"],
}

def neighborhood_guess(word):
    """'여의도'·'잠실동'·'판교신도시'·'목동역' → 그 동네가 있는 시군구 이름들. 모르면 []."""
    w = word.strip()
    for t in (w, w.removesuffix("신도시"), w.removesuffix("역"), w.removesuffix("동")):
        if t in NEIGHBORHOODS: return NEIGHBORHOODS[t]
    return []

def guess_text(query, guess):
    """못 찾은 지역 이름 한 줄: 동네 이름(여의도)이면 어느 구에 있는지, 아니면 오타 짐작."""
    words = query.split()
    if words and neighborhood_guess(words[-1]):
        where = ", ".join(guess)
        return (f"'{words[-1]}'(동네 이름) 대신 시·군·구로 넣어 주세요. "
                + (f"{where}에 있어요" if len(guess) == 1 else f"{where}에 걸쳐 있으니 이 중 하나로 넣어 주세요"))
    return f"'{short_query(query)}' 지역을 못 찾았어요. 혹시 {', '.join(guess)}인가요?"

def short_query(query, n=30):
    """안내에 되풀이할 입력: 너무 길면 앞 30글자 + 「…」."""
    return query if len(query) <= n else query[:n] + "…"

# 2026-07 인천 행정구역 개편: 옛 이름 → 새 구
RENAMED = {("인천", "서구"): ["서해구", "검단구"], ("인천", "중구"): ["제물포구", "영종구"], ("인천", "동구"): ["제물포구"]}

class AmbiguousRegion(Exception):
    def __init__(self, query, cands, note="", guess=(), msg=None):
        self.cands = cands
        full, query = query, short_query(query)   # 문장을 통째로 넣었을 때 안내가 화면을 덮지 않게
        # JSON candidates에 낼 이름: 겹치는 지역들, 없으면 오타 짐작(「혹시 마포구?」라고 하고 candidates가 비면 보기를 못 만든다)
        self.names = [n for _, n in cands] or list(guess)
        if msg: pass   # 부르는 쪽이 문장을 다 만든 경우(시·도 안 단지 찾기)
        elif not query.strip(): msg = "지역 이름이 비어 있어요. 예: 마포구, 분당, 수원 영통"
        elif guess: msg = guess_text(full, guess)   # 오타 짐작(이때 cands는 늘 비어 있다)
        elif cands: msg = (f"'{query}'에 해당하는 지역이 여러 곳이에요: " + ", ".join(n for _, n in cands[:8])
                           + (f" 외 {len(cands) - 8}곳. 구·시 이름까지 넣어 주세요(예: 마포구, 수원 영통)" if len(cands) > 8
                              # 제주시·서귀포시처럼 같은 시·도 안이면 시·도를 붙여도 못 가른다
                              else f". 시·도까지 붙여 넣어 주세요(예: '{cands[0][1]}')" if len({n.split()[0] for _, n in cands}) > 1
                              else f". 이 중 하나의 이름으로 넣어 주세요(예: '{cands[0][1]}')"))
        else: msg = f"'{query}' 지역을 못 찾았어요. 시·군·구 이름으로 넣어 주세요(예: 마포구, 분당, 수원 영통)"
        super().__init__(msg + (f" ({note})" if note else ""))

@functools.lru_cache(maxsize=1)
def load_sgg():
    """data/sgg.json(시군구 코드 → 이름). 한 실행에서 여러 번 불러도 파일은 한 번만 읽는다."""
    return json.loads((DATA_DIR / "sgg.json").read_text(encoding="utf-8"))

def exit_candidates(msg, names):
    """지역을 하나로 못 정했을 때 CLI 공통 형식(JSON error + candidates 이름 목록, 종료코드 2)으로 끝낸다."""
    print(json.dumps({"error": msg, "candidates": list(names)}, ensure_ascii=False, indent=1))
    raise SystemExit(2)

def exit_ambiguous(e): exit_candidates(str(e), e.names)

def _tokens(query):
    toks = [ALIASES.get(t, t) for t in query.split()]
    toks = [t[:-1] if t.endswith(("구청", "시청", "군청")) else t for t in toks]
    if len(toks) > 1 and toks[0] == "광주": toks[0] = "전남광주통합특별시"   # '광주 남구' = 옛 광주광역시
    if len(toks) == 2 and toks[1] in ("인천", "인천광역시") and ("인천", toks[0]) in RENAMED:   # 거꾸로 쓴 '중구 인천'
        return ["인천", toks[0]]
    if len(toks) == 1:   # 붙여 쓴 '인천서구'·'인천광역시중구'도 개편 안내를 받게 '인천 서구'로 나눈다
        for head in ("인천광역시", "인천"):
            if toks[0].startswith(head) and ("인천", toks[0][len(head):]) in RENAMED: return ["인천", toks[0][len(head):]]
    return toks

def _score(sgg, toks):
    """낱말마다 시군구 이름의 한 낱말과 같으면 2점, 앞부분이 같으면 1점. 하나라도 안 맞으면 뺀다 → [(점수, 코드, 이름)]"""
    scored = []
    for c, n in sgg.items():
        nt, sc = n.split(), 0
        for t in toks:
            if t in nt: sc += 2
            elif any(x.startswith(t) for x in nt): sc += 1
            else: sc = -1; break
        if sc > 0: scored.append((sc, c, n))
    return scored

def find_sgg(query):
    """'분당', '서울 마포', '중구', '수원' → [(코드, 이름)]. 단어 단위로 맞추고(남구≠강남구),
    구가 있는 시(수원·화성·고양 등)는 구 코드로 펼친다(시 코드로는 실거래가 0건)."""
    sgg = load_sgg()
    toks = _tokens(query)
    if len(toks) == 1 and toks[0].isdigit():   # 시군구 코드(11380). 비슷한 숫자로 넘겨짚지 않는다
        c = toks[0]
        return _with_gu(sgg, c, sgg[c]) if c in sgg else []
    if len(toks) == 2 and toks[0].startswith("인천") and (("인천", toks[1]) in RENAMED):
        new = RENAMED[("인천", toks[1])]
        return [(c, n) for c, n in sgg.items() if c[:2] == "28" and n.split()[-1] in new]
    scored = _score(sgg, toks)
    q = "".join(toks)
    if not scored:
        scored = [(0, c, n) for c, n in sgg.items() if q in n.replace(" ", "")]
    if not scored and len(toks) == 1 and len(q) >= 4:   # 띄어쓰기 없이 붙여 쓴 '수원영통'·'성남분당'·'서울마포'
        for i in range(2, len(q) - 1):
            scored = _score(sgg, [ALIASES.get(w, w) for w in (q[:i], q[i:])])
            if scored: break
    if not scored: return []   # 오타는 suggest_sgg로 '혹시 ○○인가요?'만 안내한다(몰래 바꾸지 않는다)
    best = max(x[0] for x in scored)
    out = []
    for _, c, n in [x for x in scored if x[0] == best]:
        for h in _with_gu(sgg, c, n):
            if h not in out: out.append(h)
    return out

def find_sgg_addr(query):
    """find_sgg에 더해 주소처럼 동까지 쓴 '마포구 아현동'·'남양주 진접읍'도 그 시·군·구로.
    (청약 검색은 동 주소로 공고를 따로 찾으니 find_sgg를 그대로 쓴다)"""
    hits = find_sgg(query)
    words = query.split()
    if not hits and len(words) > 1 and is_dong_word(words[-1]): hits = find_sgg(" ".join(words[:-1]))
    return hits

def is_dong_word(word):
    """'아현동'·'정자1동'·'진접읍'·'신북면'·'을지로3가'처럼 시·군·구 아래 동네 이름 모양이면 True."""
    return 2 <= len(word) <= 8 and word[-1] in "동읍면리가" and not word.endswith(("시", "군", "구"))

def _with_gu(sgg, code, name):
    """구가 있는 시(수원시 → 수원시 장안구 …)면 그 구들, 아니면 자기 자신 → [(코드, 이름)]."""
    kids = [(k, m) for k, m in sgg.items() if k != code and k[:4] == code[:4] and m.startswith(name + " ")]
    return kids or [(code, name)]

def suggest_sgg(word, n=3):
    """오타('강낭구')에 가까운 시·군·구 이름. 자동으로 바꾸지 않고 안내에만 쓴다. 동네 이름(여의도·판교)이면 그 시군구."""
    near = neighborhood_guess(word)
    if near: return near[:n]
    jamo = lambda t: unicodedata.normalize("NFD", t)   # 자모로 풀어 비교: 강낭구 → 강남구가 강서구보다 가깝다
    names = load_sgg().values()
    last = {}
    for x in names:   # '강낭'처럼 구·시·군 없이 넣어도 찾게 끝말을 뗀 이름도 비교한다
        w = x.split()[-1]
        last[jamo(w)] = w
        if len(w) > 2 and word[-1:] not in "구시군": last.setdefault(jamo(w[:-1]), w)
    sido = {}
    for full in {x.split()[0] for x in names}:   # '인청'·'대젼'·'부싼'처럼 시·도 이름 오타도 짐작한다
        short = re.sub(r"(특별자치시|특별자치도|특별시|광역시)$", "", full)
        for w in {full, short, *(a for a, b in ALIASES.items() if b == full and len(a) == 2)}:
            if len(w) >= 2 and "광주통합" not in w: sido[w] = full; last.setdefault(jamo(w), w)
    close = [last[j] for j in difflib.get_close_matches(jamo(word), last, n=n * 3, cutoff=0.75)]
    # 닮은 정도가 비슷하면 첫 글자가 같은 이름을 앞에('강낭구'에 '청주 상당구'보다 '강동구')
    close.sort(key=lambda w: w[:1] != word.strip()[:1])
    close = list(dict.fromkeys(close))   # '김해시'와 끝말 뗀 '김해'가 같은 곳을 두 번 내지 않게
    out = [m for w in close for m in ([sido[w]] if w in sido else [m for m in names if m.split()[-1] == w])]
    return list(dict.fromkeys(out))[:n]

def resolve_sgg(query):
    """한 지역(또는 한 시의 여러 구)으로 정해지면 [(코드, 이름)], 서로 다른 곳이 섞이면 AmbiguousRegion."""
    toks = _tokens(query)
    if not toks: raise AmbiguousRegion(query, [])
    hits = find_sgg_addr(query)
    if not hits:
        if len(toks) == 1 and is_dong_word(toks[0]) and not neighborhood_guess(toks[0]):   # '아현동'에 「혹시 안동시?」라고 하지 않게
            raise AmbiguousRegion(query, [], msg=f"'{toks[0]}'{josa(toks[0], '은', '는')} 동·읍·면 이름 같아요. "
                                  "그 동네가 있는 시·군·구 이름으로 넣어 주세요(예: 마포구, 분당구, 수원 영통)")
        raise AmbiguousRegion(query, [], guess=suggest_sgg(toks[-1]))
    if toks == ["광주"]:
        hits = hits + [(c, n) for c, n in find_sgg("전남광주통합특별시") if c[:2] == "12" and n.endswith("구")]
        raise AmbiguousRegion(query, hits, "옛 광주광역시는 2026년 전남광주통합특별시로 바뀌었어요")
    if len(toks) == 2 and toks[0].startswith("인천") and ("인천", toks[1]) in RENAMED and len(hits) > 1:
        raise AmbiguousRegion(query, hits, "2026년 7월 인천 행정구역 개편으로 이름이 바뀌었어요")
    if len(toks) == 1 and ("인천", toks[0]) in RENAMED and len(hits) > 1:   # '중구'만 쓰면 옛 인천 중구도 보기에
        old = [h for h in find_sgg("인천 " + toks[0]) if h not in hits]
        raise AmbiguousRegion(query, hits + old, f"인천 {toks[0]}{josa(toks[0], '은', '는')} 2026년 7월 "
                              + "·".join(n.split()[-1] for _, n in old) + "로 바뀌었어요")
    parents = {" ".join(n.split()[:2]) if len(n.split()) > 2 else n for _, n in hits}
    if len(hits) > 1 and len(parents) > 1: raise AmbiguousRegion(query, hits)
    return hits

def province_name(query):
    """시·도 이름만 넣었으면('부산'·'부산광역시'·'경남'·'제주도') 정식 시·도 이름, 아니면 None.
    '광주'는 옛 광주광역시 안내가 따로 있어서, 시군구 하나뿐인 세종은 그냥 찾아져서 여기서 다루지 않는다."""
    toks = _tokens(query)
    if len(toks) != 1 or toks[0] == "광주": return None
    t = toks[0]
    provs = sorted({n.split()[0] for n in load_sgg().values()})
    hit = [p for p in provs if p == t] or [p for p in provs if len(t) >= 2 and p.startswith(t)]
    return hit[0] if len(hit) == 1 and len(province_sgg(hit[0])) > 1 else None

def province_sgg(prov):
    """시·도 안 시군구 전부 → [(코드, 이름)]. 구가 있는 시는 구로 펼치고 시 코드는 뺀다(시 코드로는 실거래가 0건)."""
    sgg = load_sgg()
    inside = [(c, n) for c, n in sgg.items() if n.startswith(prov + " ")]
    return [(c, n) for c, n in inside if not any(m.startswith(n + " ") for _, m in inside)]

def province_city_examples(hits, k):
    """너무 넓은 시·도(경기)에서 「시 이름으로 넣어 주세요」 예로 쓸 앞쪽 시·군 k개, 끝 글자(시·군) 뗀 꼴: ['수원', '성남']."""
    return [c[:-1] for c in dict.fromkeys(n.split()[1] for _, n in hits)][:k]

REPORT_DAYS = 30   # 실거래 신고 기한: 계약일부터 30일(부동산 거래신고법 제3조)

def pending_months(today=None):
    """아직 신고 기한(말일 + 30일)이 안 지나 거래가 더 들어올 수 있는 달 → ['202612', '202611'] (최근 → 과거).
    12월 13일이면 12월·11월, 12월 31일이면 12월만."""
    d = today or datetime.date.today()
    out, y, m = [], d.year, d.month
    while True:
        if month_end(y, m) + datetime.timedelta(days=REPORT_DAYS) < d: return out
        out.append(f"{y}{m:02d}")
        y, m = prev_month(y, m)

def prev_month(y, m):
    """(2026, 1) → (2025, 12): 한 달 앞."""
    return (y - 1, 12) if m == 1 else (y, m - 1)

def months_back(n, today=None):
    """이번 달부터 n개월 → ['202612', '202611', …] (최근 → 과거)."""
    d = today or datetime.date.today()
    y, m, out = d.year, d.month, []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        y, m = prev_month(y, m)
    return out

def ym_label(ym):
    """months_back의 '202612' → '2026.12'(deal_ym과 같은 꼴)."""
    return f"{ym[:4]}.{ym[4:]}"

def to_num(s):
    """API 숫자 글자(' 84.97', '12,500', 빈칸) → float. 빈 값은 0."""
    return float(str(s).replace(",", "").strip() or 0)

def cache_days_for(ym):
    """실거래 신고는 계약 후 30일 안에 들어와서 최근 달일수록 자주 바뀐다.
    이번 달 12시간 · 최근 3개월 하루 · 그 전은 60일 캐시."""
    recent = months_back(3)
    if ym == recent[0]: return 0.5
    return 1 if ym >= recent[-1] else 60

def apt_name(r): return str(r.get("aptNm", "")).strip()
def area_type(r):
    """전용면적 평형 이름(㎡). 84.97·84.67 → 84, 74.71 → 74처럼 소수점을 버린다(반올림하면 85가 돼 85㎡ 초과처럼 보임)."""
    return int(to_num(r["excluUseAr"]) + 1e-9)
def dong_name(r): return str(r.get("umdNm", "")).strip()
def is_direct(r): return str(r.get("dealingGbn", "")).strip() == "직거래"
def is_land_lease(r):
    """토지임대부 아파트(땅은 공공 소유, 건물만 산다). API 표시(landLeaseholdGbn=Y)나 단지 이름으로 판단."""
    return str(r.get("landLeaseholdGbn", "")).strip() == "Y" or "토지임대부" in apt_name(r)
LAND_LEASE_NOTE = ("토지임대부 아파트예요. 땅은 공공 소유라 건물만 사고 매달 토지임대료를 따로 내요. "
                   "그래서 값이 싸 보여도 주변 일반 아파트와 시세를 바로 비교하면 안 돼요. 전매·거주 제한은 분양 공고로 확인하세요")
def deal_ym(r): return f'{r["dealYear"]}.{int(r["dealMonth"]):02d}'
def deal_date(r): return f'{deal_ym(r)}.{int(r["dealDay"]):02d}'
def month_index(r):
    """거래 연월을 개월 수 하나로(2026년 1월 - 2025년 11월 = 2). 앞뒤 몇 달 안 거래인지 셀 때 쓴다."""
    return int(r["dealYear"]) * 12 + int(r["dealMonth"])
def deal_order(r):
    """거래 날짜 정렬 키(오래된 것 → 최근)."""
    return (r["ym"], int(r["dealDay"]))
def sale_rows(rows):
    """해제(취소)된 거래(cdealType=O)를 뺀 매매."""
    return [r for r in rows if str(r.get("cdealType", "")).strip() != "O"]
def broker_rows(rows):
    """중개거래만(직거래는 가족 간 거래가 섞여 시세를 왜곡한다)."""
    return [r for r in rows if not is_direct(r)]
def deal_price(r):
    """거래금액(만원). 신고 금액은 만원 단위 정수라 int로 돌려 JSON에 90000.0처럼 찍히지 않게 한다."""
    v = to_num(r["dealAmount"])
    return int(v) if v.is_integer() else v

UNUSUAL_GAP = 0.2   # 중개거래인데 시세와 20% 넘게 다르면 특이 거래(지분·가족 간·하자 등). analyze·watch 공통
def is_unusual(price, ref):
    """시세(ref)보다 20% 넘게 싸거나 비싼 거래인가. 시세를 모르면 False."""
    return bool(ref) and abs(price / ref - 1) > UNUSUAL_GAP

PEAK_LONE_GAP = 0.15   # 둘레 시세보다 15% 넘게 비싸면 혼자 튄 거래로 본다(같은 단지 층 차이는 보통 10% 안)

def _prices_near(srt, i, months):
    """srt[i] 앞뒤 months개월 안 다른 거래 금액들."""
    m = month_index(srt[i])
    return [deal_price(x) for j, x in enumerate(srt) if j != i and abs(month_index(x) - m) <= months]

def _prices_after(srt, i, months):
    """srt[i] 뒤(날짜순) months개월 안 거래 금액들."""
    m = month_index(srt[i])
    return [deal_price(x) for x in srt[i + 1:] if month_index(x) - m <= months]

def _peak_verdict(srt, i):
    """날짜순 거래 srt의 i번째가 최고가 후보인가 → "keep"(후보) · "skip"(혼자 튄 거래) · "pending"(확인 대기). 기준은 peak_deal."""
    p, around, after = deal_price(srt[i]), _prices_near(srt, i, 3), _prices_after(srt, i, 3)
    if len(after) >= 3:
        lone = (len(around) >= 4 and p > statistics.median(around) * (1 + PEAK_LONE_GAP)
                and p > statistics.median(after) * (1 + PEAK_LONE_GAP))
        return "skip" if lone else "keep"
    # 앞뒤 3개월 거래가 3건 미만이면 6개월로 넓혀 본다(서귀포 동호아트리움 84㎡ 2025-08 7층 4.3억: 둘레 2건뿐이라
    # 최고가로 남아 「최고가 대비 -18.6%」인데, 같은 거래가 최근 거래 목록에선 「특이」로 찍혔음)
    ctx = around if len(around) >= 3 else _prices_near(srt, i, 6)
    if len(ctx) < 3 or p <= statistics.median(ctx) * (1 + UNUSUAL_GAP): return "keep"
    # 뒤 6개월 거래(2건+)가 이미 훨씬 싸면 확인 대기가 아니라 혼자 튄 거래
    later = _prices_after(srt, i, 6)
    return "skip" if len(later) >= 2 and p > statistics.median(later) * (1 + PEAK_LONE_GAP) else "pending"

def peak_deal(brk):
    """중개거래에서 최고가 거래 → (거래, 뺀 거래들, 확인 대기로 뺀 거래들). 앞뒤 3개월 다른 거래(4건+)의 중위보다도,
    그 뒤 3개월 거래(3건+)의 중위보다도 15% 넘게 비싼 거래(꼭대기층·특수 평면 등)는 빼고 고른다. 빼지 않으면 시세가
    꾸준히 올라도 「최고가 대비 -19%」처럼 보인다(대구 수성효성해링턴 84㎡: 시세 6.3억대인데 29층 7.4~7.8억이 해마다 1~2건).
    뒤 거래까지 보는 건 오르는 장의 진짜 신고가를 지키려고(성동 신금호파크자이 2025-09~10: 뒤 거래가 따라 오름).
    마지막 거래처럼 뒤 거래가 적어 판단이 안 되면, 앞뒤 3개월 거래(3건+) 중위보다 20%(특이 거래 기준) 넘게 비쌀 때만
    「확인 대기」로 뺀다(세종 한뜰마을6단지 84㎡ 2026-11 32층 11.1억: 시세 8.9억인데 「최고가 대비 -19.8%」로 보였음)."""
    srt = sorted(brk, key=deal_order)
    sort = {"keep": [], "skip": [], "pending": []}
    for i, r in enumerate(srt): sort[_peak_verdict(srt, i)].append(r)
    keep, skipped, pending = sort["keep"], sort["skip"], sort["pending"]
    # 같은 최고가가 여러 번이면 가장 최근 거래(「2026.07 최고가」보다 「12월에 다시 그 값」이 지금 상황에 맞다)
    top = max(keep, key=lambda r: (deal_price(r), deal_order(r))) if keep else None
    # 뺀 거래 중 남은 최고가보다 싼 것은 돌려주지 않는다: 빼지 않았어도 최고가가 아니었다. analyze·watch summary가
    # 같은 수를 말하게 여기서 거른다(대전 엑스포 84㎡: analyze 「1건 뺌」인데 summary는 최고가보다 싼 것까지 「7건 뺌」)
    if top: skipped, pending = ([r for r in rs if deal_price(r) > deal_price(top)] for rs in (skipped, pending))
    return top, skipped, pending

SAME_SIZE_M2 = 5   # 전용 ±5㎡ 안이면 같은 평형으로 본다(analyze·find 공통)

def rt_error(j):
    """실거래 응답에 자료(body)가 없으면 사용자용 한 줄, 정상이면 None. call_json check로 넘겨
    오류 응답을 캐시에 저장하지 않는다(60일 캐시에 박히면 API가 돌아와도 계속 같은 오류가 났다)."""
    res = j.get("response") if isinstance(j, dict) else None
    if isinstance(res, dict) and isinstance(res.get("body"), dict): return None
    h = (res or {}).get("header") if isinstance(res, dict) else None
    msg = h.get("resultMsg") if isinstance(h, dict) else None
    return f"공공데이터포털이 실거래 자료 대신 오류를 돌려줬어요({msg or '사유 없음'}). 잠시 뒤 다시 해 주세요"

def fetch(kind, sgg_code, ym):
    items, page = [], 1
    while True:
        j = call_json(EP[kind], {"LAWD_CD": sgg_code, "DEAL_YMD": ym, "numOfRows": 1000,
                                 "pageNo": page, "_type": "json"}, cache_days=cache_days_for(ym), check=rt_error)
        body = j["response"]["body"]   # rt_error에 걸린 응답은 call_json이 돌려주지 않는다(못 받으면 Unreachable 한 줄)
        got = body.get("items") or {}
        got = got.get("item", []) if isinstance(got, dict) else []
        got = got if isinstance(got, list) else [got]
        items += got
        # 빈 페이지가 오면 totalCount가 더 커도 멈춘다(같은 페이지를 끝없이 부르지 않게)
        if not got or len(items) >= int(body.get("totalCount", 0)): return items
        page += 1

_FETCHED = {}   # 한 번 실행 안에서 받은 달: 단지 찾기(12개월)와 진단(36개월)·watch 여러 단지가 같은 달을 다시 읽지 않게

def fetch_once(kind, sgg_code, ym):
    """fetch와 같지만 이번 실행에서 이미 받은 달이면 그대로 돌려준다(오류는 기억하지 않아 다음에 다시 시도)."""
    key = (kind, sgg_code, ym)
    if key not in _FETCHED: _FETCHED[key] = fetch(kind, sgg_code, ym)
    return _FETCHED[key]

def collect(kind, sgg_code, n_months):
    rows = []
    for ym in months_back(n_months):
        for it in fetch_once(kind, sgg_code, ym):
            it["ym"] = ym
            rows.append(it)
    return rows

PROVINCE_MAX = 30          # 시·도 통째로 훑는 건 시군구 30곳까지(경기 47곳은 API가 너무 많아 시 이름으로 좁혀 달라고 한다)
PROVINCE_PROBE_MONTHS = 6  # 시·도 안에서 단지 찾을 때 보는 기간(find와 같아서 받은 자료를 같이 쓴다)
PROVINCE_RETRY_MONTHS = 12 # 6개월에 한 건도 없으면(거래 드문 단지) 한 번만 더 넓혀 본다. 달마다 받아 두니 앞 6개월은 다시 안 부른다

def _province_scan(hits, apt):
    """시·도 안 시군구들에서 단지 거래 수 → ([(건수, 코드, 이름)] 많은 순, 본 개월 수). 6개월에 없으면 12개월로 한 번 더."""
    for months in (PROVINCE_PROBE_MONTHS, PROVINCE_RETRY_MONTHS):
        if months > PROVINCE_PROBE_MONTHS:
            print(f"최근 {PROVINCE_PROBE_MONTHS}개월엔 '{apt}' 거래가 없어서 {months}개월로 넓혀 한 번 더 찾아요"
                  f"(API {len(hits) * (months - PROVINCE_PROBE_MONTHS)}번 더)", file=sys.stderr)
        found = [(k, c, n) for c, n in hits for k in [complex_count(c, apt, months)] if k]
        if found: break
    return sorted(found, key=lambda x: -x[0]), months

def province_locate(prov, apt, said=None):
    """'부산 엘시티'처럼 시·도 이름만 넣었을 때 그 안 시군구를 훑어 단지가 거래된 구 하나 → (코드, 이름).
    여러 구에 있거나 못 찾거나 너무 넓으면(경기) AmbiguousRegion으로 구를 골라 달라고 한다."""
    hits = province_sgg(prov)
    short = lambda n: " ".join(n.split()[1:])   # '부산광역시 해운대구' → '해운대구', '경상남도 창원시 성산구' → '창원시 성산구'
    if len(hits) > PROVINCE_MAX:
        raise AmbiguousRegion(prov, hits, msg=f"{prov}{josa(prov, '은', '는')} 시·군·구가 {len(hits)}곳이라 단지를 찾아 다 훑기엔 너무 넓어요. "
                                              f"시 이름으로 넣어 주세요(예: {', '.join(province_city_examples(hits, 2))})")
    if is_generic_name(apt): raise AmbiguousRegion(prov, hits)
    calls = len(hits) * PROVINCE_PROBE_MONTHS
    print(f"{prov} {len(hits)}개 시·군·구에서 '{apt}'{josa(apt, '을', '를')} 찾아요. 처음 한 번은 실거래 API를 {calls}번까지 불러요"
          + ("(1~2분 걸릴 수 있어요)" if calls >= 60 else ""), file=sys.stderr)
    ex = lambda n: f"{(said or prov).strip()} {short(n)}"   # 예시는 사용자가 쓴 시·도 이름에 구를 붙여서('부산 동래구')
    found, months = _province_scan(hits, apt)
    if len(found) == 1:
        print(f"참고: {prov} 안에서 '{apt}' 거래는 {short(found[0][2])}에만 있어서 거기서 봐요"
              + (f"(최근 {months}개월 {found[0][0]}건, 거래가 드문 단지예요)" if months > PROVINCE_PROBE_MONTHS else ""), file=sys.stderr)
        return found[0][1], found[0][2]
    if found:
        where = ", ".join(f"{short(n)} {k}건" for k, _, n in found[:6]) + (f" 외 {len(found) - 6}곳" if len(found) > 6 else "")
        raise AmbiguousRegion(prov, [(c, n) for _, c, n in found],
                              msg=f"{prov} 안에서 '{apt}' 거래가 여러 구에 있어요(최근 {months}개월 {where}). "
                                  f"구 이름까지 넣어 주세요(예: {ex(found[0][2])})")
    raise AmbiguousRegion(prov, hits, msg=f"{prov} 안에서 최근 {months}개월 '{apt}' 거래를 못 찾았어요. "
                                          f"단지 이름이 맞는지 보고, 단지가 있는 구·시 이름을 넣어 주세요(예: {ex(hits[0][1])})")

def locate_complex(query_region, apt, probe_months=12):
    """지역(여러 구일 수 있음)에서 단지가 거래된 구 하나를 고른다 → (코드, 이름).
    시·도 이름만 넣었으면('부산') 그 안에서 단지가 거래된 구를 찾는다."""
    try: hits = resolve_sgg(query_region)
    except AmbiguousRegion:
        prov = province_name(query_region)
        if not prov: raise
        return province_locate(prov, apt, query_region)
    if len(hits) == 1: return hits[0]
    return max(hits, key=lambda h: complex_count(h[0], apt, probe_months))

def complex_count(code, apt, months):
    """그 시군구에서 최근 months개월 이름이 apt에 맞는 단지들의 매매 거래 수(구 고르기용)."""
    return sum(k for _, k in match_complex(collect("trade", code, months), apt))

# 실거래 자료는 같은 브랜드를 영문·한글로 섞어 쓴다('해운대 I PARK', '센텀SKVIEW아파트', 'e편한세상').
# 비교할 때만 한글 표기로 맞춘다(보여주는 이름은 원자료 그대로)
BRAND_KO = (("IPARK", "아이파크"), ("I-PARK", "아이파크"), ("E-편한세상", "이편한세상"), ("E편한세상", "이편한세상"),
            ("SKVIEW", "SK뷰"), ("HILLSTATE", "힐스테이트"), ("PRUGIO", "푸르지오"), ("RAEMIAN", "래미안"),
            ("LOTTECASTLE", "롯데캐슬"), ("THESHARP", "더샵"),
            ("에스케이", "SK"), ("엘에이치", "LH"), ("지에스", "GS"), ("레미안", "래미안"),   # 흔한 오타 「레미안」도 · '범어SK뷰'로 물어도 자료의 '범어에스케이뷰'를 찾게
            ("씨티", "시티"), ("케슬", "캐슬"), ("펠리스", "팰리스"))   # 자료에도 둘 다 쓰는 표기·흔한 오타: '헬리오씨티'로 물어도 '헬리오시티'를 찾게

def name_key(s):
    """단지 이름 비교용: 띄어쓰기를 빼고 영문은 대문자로, 브랜드 영문 표기는 한글로('해운대 I PARK' → '해운대아이파크')."""
    k = re.sub(r"[\s!?~\"'“”‘’]", "", str(s)).upper()   # 띄어쓰기·느낌표·따옴표는 이름 비교에서 뺀다('래미안!!!' → '래미안')
    for en, ko in BRAND_KO: k = k.replace(en, ko)
    return k

def _name_hit(q, key):
    """q가 key 안에 있는지. q가 숫자로 끝나면 바로 뒤에 숫자가 오면 안 된다('신시가지1'이 '신시가지11'에 걸리지 않게)."""
    return re.search(re.escape(q) + (r"(?!\d)" if q[-1:].isdigit() else ""), key) is not None

GENERIC_NAME = re.compile(r"^(아파트|APT|단지|아파트단지)?$")

def busy_complexes(rows, n=5):
    """단지 이름을 못 찾았을 때 고를 거리: 이 거래들에서 거래가 많은 단지 [(이름, 건수)] n곳(rt·analyze·watch 공통)"""
    return collections.Counter(filter(None, map(apt_name, rows))).most_common(n)

def is_generic_name(name):
    """'아파트'·'APT'·'단지'처럼 단지 이름이 아닌 말인가. 이걸로 찾으면 이름에 '아파트'가 붙은 아무 단지나 걸린다."""
    return bool(GENERIC_NAME.match(name_key(name)))

NAME_SEP = re.compile(r"\s*(?:[,/、，]|\s(?:vs|VS|Vs)\.?\s)\s*")

def several_names(name):
    """'래미안푸르지오, 마포자이'·'A/B'·'A vs B'처럼 단지 두 곳 이상을 한 칸에 넣었으면 그 이름들, 아니면 빈 목록.
    실제 단지 이름에도 쉼표가 많아서(우장산아이파크,이편한세상·평화주공1,2) 이름으로 못 찾았을 때만 쓴다."""
    parts = [p.strip() for p in NAME_SEP.split(name) if p.strip()]
    return parts if len(parts) >= 2 and all(len(re.sub(r"[\d\s]", "", p)) >= 2 for p in parts) else []

def several_names_msg(parts, example):
    """several_names 결과로 사용자에게 줄 한 줄."""
    return (f"단지 이름 칸에 {len(parts)}곳({', '.join(parts)})이 같이 들어 있어요. "
            f"한 번에 한 단지씩 따로 넣어 주세요. 예: {example}")

# 이름 끝의 단지 번호: '4단지'·'2차'·'(1)'·'(1단지)'(괄호 안 번호까지, 성동 텐즈힐(1단지)·(2단지))
_SUF = r"(\(?\d*\)?(단지|차)?|\(\d*(단지|차)\))"
SUFFIX = re.compile(rf"^{_SUF}$")
SUFFIX_TAIL = re.compile(rf"{_SUF}$")

def suggest_names(names, query=""):
    """'비슷한 이름' 안내용: 번호만 다른 형제 단지(…4단지·…1단지)가 둘 이상이면 공통 이름을 맨 앞에 두고 번호 순으로.
    difflib은 닮은 정도가 같으면 아무 순서로 줘서 「4단지, 3단지, 2단지」처럼 거꾸로 보였다. 공통 이름으로 물으면 1~4단지를 합쳐 본다.
    물은 이름 끝에 번호가 있으면('캐슬골드팍1단지') 그 번호 단지를 맨 앞에(watch는 앞 3개만 보여줘서 1단지가 잘렸다)."""
    root = lambda n: SUFFIX_TAIL.sub("", n).rstrip("( ")
    num = lambda n: int(d[0]) if (d := re.findall(r"\d+", n[len(root(n)):])) else 0
    groups = {}
    for n in names: groups.setdefault(root(n), []).append(n)
    out = []
    for r, members in groups.items():
        if len(members) >= 2 and len(name_key(r)) >= 2 and r not in names: out.append(r)
        out += sorted(members, key=num)
    want = num(query) if query else 0
    if want: out = [n for n in out if n in names and num(n) == want] + [n for n in out if not (n in names and num(n) == want)]
    return out

DONG_TAIL = re.compile(r"(동|읍|면|리)?(\d+가)?$")

def dong_prefix_split(rows, q):
    """q가 '동 이름 + 단지 이름'('대치은마'·'대치동은마'·'여의도시범')으로 읽히면 [(동, 뒷부분)]. 동 이름은 그대로도,
    동·읍·면·가를 뗀 것('성수동2가' → '성수')도 견준다. 뒷부분이 2글자 안 되거나 '아파트'면 뺀다."""
    out = []
    for d in sorted({dong_name(r) for r in rows}):
        for part in sorted({d, *d.split()}):
            for stem in sorted({name_key(part), name_key(DONG_TAIL.sub("", part))}, key=len, reverse=True):
                rest = q[len(stem):]
                if len(stem) >= 2 and q.startswith(stem) and len(rest) >= 2 and not is_generic_name(rest):
                    out.append((d, rest)); break
    return out

def dong_prefixed_hits(rows, q, hits):
    """dong_prefix_split으로 읽은 동에 거래가 있는 단지 중 뒷부분이 맞는 것 [(이름, 건수)] 거래 많은 순."""
    found = {}
    for d, rest in dong_prefix_split(rows, q):
        names = {apt_name(r) for r in rows if dong_name(r) == d}
        found.update((n, c) for n, c in hits(rest) if n in names)
    return sorted(found.items(), key=lambda x: -x[1])

def prefixed_dong(rows, q):
    """'대치은마'처럼 동 이름을 붙여 불러서 찾은 단지면 그 동('대치동'), 아니면 None. analyze가 같은 이름 다른 동 단지로 가지 않게."""
    qn = name_key(q)
    if not qn or any(_name_hit(qn, name_key(apt_name(r))) for r in rows): return None
    for d, rest in dong_prefix_split(rows, re.sub(r"(단지|아파트)$", "", qn) or qn):
        if any(dong_name(r) == d and _name_hit(rest, name_key(apt_name(r))) for r in rows): return d
    return None

TYPO_CUTOFF = 0.85   # 자모로 풀어 이만큼 닮으면 한두 자모 오타로 본다(레미안·래미안 0.86, 힐스테이드·힐스테이트 0.92)

def typo_hits(q, allnames, counts, n=5):
    """긴 이름 속 한 글자 오타('힐스테이드' → 힐스테이트청주센트럴): 이름을 q와 같은 길이로 잘라 자모로 견준다.
    이름 전체와 견주는 difflib은 이름이 길면 닮은 정도가 낮아 「비슷한 이름도 없어요」가 됐다. 3글자 미만은 안 본다."""
    if len(q) < 3: return []
    nfd = lambda t: unicodedata.normalize("NFD", t)
    jq, best = nfd(q), {}
    for k, name in allnames.items():
        sc = max((difflib.SequenceMatcher(None, jq, nfd(k[i:i + len(q)])).ratio() for i in range(max(1, len(k) - len(q) + 1))), default=0)
        if sc >= TYPO_CUTOFF: best[name] = sc
    return sorted(best, key=lambda x: (-best[x], -counts[x]))[:n]

def typo_names(rows, name):
    """거래 rows에서 name의 한두 자모 오타로 보이는 단지 이름들(닮은 순). 부분일치로 잡히면 오타가 아니니 부르는 쪽이 먼저 거른다."""
    if is_generic_name(name): return []
    counts = collections.Counter(map(apt_name, rows))
    bare = lambda k: re.sub(r"아파트$", "", k) or k
    allnames = {}
    for n in counts: allnames.setdefault(bare(name_key(n)), n)
    return typo_hits(bare(name_key(name)), allnames, counts)

def match_complex(rows, name):
    """단지명 부분일치(name_key 기준) → 가장 거래 많은 이름부터. '아파트'처럼 이름이 아닌 말이면 빈 목록"""
    if is_generic_name(name): return []
    counts = collections.Counter(map(apt_name, rows))   # 거래 수천 건이라도 이름은 수백 개: 이름마다 한 번만 견준다
    keys = {n: name_key(n) for n in counts}
    hits = lambda q: [(n, c) for n, c in counts.items() if _name_hit(q, keys[n])]
    q = name_key(name)
    names = hits(q)
    short = re.sub(r"(단지|아파트)$", "", q)
    if not names and short and short != q:   # '목동신시가지7단지'처럼 단지·아파트를 붙여 불렀는데 자료엔 '목동신시가지7'
        names = hits(short)
    if not names:   # '대치은마'·'여의도시범'처럼 동 이름을 앞에 붙여 불렀는데 자료엔 '은마'·'시범'
        names = dong_prefixed_hits(rows, short or q, hits)
    if not names:
        # 비슷한 이름은 끝의 '아파트'를 떼고 견준다('없는이름아파트'가 '현대아파트'와 닮아 보이지 않게)
        bare = lambda k: re.sub(r"아파트$", "", k) or k
        allnames = {}
        for n in counts: allnames.setdefault(bare(keys[n]), n)
        typo = typo_hits(bare(q), allnames, counts)
        if typo: return [(n, 0) for n in typo]
        # 한 글자만 겹치는 짧은 이름은 닮은 게 아니다('래미안'에 '나래' 0.4): 겹치는 글자가 2개 이상인 것만
        shared = lambda k: sum(b.size for b in difflib.SequenceMatcher(None, bare(q), k).get_matching_blocks())
        return [(allnames[k], 0) for k in difflib.get_close_matches(bare(q), allnames, n=5, cutoff=0.4) if shared(k) >= 2]
    return sorted(names, key=lambda x: -x[1])   # 같은 수면 처음 나온 순서(Counter.most_common과 같음)

USAGE = ('사용법: python3 rt.py <지역>                 → 시군구 코드 찾기  예: python3 rt.py 마포\n'
         '        python3 rt.py <지역> <단지명> [개월]  → 실거래 원자료 훑어보기')

def peek(area, apt, n):
    """한 지역 최근 n개월 매매 건수와 단지 이름 후보(없으면 거래 많은 단지)를 찍는다."""
    cands = resolve_sgg(area)   # 여러 곳이 섞이면(구 → 구로구·구리시…) 아무 데나 고르지 않고 후보를 보여준다
    code, name = cands[0]
    if len(cands) > 1:
        print(f"참고: '{area}'에는 구가 {len(cands)}개라 {name}만 훑어봐요. 다른 구는 구 이름까지 넣어 주세요(예: {area} {cands[1][1].split()[-1]})")
    rows = collect("trade", code, n)
    print(f"{name}({code}) 최근 {n}개월 매매 {len(rows)}건")
    found = match_complex(rows, apt)[:5]
    if found: print("단지 후보: " + (", ".join(f"{x} {c}건" for x, c in found) if found[0][1] else ", ".join(suggest_names([x for x, _ in found], apt))))
    else:
        busy = [f"{x} {c}건" for x, c in busy_complexes(rows)]
        print(f"단지 후보: '{apt}'{josa(apt, '과', '와')} 비슷한 이름이 없어요" + (f". 이 지역에서 거래가 많은 단지: {', '.join(busy)}" if busy else ". 이 기간에 거래가 한 건도 없어요. 개월 수를 늘리거나 지역이 맞는지 확인해 주세요"))

def main(argv):
    if not argv or any(a.startswith("-") for a in argv[:2]): usage(USAGE)   # --help·오타 옵션
    n = argv[2] if len(argv) > 2 else "36"
    if len(argv) > 1 and (not n.isdigit() or not 1 <= int(n) <= 120):
        raise SystemExit("개월 수는 1~120 사이 숫자로 넣어 주세요. 예: python3 rt.py 마포 래미안 24")
    try:
        if len(argv) == 1: print(json.dumps([{"code": c, "name": nm} for c, nm in resolve_sgg(argv[0])], ensure_ascii=False, indent=1))
        else: peek(argv[0], argv[1], int(n))
    except AmbiguousRegion as e: exit_ambiguous(e)

if __name__ == "__main__":
    main(sys.argv[1:])
