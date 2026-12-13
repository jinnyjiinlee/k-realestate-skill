"""한국은행 ECOS: 최신 주택담보대출 평균금리(신규취급) + 기준금리, 환율(매매기준율). 키 없으면 공개 sample 키 사용.
usage: python3 rates.py | python3 rates.py --fx usd [--amount 300000]"""
import json, os, sys, datetime, http.client, urllib.request
from common import CACHE_DIR, clean_key, save_cache, usage

KEY = clean_key(os.environ.get("ECOS_KEY") or "") or "sample"   # 빈 값·따옴표·앞뒤 빈칸은 걸러 낸다
class RatesError(Exception): pass

SERIES = {"mortgage": ("121Y006", "BECBLA0302"), "base": ("722Y001", "0101000")}
# 환율: 731Y001 주요국 통화의 대원화 환율(매매기준율, 날마다). 엔은 100엔당 값이라 unit=100
FX = {"usd": ("0000001", "미국 달러", 1), "eur": ("0000003", "유로", 1), "jpy": ("0000002", "일본 엔", 100), "cny": ("0000053", "중국 위안", 1)}
FX_ALIAS = {"달러": "usd", "$": "usd", "dollar": "usd", "유로": "eur", "euro": "eur", "엔": "jpy", "yen": "jpy", "위안": "cny", "yuan": "cny", "rmb": "cny",
            "us$": "usd", "미국달러": "usd", "미화": "usd", "달러화": "usd", "€": "eur", "유로화": "eur", "엔화": "jpy", "일본엔": "jpy", "위안화": "cny", "인민폐": "cny"}
KRW_WORDS = {"krw", "원", "원화", "₩", "won"}
FX_USAGE = ("사용법: python3 rates.py                       → 한국은행 최신 주담대 평균금리·기준금리(키 없이 돼요, 하루 캐시)\n"
            "        python3 rates.py --fx usd [--amount 300000] → 한국은행 환율(매매기준율, 최근 영업일). --amount를 주면 원·만원으로 바꿔 줘요\n"
            "        통화: usd(달러)·eur(유로)·jpy(엔, 100엔당)·cny(위안)")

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

def _cached(cf):
    """캐시 파일의 금리(모양이 맞을 때만). 깨졌으면 None."""
    try: j = json.loads(cf.read_text(encoding="utf-8"))
    except (ValueError, OSError): return None
    ok = isinstance(j, dict) and all(isinstance(j.get(k), dict) and isinstance(j[k].get("value"), (int, float)) for k in SERIES)
    return j if ok else None

def get_rates():
    """하루 캐시. 하루 지난 캐시는 새로 받고, 접속이 안 되면 그 지난 값을 stale=True로 돌려준다
    (몇 달 전 고정 기본값보다 어제 조회한 값이 실제 금리에 가깝다)."""
    cf = CACHE_DIR / "rates.json"
    old = _cached(cf) if cf.exists() else None   # 깨진 캐시는 무시하고 새로 받는다
    if old and (datetime.datetime.now().timestamp() - cf.stat().st_mtime) < 86400: return old
    try: out = {k: latest(*v) for k, v in SERIES.items()}
    except RatesError:
        if old: return {**old, "stale": True}
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as e:   # URLError·타임아웃은 OSError, 응답 도중 끊김은 HTTPException
        if old: return {**old, "stale": True}
        raise RatesError("한국은행에 접속하지 못했어요. 인터넷 연결을 확인하거나 잠시 뒤 다시 해 주세요") from e
    save_cache(cf, json.dumps(out))
    return out

def fx_code(word):
    """「USD」「달러」「$」 → usd. 모르는 통화면 None."""
    w = (word or "").strip().lower()
    return w if w in FX else FX_ALIAS.get(w)

