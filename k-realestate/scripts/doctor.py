"""처음 설치 점검: 파이썬 버전, 인증키 파일, API별 활용신청(승인) 상태, 한국은행 금리를 한 번에 본다.
usage: python3 doctor.py            # API마다 1건씩만 불러 본다(캐시 안 씀, 하루 한도에 거의 영향 없음)
       python3 doctor.py --offline  # 인터넷 없이 파이썬·키 파일·지역 코드만"""
import json, os, pathlib, sys
import common
from common import KEY_FILE, DATA_DIR, CACHE_DIR, API_NAMES
from rt import EP, months_back
from subscription import DETAIL, CMPET

def api_checks():
    """(필수 여부, API_NAMES 키, 주소, 최소 요청 인자) 목록."""
    ym = months_back(2)[1]   # 지난달(이번 달은 아직 신고가 적다)
    rt = {"LAWD_CD": "11110", "DEAL_YMD": ym, "numOfRows": 1, "pageNo": 1, "_type": "json"}
    od = {"page": 1, "perPage": 1}
    return [(True, "RTMSDataSvcAptTradeDev", EP["trade"], rt), (True, "RTMSDataSvcAptRent", EP["rent"], rt),
            (True, "ApplyhomeInfoDetailSvc", DETAIL, od), (True, "ApplyhomeInfoCmpetRtSvc", CMPET, od),
            (False, "RTMSDataSvcOffiTrade", EP["offi"], rt), (False, "RTMSDataSvcSilvTrade", EP["silv"], rt)]

def key_problems(text):
    """키 파일 내용에서 흔한 붙여넣기 실수를 찾는다. 문제 없으면 빈 목록."""
    t = text.strip()
    if not t: return ["키 파일이 비어 있어요. 마이페이지 → 개인 API 인증키를 다시 복사해 저장해 주세요"]
    out = []
    if len(t.splitlines()) > 1: out.append("키 파일에 줄이 여러 개예요. 인증키 한 줄만 남겨 주세요")
    if t[0] in "\"'" or t[-1] in "\"'": out.append("키 앞뒤에 따옴표가 붙어 있어요. 따옴표를 지워 주세요")
    c = common.clean_key(t)   # 「Encoding <키>」처럼 키 덩어리를 골라낼 수 있으면 스크립트는 그대로 돌아가니 막지 않는다
    if " " in c or "\t" in c: out.append("키 중간에 빈칸이 있어요. 다시 복사해 붙여 넣어 주세요")
    if any(ord(x) > 127 for x in c): out.append("키에 한글이나 특수문자가 섞여 있어요. 키만 다시 복사해 주세요")
    if not out and len(t) < 40: out.append(f"키가 너무 짧아요({len(t)}글자). 끝까지 복사됐는지 확인해 주세요")
    return out

def key_check():
    """(통과 여부, 한 줄): 환경변수 DATA_GO_KR_KEY가 있으면 그것, 없으면 키 파일."""
    if os.environ.get("DATA_GO_KR_KEY"):
        where, probs = "환경변수 DATA_GO_KR_KEY", key_problems(os.environ["DATA_GO_KR_KEY"])
    elif KEY_FILE.exists() or KEY_FILE.parent.is_file():   # 폴더 자리에 파일이 있으면 read_key_file이 그 안내를 준다
        try: where, probs = str(KEY_FILE), key_problems(common.read_key_file())
        except SystemExit as e: return False, str(e)
    else:
        return False, f"인증키 파일이 없어요({KEY_FILE}). data.go.kr 마이페이지 → 개인 API 인증키를 복사해 이 파일에 한 줄로 저장해 주세요. 아직 키가 없으면 회원가입 → 필수 API 4개 활용신청부터 해요(README 설치 2단계, 스킬 안 rules/setup.md에도 있어요)"
    return not probs, f"인증키: {where}" + ("" if not probs else " - " + " / ".join(probs))

def skill_check(skill_dir=None, claude_dir=None):
    """(통과 여부, 한 줄): Claude Code가 이 스킬을 찾을 수 있는 자리에 있는지.
    Claude는 <claude 폴더>/skills/<폴더>/SKILL.md만 찾아서, 한 겹 더 들어가거나 받은 폴더에서만 돌리면 스킬이 안 잡힌다."""
    skill_dir = pathlib.Path(skill_dir or pathlib.Path(os.path.abspath(__file__)).parent.parent)
    skills = pathlib.Path(claude_dir or os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude") / "skills"
    if skill_dir.parent.name == "skills":
        return True, f"스킬 위치({skill_dir})"
    if "skills" in skill_dir.parts:
        parts = skill_dir.parts
        top = pathlib.Path(*parts[:len(parts) - parts[::-1].index("skills") + 1])   # skills 바로 아래 잘못 들어간 폴더
        return False, (f"스킬 폴더가 한 겹 더 들어가 있어요({skill_dir}). Claude는 skills 바로 아래 폴더의 SKILL.md만 찾아요. "
                       f"{top} 폴더를 지우고 받은 폴더 안의 k-realestate만 {top.parent}에 다시 복사해 주세요(README 업데이트 순서)")
    if (skills / "k-realestate" / "SKILL.md").exists():
        return True, f"스킬 설치({skills / 'k-realestate'})"
    return False, (f"아직 Claude 스킬 폴더에 없어요({skills / 'k-realestate'}). 받은 폴더 안의 k-realestate를 "
                   f"{skills}에 복사해 주세요(README 설치 1단계)")

KEY_ROW = 1   # local_checks에서 인증키 줄의 자리(main이 API 확인 여부를 정할 때 쓴다)

def local_checks():
    """(통과 여부, 한 줄) 목록. 인터넷 없이 본다."""
    rows = []
    v = sys.version_info
    rows.append((v >= (3, 9), f"파이썬 {v.major}.{v.minor}" + ("" if v >= (3, 9) else " - 3.9 이상이 필요해요. python.org에서 새로 설치해 주세요")))
    rows.append(key_check())
    sgg = DATA_DIR / "sgg.json"
    rows.append((sgg.exists(), "지역 코드(data/sgg.json)" + ("" if sgg.exists() else " - 파일이 없어요. 스킬 폴더를 통째로 다시 복사해 주세요")))
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True); ok = os.access(CACHE_DIR, os.W_OK)
    except OSError: ok = False
    rows.append((ok, f"캐시 폴더({CACHE_DIR})" + ("" if ok else " - 쓸 수 없어요. 폴더 권한을 확인해 주세요")))
    rows.append(skill_check())
    return rows

