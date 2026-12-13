"""한국은행 ECOS: 최신 주택담보대출 평균금리(신규취급) + 기준금리. 키 없으면 공개 sample 키 사용.
usage: python3 rates.py"""
import json, os, datetime, urllib.request
from common import CACHE_DIR

KEY = os.environ.get("ECOS_KEY", "sample")
SERIES = {"mortgage": ("121Y006", "BECBLA0302"), "base": ("722Y001", "0101000")}

def latest(stat, item):
    end = datetime.date.today().strftime("%Y%m")
    d = datetime.date.today() - datetime.timedelta(days=270)
    start = d.strftime("%Y%m")
    url = f"https://ecos.bok.or.kr/api/StatisticSearch/{KEY}/json/kr/1/10/{stat}/M/{start}/{end}/{item}"
    with urllib.request.urlopen(url, timeout=20) as r:
        rows = json.loads(r.read())["StatisticSearch"]["row"]
    last = rows[-1]
    return {"value": float(last["DATA_VALUE"]), "month": last["TIME"]}

def get_rates():
    cf = CACHE_DIR / "rates.json"
    if cf.exists() and (datetime.datetime.now().timestamp() - cf.stat().st_mtime) < 86400:
        return json.loads(cf.read_text())
    out = {k: latest(*v) for k, v in SERIES.items()}
    CACHE_DIR.mkdir(parents=True, exist_ok=True); cf.write_text(json.dumps(out))
    return out

if __name__ == "__main__":
    try: print(json.dumps(get_rates(), ensure_ascii=False))
    except Exception as e:
        raise SystemExit(f"한국은행 금리를 못 가져왔어요({type(e).__name__}). 인터넷 연결과 ECOS_KEY(넣었다면)를 확인하거나 잠시 뒤 다시 해 주세요. "
                         "예산 계산은 금리를 못 받아도 기본값으로 돌아가요")