def get_fx(code):
    """통화 하나의 최근 영업일 매매기준율(하루 캐시, 접속 실패 때는 지난 값 stale)."""
    item, name, unit = FX[code]
    cf = CACHE_DIR / f"fx_{code}.json"
    try: old = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else None
    except (ValueError, OSError): old = None
    if not (isinstance(old, dict) and isinstance(old.get("krw"), (int, float)) and old.get("date")): old = None
    if old and (datetime.datetime.now().timestamp() - cf.stat().st_mtime) < 86400: return old
    try: v = latest("731Y001", item, "D")
    except RatesError:
        if old: return {**old, "stale": True}
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as e:
        if old: return {**old, "stale": True}
        raise RatesError("한국은행에 접속하지 못했어요. 인터넷 연결을 확인하거나 잠시 뒤 다시 해 주세요") from e
    d = v["date"]
    out = {"currency": code.upper(), "name": name, "unit": unit, "krw": v["value"], "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
           "source": f"한국은행 경제통계시스템(ECOS) 원/{name} 매매기준율"}
    save_cache(cf, json.dumps(out, ensure_ascii=False))
    return out

def convert(fx, amount):
    """외화 금액 → 원·만원(스크립트 입력용, 만원은 반올림). 숫자는 「대략」으로 말할 것."""
    won = amount * fx["krw"] / fx["unit"]
    return {"amount": int(amount) if amount == int(amount) else amount, "won": round(won), "man_won": round(won / 10000),
            "note": f"{fx['date']} 한국은행 매매기준율 {fx['krw']:,}원(" + (f"{fx['unit']}" if fx["unit"] > 1 else "1") + f" {fx['currency']}당) 기준 대략이에요. 실제로 바꿀 때는 은행 환전 수수료만큼 달라져요"}

def _small(t):
    """「5천」「2천5」「300」 → 숫자(천 단위까지). 빈 글자는 0."""
    if "천" in t:
        head, rest = t.split("천", 1)
        return float(head or 1) * 1000 + (float(rest) if rest else 0)
    return float(t) if t else 0.0

def parse_amount(text):
    """「300000」「30만」「1.5억」「5천만」「2만5천」「$300,000」 → 숫자. 못 읽으면 안내하고 끝낸다."""
    t = str(text).replace(",", "").replace("_", "").replace(" ", "").lower()
    for w in ("$", "€", "¥", "달러", "유로", "엔", "위안", "usd", "eur", "jpy", "cny"): t = t.replace(w, "")
    try:
        a = 0.0
        for u, mul in (("억", 1e8), ("만", 1e4)):
            if u in t:
                head, t = t.split(u, 1)
                if not head: raise ValueError
                a += _small(head) * mul
        a += _small(t)
    except ValueError: a = float("nan")
    if a == a and a != float("inf") and a <= 0: raise SystemExit(f"--amount는 0보다 큰 금액으로 넣어 주세요({text}). 예: --amount 300000 또는 30만")
    if not (a == a) or a == float("inf"): raise SystemExit(f"--amount 값({text})을 못 읽었어요. 숫자로 넣어 주세요(예: --amount 300000 또는 30만)")
    return a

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
    if not code: raise SystemExit(f"모르는 통화예요({opts['--fx']}). usd·eur·jpy·cny 중 하나로 넣어 주세요")
    amount = parse_amount(opts["--amount"]) if "--amount" in opts else None
    try: fx = get_fx(code)
    except RatesError as e: raise SystemExit(f"{e}. 환율 없이 계산하려면 원화 금액을 직접 물어봐 주세요")
    out = dict(fx)
    if out.get("stale"): out["stale_note"] = "한국은행에 접속하지 못해 지난번에 받아 둔 환율을 보여줘요"
    if amount is not None: out["converted"] = convert(fx, amount)
    print(json.dumps(out, ensure_ascii=False))

if __name__ == "__main__":
    if {"--fx", "--amount"} & set(sys.argv[1:]) and not {"-h", "--help"} & set(sys.argv[1:]):
        fx_main(sys.argv[1:]); sys.exit(0)
    if len(sys.argv) > 1:   # 금리는 옵션이 없어 --help 등은 사용법만
        usage(FX_USAGE)
    try:
        r = get_rates()
        if r.get("stale"): r["stale_note"] = "한국은행에 접속하지 못해 지난번에 받아 둔 금리를 보여줘요"
        print(json.dumps(r, ensure_ascii=False))
    except RatesError as e:
        raise SystemExit(f"{e}. 예산 계산은 금리를 못 받아도 기본값으로 돌아가요")