DENIED = "활용신청이 안 됐거나 승인 대기 중이에요. data.go.kr에서 이 이름으로 검색해 「활용신청」을 눌러 주세요"

def try_api(url, params):
    """API 하나를 1번만 불러 본다. 통과면 None, 키 거절이면 DENIED, 그 밖엔 사용자용 한 줄."""
    try: text = common._get(url, params, retries=1)
    except SystemExit as e: return DENIED if str(e) == common.key_error(url) else str(e)
    try: json.loads(text)
    except ValueError: return "응답을 읽지 못했어요(점검 중일 수 있어요). 잠시 뒤 다시 해 주세요"
    return None

def api_status(need):
    """API마다 1건씩 불러 「통과/안 됨」 줄을 찍고, 안 되는 필수 API는 need에 더한다.
    → 나머지 API까지 못 본 이유(인터넷 끊김·한도) 또는 None."""
    denied, checks = 0, api_checks()
    for i, (required, name, url, params) in enumerate(checks):
        err = try_api(url, params)
        label = API_NAMES[name] + ("" if required else " (선택)")
        print(("통과  " if not err else "안 됨 ") + label + ("" if not err else f" - {err}"))
        if err and required: need.append(label)
        denied += err == DENIED
        if err and ("접속하지 못했어요" in err or "한도" in err or "인증서" in err):   # 같은 이유로 나머지도 실패한다
            if checks[i + 1:]: print(f"     → 나머지 {len(checks) - i - 1}개 API는 같은 이유로 확인하지 못했어요. 원인을 고친 뒤 다시 돌려 주세요")
            return err
    if denied == len(checks):
        print("     → 전부 거절됐어요. 방금 활용신청했다면 승인이 반영되는 1~2시간 뒤 다시 돌려 보세요. "
              "그 뒤에도 전부 거절되면 키가 틀린 거라 마이페이지 → 개인 API 인증키를 다시 복사해 저장해 주세요")
    return None

def rates_line():
    """한국은행 금리 한 줄. 안 돼도 예산 계산은 기본 금리로 돈다."""
    from rates import get_rates, RatesError
    try: r = get_rates()
    except RatesError as e:
        print(f"안 됨 한국은행 금리 - {e}. 예산 계산은 기본 금리로 돌아가요"); return
    m = r["mortgage"]
    print(f"통과  한국은행 금리 (주담대 평균 {m['value']}%, {m['month'][:4]}년 {int(m['month'][4:])}월 신규 대출 기준"
          + (", 접속이 안 돼 지난번에 받아 둔 값" if r.get("stale") else "") + ")")

def main(argv):
    offline = "--offline" in argv
    if any(a not in ("--offline",) for a in argv):
        common.usage("사용법: python3 doctor.py [--offline]")
    rows = local_checks()
    for ok, msg in rows: print(("통과  " if ok else "안 됨 ") + msg)
    key_ok, blocked = rows[KEY_ROW][0], None   # blocked: 인터넷 끊김·한도처럼 나머지 API도 못 보는 이유
    need = [msg for ok, msg in rows if not ok]
    if offline:
        print("\n(--offline: API 승인 상태는 보지 않았어요)")
    elif not key_ok:
        print("\n인증키부터 고친 뒤 다시 돌리면 API별 승인 상태를 볼 수 있어요")
    else:
        print("\nAPI 활용신청 상태 (각 1건씩 불러 봄)")
        blocked = api_status(need)
        rates_line()
    print()
    if need: print(f"고칠 것 {len(need)}개: 위에서 「안 됨」 줄의 안내대로 해 주세요." + (" 활용신청 직후면 1~2시간 뒤 다시 돌려 보세요" if key_ok and not offline and not blocked else ""))
    elif offline: print("여기까지는 다 됐어요. 인터넷이 되는 곳에서 python3 doctor.py로 API 승인까지 확인해 주세요")
    else: print("다 됐어요. Claude Code를 새로 열고 「집 사고 싶어」라고 말해 보세요")
    return 1 if need else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
