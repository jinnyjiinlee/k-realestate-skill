"""공통: 키 읽기, 공공데이터 호출(재시도·캐시), 경로."""
import json, os, pathlib, time, urllib.parse, urllib.request, hashlib

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"
CACHE_DIR = pathlib.Path.home() / ".cache" / "k-realestate"
KEY_FILE = pathlib.Path.home() / ".config" / "k-realestate" / "data_go_kr.key"

def service_key():
    k = os.environ.get("DATA_GO_KR_KEY") or (KEY_FILE.read_text().strip() if KEY_FILE.exists() else "")
    if not k:
        raise SystemExit("공공데이터포털 인증키가 없어요. ~/.config/k-realestate/data_go_kr.key 에 넣거나 "
                         "DATA_GO_KR_KEY 환경변수로 주세요. (발급: data.go.kr → 마이페이지 → 개인 API 인증키)")
    return k

def _get(url, params, retries=3):
    q = urllib.parse.urlencode({"serviceKey": service_key(), **params}, safe="%")
    for i in range(retries):
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                return r.read().decode("utf-8")
        except Exception:
            if i == retries - 1: raise
            time.sleep(2 * (i + 1))

def call_json(url, params, cache_days=None):
    """cache_days가 있으면 그 기간 동안 로컬 캐시 사용(지난달 실거래처럼 안 바뀌는 데이터)."""
    key = hashlib.md5((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    cf = CACHE_DIR / f"{key}.json"
    if cache_days and cf.exists() and time.time() - cf.stat().st_mtime < cache_days * 86400:
        return json.loads(cf.read_text())
    text = _get(url, params)
    data = json.loads(text)
    if cache_days:
        CACHE_DIR.mkdir(parents=True, exist_ok=True); cf.write_text(text)
    return data
