"""처음 설치 점검: 파이썬 버전, 인증키 파일, API별 활용신청(승인) 상태, 한국은행 금리를 한 번에 본다.
usage: python3 doctor.py            # API마다 1건씩만 불러 본다(캐시 안 씀, 하루 한도에 거의 영향 없음)
       python3 doctor.py --offline  # 인터넷 없이 파이썬·키 파일·지역 코드만"""
import datetime, json, os, sys
import common
from common import KEY_FILE, DATA_DIR, CACHE_DIR, API_NAMES

RT = "https://apis.data.go.kr/1613000"
OD = "https://api.odcloud.kr/api"
def _last_month():
    d = datetime.date.today().replace(day=1) - datetime.timedelta(days=1)
    return d.strftime("%Y%m")

def api_checks():
    """(필수 여부, API_NAMES 키, 주소, 최소 요청 인자) 목록."""
    ym = _last_month()
    rt = {"LAWD_CD": "11110", "DEAL_YMD": ym, "numOfRows": 1, "pageNo": 1, "_type": "json"}
    od = {"page": 1, "perPage": 1}
    return [(True, "RTMSDataSvcAptTradeDev", f"{RT}/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev", rt),
            (True, "RTMSDataSvcAptRent", f"{RT}/RTMSDataSvcAptRent/getRTMSDataSvcAptRent", rt),
            (True, "ApplyhomeInfoDetailSvc", f"{OD}/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail", od),
            (True, "ApplyhomeInfoCmpetRtSvc", f"{OD}/ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet", od),
            (False, "RTMSDataSvcOffiTrade", f"{RT}/RTMSDataSvcOffiTrade/getRTMSDataSvcOffiTrade", rt),
            (False, "RTMSDataSvcSilvTrade", f"{RT}/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade", rt)]

def key_problems(text):
    """키 파일 내용에서 흔한 붙여넣기 실수를 찾는다. 문제 없으면 빈 목록."""
    t = text.strip()
    if not t: return ["키 파일이 비어 있어요. 마이페이지 → 개인 API 인증키를 다시 복사해 저장해 주세요"]
    out = []
    if len(t.splitlines()) > 1: out.append("키 파일에 줄이 여러 개예요. 인증키 한 줄만 남겨 주세요")
    if t[0] in "\"'" or t[-1] in "\"'": out.append("키 앞뒤에 따옴표가 붙어 있어요. 따옴표를 지워 주세요")
    if " " in t or "\t" in t: out.append("키 중간에 빈칸이 있어요. 다시 복사해 붙여 넣어 주세요")
    if any(ord(c) > 127 for c in t): out.append("키에 한글이나 특수문자가 섞여 있어요. 키만 다시 복사해 주세요")
    if not out and len(t) < 40: out.append(f"키가 너무 짧아요({len(t)}글자). 끝까지 복사됐는지 확인해 주세요")
    return out

def local_checks():
    """(통과 여부, 한 줄) 목록. 인터넷 없이 본다."""
    rows = []
    v = sys.version_info
    rows.append((v >= (3, 9), f"파이썬 {v.major}.{v.minor}" + ("" if v >= (3, 9) else " - 3.9 이상이 필요해요. python.org에서 새로 설치해 주세요")))
    if os.environ.get("DATA_GO_KR_KEY"):
        probs = key_problems(os.environ["DATA_GO_KR_KEY"])
        rows.append((not probs, "인증키: 환경변수 DATA_GO_KR_KEY" + ("" if not probs else " - " + " / ".join(probs))))
    elif KEY_FILE.exists():
        probs = key_problems(KEY_FILE.read_text(encoding="utf-8-sig"))
        rows.append((not probs, f"인증키: {KEY_FILE}" + ("" if not probs else " - " + " / ".join(probs))))
    else:
        rows.append((False, f"인증키 파일이 없어요({KEY_FILE}). README 설치 2단계 4번대로 저장해 주세요"))
    sgg = DATA_DIR / "sgg.json"
    rows.append((sgg.exists(), "지역 코드(data/sgg.json)" + ("" if sgg.exists() else " - 파일이 없어요. 스킬 폴더를 통째로 다시 복사해 주세요")))
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True); ok = os.access(CACHE_DIR, os.W_OK)
    except OSError: ok = False
    rows.append((ok, f"캐시 폴더({CACHE_DIR})" + ("" if ok else " - 쓸 수 없어요. 폴더 권한을 확인해 주세요")))
    return rows

DENIED = "활용신청이 안 됐거나 승인 대기 중이에요. data.go.kr에서 이 이름으로 검색해 「활용신청」을 눌러 주세요"

def try_api(url, params):
    """API 하나를 1번만 불러 본다. 통과면 None, 키 거절이면 DENIED, 그 밖엔 사용자용 한 줄."""
    try: text = common._get(url, params, retries=1)
    except SystemExit as e: return DENIED if str(e) == common.key_error(url) else str(e)
    try: json.loads(text)
    except ValueError: return "응답을 읽지 못했어요(점검 중일 수 있어요). 잠시 뒤 다시 해 주세요"
    return None

def main(argv):
    offline = "--offline" in argv
    if any(a not in ("--offline",) for a in argv):
        raise SystemExit("사용법: python3 doctor.py [--offline]")
    rows = local_checks()
    for ok, msg in rows: print(("통과  " if ok else "안 됨 ") + msg)
    key_ok, blocked = rows[1][0], None
    need = [msg for ok, msg in rows if not ok]
    if offline:
        print("\n(--offline: API 승인 상태는 보지 않았어요)")
    elif not key_ok:
        print("\n인증키부터 고친 뒤 다시 돌리면 API별 승인 상태를 볼 수 있어요")
    else:
        print("\nAPI 활용신청 상태 (각 1건씩 불러 봄)")
        denied, blocked, checks = 0, None, api_checks()
        for i, (required, name, url, params) in enumerate(checks):
            err = try_api(url, params)
            label = f"{API_NAMES[name]}" + ("" if required else " (선택)")
            print(("통과  " if not err else "안 됨 ") + label + ("" if not err else f" - {err}"))
            if err and required: need.append(label)
            denied += err == DENIED
            if err and ("접속하지 못했어요" in err or "한도" in err):   # 같은 이유로 나머지도 실패한다
                blocked = err
                if checks[i + 1:]: print(f"     → 나머지 {len(checks) - i - 1}개 API는 같은 이유로 확인하지 못했어요. 원인을 고친 뒤 다시 돌려 주세요")
                break
        if denied == len(api_checks()):
            print("     → 전부 거절됐어요. 활용신청을 했다면 키가 틀렸을 수 있어요. 마이페이지 → 개인 API 인증키를 다시 복사해 저장해 주세요")
        try:
            from rates import get_rates, RatesError
            r = get_rates(); print(f"통과  한국은행 금리 (주담대 평균 {r['mortgage']['value']}%, {r['mortgage']['month'][:4]}년 {int(r['mortgage']['month'][4:])}월 신규 대출 기준)")
        except RatesError as e:
            print(f"안 됨 한국은행 금리 - {e}. 예산 계산은 기본 금리로 돌아가요")
    print()
    if need: print(f"고칠 것 {len(need)}개: 위에서 「안 됨」 줄의 안내대로 해 주세요." + (" 활용신청 직후면 1~2시간 뒤 다시 돌려 보세요" if key_ok and not offline and not blocked else ""))
    else: print("다 됐어요. Claude Code를 새로 열고 「집 사고 싶어」라고 말해 보세요")
    return 1 if need else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
