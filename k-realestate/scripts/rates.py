"""한국은행 ECOS: 최신 주택담보대출 평균금리(신규취급) + 기준금리, 환율(매매기준율). 키 없으면 공개 sample 키 사용.
usage: python3 rates.py | python3 rates.py --fx usd [--amount 300000]"""
import json, math, os, sys, datetime, http.client, urllib.request
from common import CACHE_DIR, cert_msg, clean_key, is_cert_error, josa, read_json, save_cache, unknown_opts, usage

KEY = clean_key(os.environ.get("ECOS_KEY") or "") or "sample"   # 빈 값·따옴표·앞뒤 빈칸은 걸러 낸다
class RatesError(Exception): pass

SERIES = {"mortgage": ("121Y006", "BECBLA0302"), "base": ("722Y001", "0101000")}
# 환율: 731Y001 주요국 통화의 대원화 환율(매매기준율, 날마다). 엔·베트남 동·인도네시아 루피아는 100단위 값이라 unit=100
# 항목 코드는 ECOS StatisticItemList(731Y001)로 확인(2026-12-14, 모두 그날까지 값이 있는 것만)
FX = {"usd": ("0000001", "미국 달러", 1), "eur": ("0000003", "유로", 1), "jpy": ("0000002", "일본 엔", 100), "cny": ("0000053", "중국 위안", 1),
      "gbp": ("0000012", "영국 파운드", 1), "cad": ("0000013", "캐나다 달러", 1), "aud": ("0000017", "호주 달러", 1), "nzd": ("0000026", "뉴질랜드 달러", 1),
      "chf": ("0000014", "스위스 프랑", 1), "hkd": ("0000015", "홍콩 달러", 1), "twd": ("0000031", "대만 달러", 1), "sgd": ("0000024", "싱가포르 달러", 1),
      "thb": ("0000028", "태국 바트", 1), "vnd": ("0000035", "베트남 동", 100), "php": ("0000034", "필리핀 페소", 1), "myr": ("0000025", "말레이시아 링깃", 1),
      "idr": ("0000029", "인도네시아 루피아", 100), "inr": ("0000037", "인도 루피", 1), "mnt": ("0000032", "몽골 투그릭", 1), "kzt": ("0000033", "카자흐스탄 텡게", 1),
      "rub": ("0000043", "러시아 루블", 1), "aed": ("0000023", "아랍에미리트 디르함", 1),
      # R381: 731Y001에서 2026-12-14까지 값이 있는 나머지 통화 21개(모두 1단위)
      "bnd": ("0000036", "브루나이 달러", 1), "pkr": ("0000038", "파키스탄 루피", 1), "bdt": ("0000039", "방글라데시 타카", 1),
      "mxn": ("0000040", "멕시코 페소", 1), "brl": ("0000041", "브라질 헤알", 1), "ars": ("0000042", "아르헨티나 페소", 1),
      "sek": ("0000016", "스웨덴 크로나", 1), "dkk": ("0000018", "덴마크 크로네", 1), "nok": ("0000019", "노르웨이 크로네", 1),
      "huf": ("0000044", "헝가리 포린트", 1), "pln": ("0000045", "폴란드 즈워티", 1), "czk": ("0000046", "체코 코루나", 1),
      "sar": ("0000020", "사우디아라비아 리얄", 1), "qar": ("0000047", "카타르 리얄", 1), "ils": ("0000048", "이스라엘 셰켈", 1),
      "jod": ("0000049", "요르단 디나르", 1), "kwd": ("0000021", "쿠웨이트 디나르", 1), "bhd": ("0000022", "바레인 디나르", 1),
      "try": ("0000050", "튀르키예 리라", 1), "zar": ("0000051", "남아프리카공화국 랜드", 1), "egp": ("0000052", "이집트 파운드", 1)}
