"""한국은행 ECOS: 최신 주택담보대출 평균금리(신규취급) + 기준금리. 키 없으면 공개 sample 키 사용.
usage: python3 rates.py"""
import json, os, sys, datetime, http.client, urllib.request
from common import CACHE_DIR, clean_key, save_cache, usage

KEY = clean_key(os.environ.get("ECOS_KEY") or "") or "sample"   # 빈 값·따옴표·앞뒤 빈칸은 걸러 낸다
class RatesError(Exception): pass

SERIES = {"mortgage": ("121Y006", "BECBLA0302"), "base": ("722Y001", "0101000")}

def latest(stat, item):
    if not KEY.isascii() or not KEY.isalnum():   # 한글·빈칸이 섞이면 주소가 깨져 「접속 못 함」으로 잘못 나온다
        raise RatesError("ECOS_KEY(한국은행 인증키)에 영문·숫자 말고 다른 글자가 섞여 있어요. 키를 다시 복사하거나 ECOS_KEY를 빼고 돌려 주세요")
    today = datetime.date.today()
    end, start = today.strftime("%Y%m"), (today - datetime.timedelta(days=270)).strftime("%Y%m")   # 최근 9개월 안의 마지막 값
    url = f"https://ecos.bok.or.kr/api/StatisticSearch/{KEY}/json/kr/1/10/{stat}/M/{start}/{end}/{item}"
    with urllib.request.urlopen(url, timeout=20) as r:
        j = json.loads(r.read())
    rows = (j.get("StatisticSearch") or {}).get("row") if isinstance(j, dict) else None
    if not rows:
        res = (j.get("RESULT") or {}) if isinstance(j, dict) else {}
        if res.get("CODE") == "INFO-100": raise RatesError("ECOS_KEY(한국은행 인증키)가 맞지 않아요. 키를 다시 확인하거나 ECOS_KEY를 빼고 돌려 주세요")
        raise RatesError(f"한국은행이 금리 자료를 주지 않았어요({res.get('MESSAGE') or '사유 없음'})")
    last = rows[-1]
    return {"value": float(last["DATA_VALUE"]), "month": last["TIME"]}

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

if __name__ == "__main__":
    if len(sys.argv) > 1:   # 옵션이 없는 스크립트라 --help 등은 사용법만
        usage("사용법: python3 rates.py   → 한국은행 최신 주담대 평균금리·기준금리(키 없이 돼요, 하루 캐시)")
    try:
        r = get_rates()
        if r.get("stale"): r["stale_note"] = "한국은행에 접속하지 못해 지난번에 받아 둔 금리를 보여줘요"
        print(json.dumps(r, ensure_ascii=False))
    except RatesError as e:
        raise SystemExit(f"{e}. 예산 계산은 금리를 못 받아도 기본값으로 돌아가요")
