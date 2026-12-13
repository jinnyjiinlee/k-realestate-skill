"""공통: 키 읽기, 공공데이터 호출(재시도·캐시), 경로."""
import json, os, pathlib, time, urllib.error, urllib.parse, urllib.request, hashlib

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"
CACHE_DIR = pathlib.Path.home() / ".cache" / "k-realestate"
KEY_FILE = pathlib.Path.home() / ".config" / "k-realestate" / "data_go_kr.key"

def service_key():
    k = os.environ.get("DATA_GO_KR_KEY") or (KEY_FILE.read_text(encoding="utf-8-sig").strip() if KEY_FILE.exists() else "")
    if not k:
        raise SystemExit("공공데이터포털 인증키가 없어요. ~/.config/k-realestate/data_go_kr.key 에 넣거나 "
                         "DATA_GO_KR_KEY 환경변수로 주세요. (발급: data.go.kr → 마이페이지 → 개인 API 인증키)")
    return k

API_NAMES = {"RTMSDataSvcAptTradeDev": "아파트 매매 실거래가 상세 자료", "RTMSDataSvcAptRent": "아파트 전월세 실거래가 자료",
             "RTMSDataSvcOffiTrade": "오피스텔 매매 실거래가 자료", "RTMSDataSvcSilvTrade": "아파트 분양권전매 실거래가 자료",
             "ApplyhomeInfoDetailSvc": "청약홈 분양정보 조회 서비스", "ApplyhomeInfoCmpetRtSvc": "청약홈 청약접수 경쟁률 및 특별공급 신청현황 조회 서비스",
             "StanReginCd": "법정동코드"}

def key_error(url):
    """인증키가 거절됐을 때 사용자에게 보여줄 한 줄."""
    name = next((v for k, v in API_NAMES.items() if k in url), "해당 API")
    return (f"공공데이터포털이 인증키를 받아주지 않았어요. data.go.kr에서 「{name}」 활용신청을 했는지 확인해 주세요. "
            "신청 직후 1~2시간은 승인이 반영 안 될 수 있어요. 키는 마이페이지 → 개인 API 인증키에서 다시 복사해 넣으면 돼요")

def _get(url, params, retries=3):
    q = urllib.parse.urlencode({"serviceKey": service_key(), **params}, safe="%")
    for i in range(retries):
        last = i == retries - 1
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                text = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403): raise SystemExit(key_error(url))
            if last: raise SystemExit(f"공공데이터포털이 지금 응답하지 않아요(HTTP {e.code}). 잠시 뒤 다시 해 주세요")
        except (urllib.error.URLError, OSError):
            if last: raise SystemExit("공공데이터포털에 접속하지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요")
        else:
            if "SERVICE_KEY_IS_NOT_REGISTERED" in text or "SERVICE ERROR" in text[:300]: raise SystemExit(key_error(url))
            return text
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