# 한국은행이 환율을 내지 않는 통화(우즈베키스탄·네팔 등): 모른다고만 하지 않고 달러로 바꿔 넣으라고 안내
NO_BOK_FX = {"uzs": "우즈베키스탄 숨", "숨": "우즈베키스탄 숨", "npr": "네팔 루피", "네팔루피": "네팔 루피", "khr": "캄보디아 리엘", "리엘": "캄보디아 리엘",
             "lkr": "스리랑카 루피", "스리랑카루피": "스리랑카 루피", "mmk": "미얀마 짯", "짯": "미얀마 짯", "kgs": "키르기스스탄 솜", "솜": "키르기스스탄 솜",
             "lak": "라오스 킵", "킵": "라오스 킵", "ngn": "나이지리아 나이라", "나이라": "나이지리아 나이라", "uah": "우크라이나 흐리우냐"}
FX_ALIAS = {"달러": "usd", "$": "usd", "dollar": "usd", "유로": "eur", "euro": "eur", "엔": "jpy", "yen": "jpy", "위안": "cny", "yuan": "cny", "rmb": "cny",
            "us$": "usd", "미국달러": "usd", "미화": "usd", "달러화": "usd", "€": "eur", "유로화": "eur", "엔화": "jpy", "일본엔": "jpy", "위안화": "cny", "인민폐": "cny",
            "파운드": "gbp", "영국파운드": "gbp", "pound": "gbp", "£": "gbp", "캐나다달러": "cad", "c$": "cad", "호주달러": "aud", "a$": "aud",
            "뉴질랜드달러": "nzd", "nz$": "nzd", "스위스프랑": "chf", "프랑": "chf", "홍콩달러": "hkd", "hk$": "hkd", "대만달러": "twd", "nt$": "twd",
            "싱가포르달러": "sgd", "싱달러": "sgd", "s$": "sgd", "바트": "thb", "태국바트": "thb", "동": "vnd", "베트남동": "vnd", "페소": "php", "필리핀페소": "php",
            "링깃": "myr", "링기트": "myr", "루피아": "idr", "루피": "inr", "인도루피": "inr", "투그릭": "mnt", "텡게": "kzt", "루블": "rub", "디르함": "aed",
            "브루나이달러": "bnd", "파키스탄루피": "pkr", "타카": "bdt", "멕시코페소": "mxn", "헤알": "brl", "레알": "brl", "아르헨티나페소": "ars",
            "스웨덴크로나": "sek", "크로나": "sek", "덴마크크로네": "dkk", "노르웨이크로네": "nok", "포린트": "huf", "즈워티": "pln", "즐로티": "pln", "코루나": "czk",
            "사우디리얄": "sar", "카타르리얄": "qar", "셰켈": "ils", "세켈": "ils", "쿠웨이트디나르": "kwd", "요르단디나르": "jod", "바레인디나르": "bhd",
            "리라": "try", "튀르키예리라": "try", "터키리라": "try", "랜드": "zar", "이집트파운드": "egp"}
KRW_WORDS = {"krw", "원", "원화", "₩", "won"}
FX_USAGE = ("사용법: python3 rates.py                       → 한국은행 최신 주담대 평균금리·기준금리(키 없이 돼요, 하루 캐시)\n"
            "        python3 rates.py --fx usd [--amount 300000] → 한국은행 환율(매매기준율, 최근 영업일). --amount를 주면 원·만원으로 바꿔 줘요\n"
            "        통화: usd(달러)·eur(유로)·jpy(엔, 100엔당)·cny(위안)·gbp·cad·aud·nzd·chf·hkd·twd·sgd·thb·vnd(100동당)·php·myr·idr(100루피아당)·inr·mnt·kzt·rub·aed\n"
            "        ·bnd·pkr·bdt·mxn·brl·ars·sek·dkk·nok·huf·pln·czk·sar·qar·ils·jod·kwd·bhd·try(리라)·zar·egp (모두 43개)")

def latest(stat, item, cycle="M"):
    if not KEY.isascii() or not KEY.isalnum():   # 한글·빈칸이 섞이면 주소가 깨져 「접속 못 함」으로 잘못 나온다
        raise RatesError("ECOS_KEY(한국은행 인증키)에 영문·숫자 말고 다른 글자가 섞여 있어요. 키를 다시 복사하거나 ECOS_KEY를 빼고 돌려 주세요")
    today = datetime.date.today()
    if cycle == "D":   # 날마다 값: 최근 12일(영업일 10개 이하라 sample 키 10줄 안에 마지막 날이 들어온다)
        end, start = today.strftime("%Y%m%d"), (today - datetime.timedelta(days=12)).strftime("%Y%m%d")
    else:
        end, start = today.strftime("%Y%m"), (today - datetime.timedelta(days=270)).strftime("%Y%m")   # 최근 9개월 안의 마지막 값
    url = f"https://ecos.bok.or.kr/api/StatisticSearch/{KEY}/json/kr/1/10/{stat}/{cycle}/{start}/{end}/{item}"
    with urllib.request.urlopen(url, timeout=20) as r:
        j = json.loads(r.read())
    rows = (j.get("StatisticSearch") or {}).get("row") if isinstance(j, dict) else None
    if not rows:
        res = (j.get("RESULT") or {}) if isinstance(j, dict) else {}
        if res.get("CODE") == "INFO-100": raise RatesError("ECOS_KEY(한국은행 인증키)가 맞지 않아요. 키를 다시 확인하거나 ECOS_KEY를 빼고 돌려 주세요")
        raise RatesError(f"한국은행이 {'환율' if cycle == 'D' else '금리'} 자료를 주지 않았어요({res.get('MESSAGE') or '사유 없음'})")
    last = max(rows, key=lambda r: r["TIME"])
    return {"value": float(str(last["DATA_VALUE"]).replace(",", "")), ("date" if cycle == "D" else "month"): last["TIME"]}

def _read_cache(cf, valid):
    """캐시 파일 JSON(valid(j)가 참일 때만). 없거나 깨졌거나 모양이 다르면 None(새로 받는다)."""
    j = read_json(cf)
    return j if isinstance(j, dict) and valid(j) else None

def _daily(cf, valid, fetch):
    """하루 캐시. 하루 지난 캐시는 fetch()로 새로 받고, 접속이 안 되면 그 지난 값을 stale=True로 돌려준다
    (몇 달 전 고정 기본값보다 어제 조회한 값이 실제 금리·환율에 가깝다). 금리·환율 공통."""
    old = _read_cache(cf, valid)
    if old and (datetime.datetime.now().timestamp() - cf.stat().st_mtime) < 86400: return old
    try: out = fetch()
    except RatesError:
        if old: return {**old, "stale": True}
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as e:   # URLError·타임아웃은 OSError, 응답 도중 끊김은 HTTPException
        if old: return {**old, "stale": True}
        if is_cert_error(e): raise RatesError(cert_msg("한국은행")) from e
        raise RatesError("한국은행에 접속하지 못했어요. 인터넷 연결을 확인하거나 잠시 뒤 다시 해 주세요") from e
    save_cache(cf, json.dumps(out, ensure_ascii=False))
    return out

def _rates_ok(j):
    return all(isinstance(j.get(k), dict) and isinstance(j[k].get("value"), (int, float)) for k in SERIES)

def get_rates():
    """주담대 평균금리·기준금리(하루 캐시, 접속 실패 때는 지난 값 stale)."""
    return _daily(CACHE_DIR / "rates.json", _rates_ok, lambda: {k: latest(*v) for k, v in SERIES.items()})

def fx_word(word): return (word or "").strip().lower().replace(" ", "")

def fx_code(word):
    """「USD」「달러」「$」 → usd. 모르는 통화면 None."""
    w = fx_word(word)
    if w.endswith("화") and len(w) > 2 and w[:-1] in FX_ALIAS: w = w[:-1]   # 파운드화·루블화
    return w if w in FX else FX_ALIAS.get(w)

def get_fx(code):
    """통화 하나의 최근 영업일 매매기준율(하루 캐시, 접속 실패 때는 지난 값 stale)."""
    item, name, unit = FX[code]
    def fetch():
        v = latest("731Y001", item, "D"); d = v["date"]
        return {"currency": code.upper(), "name": name, "unit": unit, "krw": v["value"], "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
                "source": f"한국은행 경제통계시스템(ECOS) 원/{name} 매매기준율"}
    return _daily(CACHE_DIR / f"fx_{code}.json", lambda j: isinstance(j.get("krw"), (int, float)) and bool(j.get("date")), fetch)

def convert(fx, amount):
    """외화 금액 → 원·만원(스크립트 입력용, 만원은 반올림). 숫자는 「대략」으로 말할 것."""
    won = amount * fx["krw"] / fx["unit"]
    return {"amount": int(amount) if amount == int(amount) else amount, "won": round(won), "man_won": round(won / 10000),
            "note": f"{fx['date']} 한국은행 매매기준율 {fx['krw']:,}원(" + (f"{fx['unit']}" if fx["unit"] > 1 else "1") + f" {fx['currency']}당) 기준 대략이에요. 실제로 바꿀 때는 은행 환전 수수료만큼 달라져요"}

# 여러 나라가 같이 쓰는 이름: 그냥 「달러」는 캐나다·호주·홍콩 달러에도, 「페소」는 멕시코·아르헨티나, 「파운드」는 이집트, 「루피」는 파키스탄에도 쓴다.
# --amount에 이 말(또는 아래 FX_PICK 이름)만 있으면 --fx 통화 이름에 같은 말이 들어 있을 때 같은 통화로 본다(아니면 기본 통화로 보고 다르다고 안내)
COMMON_WORDS = {"달러": "dollar", "달러화": "dollar", "$": "dollar", "dollar": "dollar", "페소": "페소", "파운드": "파운드", "pound": "파운드", "루피": "루피"}
COMMON_DEFAULT = {"dollar": "usd", "페소": "php", "파운드": "gbp", "루피": "inr"}
# --fx에 나라 없이 넣으면 어느 나라인지 골라 달라고 한다
FX_PICK = {"리얄": "sar(사우디아라비아)·qar(카타르)", "디나르": "kwd(쿠웨이트)·jod(요르단)·bhd(바레인)",
           "크로네": "dkk(덴마크)·nok(노르웨이)"}

# 금액 뒤 통화 글자(「5만파운드」「300,000hk$」): 긴 것부터 지워야 「홍콩달러」가 「홍콩」으로 남지 않는다
CURRENCY_WORDS = sorted({*FX_ALIAS, *FX, *FX_PICK, "¥", "화"}, key=len, reverse=True)

def _small(t):
    """「5천」「2천5」「300」 → 숫자(천 단위까지). 빈 글자는 0."""
    if "천" in t:
        head, rest = t.split("천", 1)
        return float(head or 1) * 1000 + (float(rest) if rest else 0)
    return float(t) if t else 0.0

def parse_amount(text):
    """「300000」「30만」「1.5억」「5천만」「2만5천」「$300,000」 → 숫자. 못 읽으면 안내하고 끝낸다."""
    t = str(text).replace(",", "").replace("_", "").replace(" ", "").lower()
    for w in CURRENCY_WORDS: t = t.replace(w, "")
    try:
        a = 0.0
        for u, mul in (("억", 1e8), ("만", 1e4)):
            if u in t:
                head, t = t.split(u, 1)
                if not head: raise ValueError
                a += _small(head) * mul
        a += _small(t)
    except ValueError: a = float("nan")
    if not math.isfinite(a): raise SystemExit(f"--amount 값({text})을 못 읽었어요. 숫자로 넣어 주세요(예: --amount 300000 또는 30만)")
    if a <= 0: raise SystemExit(f"--amount는 0보다 큰 금액으로 넣어 주세요({text}). 예: --amount 300000 또는 30만")
    return a

def amount_currency(text):
    """--amount 글자 안의 통화(「5만 홍콩달러」→hkd). 긴 이름부터 찾고 없으면 None(¥는 엔·위안 둘 다라 안 본다)."""
    t = str(text).replace(" ", "").lower()
    for w in CURRENCY_WORDS:
        if w in t and w not in ("화", "¥"): return COMMON_WORDS.get(w) or (w if w in FX_PICK else fx_code(w))
    return None

def fx_main(argv):
    opts, i = {}, 0
    while i < len(argv):
        k = argv[i]
        if k not in ("--fx", "--amount"): usage(FX_USAGE, argv)
        if i + 1 >= len(argv): raise SystemExit(f"{k} 뒤에 값을 넣어 주세요. 예: python3 rates.py --fx usd --amount 300000")
        opts[k], i = argv[i + 1], i + 2
    if "--fx" not in opts: raise SystemExit("--amount는 --fx와 같이 써요. 예: python3 rates.py --fx usd --amount 300000")
    code = fx_code(opts["--fx"])
    if not code and opts["--fx"].strip().lower() in KRW_WORDS:
        raise SystemExit("원화는 바꿀 필요 없어요. 만원 단위로 그대로 budget.py 등에 넣어 주세요")
    w = fx_word(opts["--fx"])
    if not code and w in FX_PICK:   # 「리얄」「크로네」: 나라를 골라 달라고
        raise SystemExit(f"{opts['--fx'].strip()}{josa(w, '은', '는')} 여러 나라가 쓰는 이름이에요. {FX_PICK[w]} 중에 골라 주세요(예: python3 rates.py --fx {FX_PICK[w][:3]})")
    if not code and w in NO_BOK_FX:   # 우즈베키스탄 숨 등: 달러로 바꿔 넣으라고
        nm = NO_BOK_FX[w]
        raise SystemExit(f"{nm}{josa(nm, '은', '는')} 한국은행이 환율을 내지 않는 통화예요. 그 나라 은행 앱에서 달러로 바꾼 금액을 넣어 주세요(예: python3 rates.py --fx usd --amount 300000)")
    if not code: raise SystemExit(f"모르는 통화예요({opts['--fx']}). usd·eur·jpy·cny·gbp·cad·aud·hkd·twd·sgd·vnd 같은 세 글자 코드로 넣어 주세요(전체: python3 rates.py --help)")
    amount = parse_amount(opts["--amount"]) if "--amount" in opts else None
    other = amount_currency(opts["--amount"]) if amount is not None else None
    if other in COMMON_DEFAULT or other in FX_PICK:   # 그냥 「달러」「페소」「리얄」: --fx 통화 이름에 그 말이 들어 있으면 같은 통화
        other = None if ("달러" if other == "dollar" else other) in FX[code][1] else COMMON_DEFAULT.get(other, other)
    if other and other != code:   # --fx usd --amount 「5만 홍콩달러」: 달러로 잘못 바꾸지 않는다
        raise SystemExit(f"--fx({code})와 --amount의 통화({other})가 달라요. 예: python3 rates.py --fx {FX_PICK[other][:3] if other in FX_PICK else other} --amount {opts['--amount'].replace(' ', '')}")
    try: fx = get_fx(code)
    except RatesError as e: raise SystemExit(f"{e}. 환율 없이 계산하려면 원화 금액을 직접 물어봐 주세요")
    out = dict(fx)
    if out.get("stale"): out["stale_note"] = "한국은행에 접속하지 못해 지난번에 받아 둔 환율을 보여줘요"
    if amount is not None: out["converted"] = convert(fx, amount)
    print(json.dumps(out, ensure_ascii=False))

if __name__ == "__main__":
    sys.argv[1:] = [p for x in sys.argv[1:] for p in (x.split("=", 1) if x.startswith(("--fx=", "--amount=")) else [x])]   # --fx=usd
    if {"--fx", "--amount"} & set(sys.argv[1:]) and not {"-h", "--help"} & set(sys.argv[1:]):
        fx_main(sys.argv[1:]); sys.exit(0)
    if len(sys.argv) > 1:   # 금리는 옵션이 없어 --help 등은 사용법만
        rest = sys.argv[1:]
        cur = next((x for x in rest if not x.startswith("-") and fx_code(x)), None)
        if cur:   # 'rates.py usd'처럼 --fx를 빠뜨림
            raise SystemExit(f"환율은 통화 앞에 --fx를 붙여 주세요. 예: python3 rates.py --fx {cur}")
        if not {"-h", "--help"} & set(rest):
            unknown_opts([x.split("=")[0] for x in rest], ("--fx", "--amount"), "python3 rates.py --fx usd --amount 300000")
        usage(FX_USAGE)
    try:
        r = get_rates()
        if r.get("stale"): r["stale_note"] = "한국은행에 접속하지 못해 지난번에 받아 둔 금리를 보여줘요"
        print(json.dumps(r, ensure_ascii=False))
    except RatesError as e:
        raise SystemExit(f"{e}. 예산 계산은 금리를 못 받아도 기본값으로 돌아가요")
