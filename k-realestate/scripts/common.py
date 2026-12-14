"""공통: 키 읽기, 공공데이터 호출(재시도·캐시), 경로."""
import argparse, datetime, difflib, hashlib, http.client, json, math, os, pathlib, re, shlex, ssl, sys, time, urllib.error, urllib.parse, urllib.request

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = SKILL_DIR / "data"
CACHE_DIR = pathlib.Path.home() / ".cache" / "k-realestate"
KEY_FILE = pathlib.Path.home() / ".config" / "k-realestate" / "data_go_kr.key"

STOPPED_MSG = "중간에 멈췄어요. 같은 명령을 다시 실행하면 이미 받은 자료는 저장본으로 빨리 이어져요"

def _excepthook(kind, value, tb, _orig=sys.excepthook):
    """Ctrl+C로 멈추면 파이썬 오류 덩어리(Traceback) 대신 한 줄. 다른 오류는 그대로(고칠 때 필요)."""
    if issubclass(kind, KeyboardInterrupt): print("\n" + STOPPED_MSG, file=sys.stderr); return
    _orig(kind, value, tb)

sys.excepthook = _excepthook   # 스크립트가 모두 common을 불러오니 여기 한 곳에서 건다

def clean_key(raw):
    """붙여넣기 실수를 너그럽게: 앞뒤 빈칸·따옴표, 'serviceKey=' 머리, 빈 줄을 걷어낸 첫 줄."""
    lines = [l.strip() for l in str(raw).splitlines() if l.strip()]
    k = lines[0] if lines else ""
    if k.lower().startswith("servicekey="): k = k[len("servicekey="):]
    k = k.strip().strip("\"'").strip()
    if re.search(r"\s|[^\x00-\x7f]", k):   # 「Encoding <키>」·「일반 인증키 <키>」·키 두 개·끝에 붙은 「。」 → 키처럼 생긴 첫 덩어리
        m = re.search(r"[A-Za-z0-9%+/=]{40,}", k)
        if m: k = m.group(0)
    return k

def read_key_file(path=None):
    """키 파일 글자. 메모장이 UTF-16으로 저장했거나 읽을 수 없는 파일이면 사용자용 한 줄로 SystemExit."""
    path = pathlib.Path(path or KEY_FILE)
    if path.parent.is_file():   # 키를 ~/.config/k-realestate 라는 파일 하나에 적어 둔 실수
        raise SystemExit(f"{path.parent}가 폴더가 아니라 파일이에요. 그 파일 이름을 바꿔 두고, 같은 이름의 폴더를 만든 뒤 "
                         f"키를 그 안의 {path.name} 파일에 한 줄로 저장해 주세요")
    if not path.exists(): return ""
    if path.is_dir():
        raise SystemExit(f"인증키 자리({path})가 파일이 아니라 폴더예요. 그 폴더를 지우고 같은 이름의 텍스트 파일에 키를 한 줄로 저장해 주세요")
    try: raw = path.read_bytes()
    except OSError:
        raise SystemExit(f"인증키 파일({path})을 읽을 수 없어요. 파일 권한을 확인해 주세요(맥·리눅스: chmod 600 {path})")
    try: return raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")   # 윈도우 메모장 「유니코드」 저장
    except UnicodeDecodeError:
        raise SystemExit(f"인증키 파일({path})을 글자로 읽지 못했어요. 메모장 같은 편집기에서 키만 다시 붙여 넣고 UTF-8로 저장해 주세요")

def service_key():
    k = clean_key(os.environ.get("DATA_GO_KR_KEY") or read_key_file())
    if k and any(ord(c) > 127 for c in k):
        raise SystemExit("인증키에 한글이나 특수문자가 섞여 있어요. data.go.kr 마이페이지 → 개인 API 인증키를 다시 복사해 키만 넣어 주세요")
    if not k and not os.environ.get("DATA_GO_KR_KEY") and KEY_FILE.is_file():
        raise SystemExit(f"인증키 파일({KEY_FILE})은 있는데 비어 있어요. data.go.kr 마이페이지 → 개인 API 인증키를 복사해 그 파일에 한 줄로 저장해 주세요")
    if not k:
        raise SystemExit("공공데이터포털 인증키가 없어요. ~/.config/k-realestate/data_go_kr.key 에 넣거나 "
                         "DATA_GO_KR_KEY 환경변수로 주세요. (발급: data.go.kr → 마이페이지 → 개인 API 인증키. "
                         "처음이면 회원가입 → 필수 API 4개 활용신청부터 해요(README 설치 2단계). 넣은 뒤 python3 doctor.py로 확인돼요)")
    return k

API_NAMES = {"RTMSDataSvcAptTradeDev": "아파트 매매 실거래가 상세 자료", "RTMSDataSvcAptRent": "아파트 전월세 실거래가 자료",
             "RTMSDataSvcOffiTrade": "오피스텔 매매 실거래가 자료", "RTMSDataSvcSilvTrade": "아파트 분양권전매 실거래가 자료",
             "ApplyhomeInfoDetailSvc": "청약홈 분양정보 조회 서비스", "ApplyhomeInfoCmpetRtSvc": "청약홈 청약접수 경쟁률 및 특별공급 신청현황 조회 서비스",
             "StanReginCd": "법정동코드"}

def key_error(url):
    """인증키가 거절됐을 때 사용자에게 보여줄 한 줄."""
    name = next((v for k, v in API_NAMES.items() if k in url), "해당 API")
    try: n = len(service_key())
    except SystemExit: n = 0
    if 0 < n < 40:   # 끝이 잘린 키·「abc」 같은 자리표시: 활용신청보다 키 복사부터 (doctor 키 점검과 같은 기준)
        return (f"공공데이터포털이 인증키를 받아주지 않았어요. 넣은 키가 {n}글자로 너무 짧아요(보통 60글자 넘어요). "
                "data.go.kr 마이페이지 → 개인 API 인증키를 끝까지 다시 복사해 넣어 주세요")
    return (f"공공데이터포털이 인증키를 받아주지 않았어요. data.go.kr에서 「{name}」 활용신청을 했는지 확인해 주세요. "
            "신청 직후 1~2시간은 승인이 반영 안 될 수 있어요. 키는 마이페이지 → 개인 API 인증키에서 다시 복사해 넣으면 돼요")

class Unreachable(SystemExit):
    """접속 실패·서버 오류·하루 한도처럼 「지금 못 받는」 오류(인증키 거절은 아님). 저장해 둔 지난 자료가 있으면 그걸로 이어 간다."""

QUOTA_MSG = ("공공데이터포털 하루 호출 한도를 다 썼어요. 내일 다시 하거나, 같은 단지는 캐시가 있어 바로 나오니 "
             "이미 본 단지부터 이어서 봐 주세요")

def cert_msg(who="공공데이터포털"):
    """보안 인증서 확인 실패(맥 python.org 파이썬의 인증서 미설치·회사 보안 프로그램)일 때 한 줄. 인터넷 끊김과 다르게 안내한다."""
    return (f"{who} 보안 인증서를 확인하지 못했어요(인터넷 끊김이 아니라 이 컴퓨터 파이썬의 인증서 문제예요). "
            "맥에서 python.org 파이썬을 쓰면 Finder → 응용 프로그램 → Python 3.x 폴더의 「Install Certificates.command」를 한 번 더블클릭한 뒤 다시 해 주세요. "
            "회사·학교 인터넷이면 보안 프로그램이 막는 것일 수 있어요")

def is_cert_error(e):
    """urlopen 오류가 인증서 확인 실패인지(URLError로 감싸져 오거나 그대로 오거나)."""
    return isinstance(e, ssl.SSLCertVerificationError) or isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError)

def api_error(url, text):
    """공공데이터포털 오류 응답(OpenAPI_ServiceResponse·resultCode≠000)이면 사용자용 한 줄, 정상이면 None."""
    head = text[:600]
    if "LIMITED_NUMBER_OF_SERVICE_REQUESTS" in head or re.search(r'returnReasonCode"?\s*[:>]\s*"?22\b', head):
        return QUOTA_MSG
    if any(k in head for k in ("SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED", "UNREGISTERED_IP", "DEADLINE_HAS_EXPIRED")):
        return key_error(url)
    if "OpenAPI_ServiceResponse" in head or "SERVICE ERROR" in head:
        m = re.search(r'(?:returnAuthMsg|errMsg)"?\s*[:>]\s*"?([^"<]+)', head)
        return f"공공데이터포털이 오류를 돌려줬어요({m.group(1).strip() if m else '사유 없음'}). 잠시 뒤 다시 해 주세요"
    return None

def _get(url, params, retries=3):
    q = urllib.parse.urlencode({"serviceKey": service_key(), **params}, safe="%")
    for i in range(retries):
        last = i == retries - 1
        try:
            with urllib.request.urlopen(f"{url}?{q}", timeout=30) as r:
                text = r.read().decode("utf-8", errors="replace")   # 깨진 글자는 아래 JSON 읽기에서 친절한 한 줄로
        except urllib.error.HTTPError as e:
            if e.code in (401, 403): raise SystemExit(key_error(url))
            if e.code == 429: raise Unreachable(QUOTA_MSG)
            if last: raise Unreachable(f"공공데이터포털이 지금 응답하지 않아요(HTTP {e.code}). 잠시 뒤 다시 해 주세요")
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:   # 응답 도중 끊김(IncompleteRead)도 재시도
            if is_cert_error(e): raise Unreachable(cert_msg())   # 다시 해도 똑같아서 재시도(6초) 없이 바로
            if last: raise Unreachable("공공데이터포털에 접속하지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요")
        else:
            err = api_error(url, text)
            if err: raise (Unreachable if err == QUOTA_MSG else SystemExit)(err)
            return text
        time.sleep(2 * (i + 1))

_STALE_TOLD = []   # 지난 저장본으로 넘어간 적이 있으면 그 나이(일)

def call_json(url, params, cache_days=None, check=None):
    """cache_days가 있으면 그 기간 동안 로컬 캐시 사용(지난달 실거래처럼 안 바뀌는 데이터).
    check(data)가 글자를 돌려주면 정상 응답이 아니라고 보고(예: 전국 공고 0건 = 점검 중 빈 응답) 저장하지 않고
    그 글자로 「지금 못 받음」 처리를 한다(지난 저장본이 있으면 그걸로)."""
    key = hashlib.md5((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    cf = CACHE_DIR / f"{key}.json"
    if cache_days and cf.exists() and time.time() - cf.stat().st_mtime < cache_days * 86400:
        data = read_json(cf)   # 깨진 캐시는 None → 새로 받는다
        if data is not None and not (check and check(data)): return data   # 예전에 저장된 빈 응답도 다시 받는다
    if _STALE_TOLD and cache_days:   # 이번 실행에서 이미 못 받았으면 남은 달도 재시도(한 번에 6초) 없이 저장본으로
        old = stale_cache(cf, check)
        if old is not None: return old
    try:
        text = _get(url, params)
        try: data = json.loads(text)
        except ValueError: raise Unreachable("공공데이터포털 응답을 읽지 못했어요(점검 중일 수 있어요). 잠시 뒤 다시 해 주세요")
        bad = check(data) if check else None
        if bad: raise Unreachable(bad)
    except Unreachable:
        old = stale_cache(cf, check) if cache_days else None
        if old is None: raise
        return old
    if cache_days: save_cache(cf, text)
    return data

def read_json(path):
    """파일의 JSON. 없거나 읽을 수 없거나 깨졌으면 None(캐시 읽기 공통)."""
    try: return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (ValueError, OSError): return None

def stale_cache(cf, check=None):
    """기간이 지난 캐시라도 읽어 돌려준다(없거나 깨졌거나 check에 걸리면 None). 처음 쓸 때 한 번 stderr로 알린다."""
    data = read_json(cf)
    if data is None or (check and check(data)): return None
    if not _STALE_TOLD:
        days = int((time.time() - cf.stat().st_mtime) // 86400)
        print(f"참고: 지금 공공데이터포털에서 새 자료를 받지 못해서 {'오늘' if days == 0 else f'{days}일 전'} 저장해 둔 자료로 보여줘요. "
              "그 뒤 신고된 거래는 빠졌을 수 있어요", file=sys.stderr)
        _STALE_TOLD.append(days)
    return data

def write_atomic(path, text):
    """옆 임시 파일에 다 쓴 뒤 한 번에 바꿔 끼운다. 디스크가 차거나 중간에 멈춰도 원래 파일은 그대로 남는다
    (관심 목록이 반쯤 지워지거나 캐시가 깨진 채 남지 않게). 실패하면 임시 파일을 지우고 OSError를 그대로 올린다."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        try: os.chmod(tmp, path.stat().st_mode & 0o777)   # 있던 파일 권한(예: chmod 600)을 그대로
        except OSError: pass
        os.replace(tmp, path)
    except BaseException:
        try: tmp.unlink(missing_ok=True)
        except OSError: pass
        raise

def save_cache(cf, text):
    """캐시 저장. 쓸 수 없는 폴더·디스크 가득이어도 결과는 그대로 보여준다(다음에 다시 받을 뿐)."""
    try: write_atomic(cf, text)
    except OSError: pass

def int_opt(argv, name, default, lo, hi):
    """argv에서 '--name 숫자'를 읽는다. 값이 없거나 숫자가 아니거나 범위 밖이면 친절한 한 줄로 끝낸다."""
    if name not in argv: return default
    i = argv.index(name)
    v = argv[i + 1] if i + 1 < len(argv) else ""
    if not v.isdigit() or not lo <= int(v) <= hi:
        raise SystemExit(f"{name} 뒤에는 {lo}~{hi} 사이 숫자를 넣어 주세요. 예: {name} {default}")
    return int(v)

def positionals(argv, value_opts):
    """손으로 argv를 읽는 스크립트용: --옵션과 그 값(value_opts 뒤 한 칸)을 뺀 나머지 인자."""
    return [x for i, x in enumerate(argv) if not x.startswith("--") and (i == 0 or argv[i - 1] not in value_opts)]

def usage(text, argv=None):
    """사용법을 보여주고 끝낸다. -h·--help로 물었으면 정상 종료(0), 잘못 넣어서 보여주는 거면 오류(1)."""
    if {"-h", "--help"} & set(sys.argv[1:] if argv is None else argv): print(text); sys.exit(0)
    raise SystemExit(text)

# 위치 인자(지역·단지명)를 옵션처럼 넣는 실수: analyze·subscription·watch는 --region 없이 그대로 넣는다
POSITIONAL_WORDS = ("region", "area", "areas", "apt", "name", "complex", "sgg", "city")

def unknown_opts(argv, known, example):
    """손으로 argv를 읽는 스크립트용: 모르는 --옵션(오타 --month 등)이 조용히 무시되지 않게 한 줄로 끝낸다."""
    bad = [a for a in argv if a.startswith("--") and a not in known]
    if bad:
        hint = _close_hint(bad, known)
        if not hint and bad[0].split("=")[0].lstrip("-").lower() in POSITIONAL_WORDS:
            hint = " 지역·단지 이름은 옵션 없이 그대로 넣어 주세요."
        raise SystemExit(f"모르는 옵션이에요: {' '.join(bad)}.{hint} 쓸 수 있는 옵션: {', '.join(known)}\n예: {example}")

def split_lumped(argv, known):
    """「--cash 30000 --income 9000」처럼 옵션 여러 개가 따옴표 하나로 묶여 들어오면 띄어 읽는다.
    아는 옵션으로 시작하거나 값 안에 「 --아는옵션」이 있는 덩어리만 나눈다(「성남 분당」 같은 띄어쓴 지역은 그대로).
    나눴으면 stderr에 한 줄 알리고(stdout JSON은 그대로) 나눈 argv를 돌려준다."""
    names = {k for k in known if k.startswith("--")}
    def lumped(tok):
        words = tok.split()   # " "처럼 빈칸뿐인 값은 words가 비어 각 스크립트의 「비어 있어요」 안내로 간다
        return len(words) > 1 and any(w.split("=")[0] in names for w in words)
    out, fixed = [], []
    for tok in argv:
        if lumped(tok):
            try: parts = shlex.split(tok)
            except ValueError: parts = tok.split()   # 따옴표 짝이 안 맞으면 빈칸으로만
            out += parts; fixed.append(tok)
        else: out.append(tok)
    if fixed:
        print(f"참고: 옵션이 한 덩어리로 들어와서 띄어 읽었어요({' / '.join(fixed)}). "
              "다음엔 따옴표 없이 옵션과 값을 띄어 넣어 주세요", file=sys.stderr)
    return out

# 오타는 아니지만 뜻으로 자주 헷갈리는 이름 → 실제 옵션(그 스크립트에 있을 때만 안내)
OPT_SYNONYMS = {"budget": "max", "price": "max", "money": "cash", "region": "areas", "salary": "income",
                "pyeong": "size", "term": "years", "interest": "rate", "debt": "debt-yearly"}

def _close_hint(bad, known):
    """오타 옵션에 가장 비슷한 옵션 하나(--cahs → --cash, --budget → --max). 없으면 빈 문자열."""
    names = {k.lstrip("-"): k for k in known}   # 앞의 --까지 비교하면 --foo가 --top과 닮아 보인다
    word = bad[0].split("=")[0].lstrip("-").lower()
    syn = OPT_SYNONYMS.get(word) or OPT_SYNONYMS.get(word.split("-")[0])   # --debt-payment → debt → --debt-yearly
    if syn in names:
        monthly = syn == "debt-yearly" and "month" in word   # 달마다 갚는 돈을 넣으려던 것: 1년 치로 바꿔 넣어야 한다
        return f" 혹시 {names[syn]}인가요?" + (" 달마다 갚는 돈이면 12를 곱한 1년 치로 넣어 주세요." if monthly else "")
    m = difflib.get_close_matches(word, list(names), n=1, cutoff=0.7)
    return f" 혹시 {names[m[0]]}인가요?" if m else ""

def _is_known_opt(tok, known):
    """argparse처럼 --opt=값·앞부분 줄임(--min → --min-ratio)까지 아는 옵션으로 본다."""
    w = tok.split("=")[0]
    return w in known or any(k.startswith(w) for k in known)

WON_SUSPECT = 10_000_000   # 만원 단위로 1000억: 이 이상이면 원 단위로 넣은 실수로 본다
AMOUNT = re.compile(r"^(-)?(?:(\d+(?:\.\d+)?)억)?(?:(\d+(?:\.\d+)?)(천)?(만)?)?(원)?$")

def _join_cheon_baek(t):
    """'5천5백'·'5천500'·'5백' → '5500'·'5500'·'500'. 「9억5천5백만」「2억3천5백」처럼 말하는 그대로 넣어도 읽게."""
    t = re.sub(r"(?<![\d.])(\d+)천(\d+)백(\d*)", lambda m: str(int(m[1]) * 1000 + int(m[2]) * 100 + int(m[3] or 0)), t)
    t = re.sub(r"(?<![\d.])(\d+)천(\d{1,3})(?=만|원|$)", lambda m: str(int(m[1]) * 1000 + int(m[2])), t)
    return re.sub(r"(?<![\d.])(\d+)백(\d*)", lambda m: str(int(m[1]) * 100 + int(m[2] or 0)), t)

def man(s):
    """금액 → 만원(float). '90000', '9억', '3.5억', '3억5000', '3억 5천만', '5천만원', '9억5천5백만', '9,000' 모두 받는다.
    argparse type으로 쓰면 못 읽을 때 한국어 한 줄이 나온다."""
    t = _join_cheon_baek(re.sub(r"[\s,₩]", "", str(s)).replace("만원", "만"))
    if "₩" in str(s) and not t.endswith("원"): t += "원"   # ₩300000000 = 원 단위
    m = AMOUNT.match(t)
    if not t or not m or not (m.group(2) or m.group(3)):
        raise argparse.ArgumentTypeError(f"금액을 못 읽었어요('{s}'). 만원 단위 숫자(90000) 또는 9억, 3억5000처럼 넣어 주세요")
    small = float(m.group(3) or 0)
    if m.group(2) and re.fullmatch(r"\d", m.group(3) or "") and not (m.group(4) or m.group(5)):
        small *= 1000   # '9억5'는 말로 9억5천(9.5억)이다. 9억5만원이 아니다
    elif m.group(4):
        small *= 1000
    if m.group(6) and not (m.group(2) or m.group(4) or m.group(5)):   # '300000000원'처럼 원 단위라고 밝힌 숫자
        if small < 10000:
            raise argparse.ArgumentTypeError(f"금액 '{s}'{josa(s, '은', '는')} 1만원도 안 돼요. 만원 단위(예: 90000) 또는 9억처럼 넣어 주세요")
        small /= 10000
    v = float(m.group(2) or 0) * 10000 + small
    v = -v if m.group(1) else v
    if not math.isfinite(v): raise argparse.ArgumentTypeError(f"금액 '{s}'{josa(s, '이', '가')} 너무 커요")
    if abs(v) >= WON_SUSPECT and m.group(2):   # '99999억'처럼 억을 붙였으면 원 단위 실수가 아니다
        raise argparse.ArgumentTypeError(f"금액 '{s}'{josa(s, '은', '는')} 1000억이 넘어요. 금액이 맞는지 확인해 주세요(예: 9억, 3억5000)")
    if round(abs(v) / 10000) >= WON_SUSPECT:   # 원 단위로 봐도 1000억이 넘으면 바꿔 넣을 값을 권하지 않는다
        raise argparse.ArgumentTypeError(f"금액 '{s}'{josa(s, '은', '는')} 원 단위로 봐도 1000억이 넘어요. 만원 단위(예: 90000) 또는 9억처럼 넣어 주세요")
    if abs(v) >= WON_SUSPECT:   # 3억을 원 단위(300000000)로 넣으면 만원 단위로는 3조가 된다
        raise argparse.ArgumentTypeError(f"금액 '{s}'{josa(s, '은', '는')} 만원 단위로 1000억이 넘어요. 원 단위로 넣었다면 "
                                         f"{v / 10000:g}만원이니 {v / 10000:g} 또는 {v / 1e8:g}억으로 넣어 주세요")
    return v

def num(s):
    """argparse용 보통 숫자(면적·비율·금리). '4.5%'·'연 4.5%'·'4.5프로'처럼 붙여도 된다. nan·inf는 거절."""
    t = re.sub(r"^연\s*|\s*(%|퍼센트|프로)$", "", str(s).replace(",", "").strip())
    try: v = float(t)
    except ValueError: v = float("nan")
    if not math.isfinite(v): raise argparse.ArgumentTypeError(f"숫자가 아니에요('{s}')")
    return v

def count(s):
    """argparse용 정수(명·년·개). '2명'·'30년'·'5개'처럼 단위를 붙여도 된다."""
    t = re.sub(r"(명|년|개|곳|건)$", "", str(s).replace(",", "").strip())
    if not re.fullmatch(r"-?\d+", t): raise ValueError(s)   # argparse가 「--years 값을 못 읽었어요('abc'). 숫자로 넣어 주세요」로 바꾼다
    return int(t)

class KoParser(argparse.ArgumentParser):
    """argparse 영어 오류(usage: … error: …) 대신 한국어 한 줄 + 예시로 끝낸다."""
    def __init__(self, *a, example="", **k):
        k.setdefault("add_help", False)
        k.setdefault("prog", "python3 " + os.path.basename(sys.argv[0]))
        if example: k.setdefault("epilog", f"예: {example}")
        super().__init__(*a, **k); self.example = example
        self._optionals.title = "옵션"   # 3.9 'optional arguments', 3.10+ 'options' 둘 다 한국어로
        self.add_argument("-h", "--help", action="help", help="이 사용법을 보여줘요")
    def _opts(self): return [o for a in self._actions for o in a.option_strings]   # 이 파서가 받는 옵션 이름 전부
    def parse_args(self, args=None, namespace=None):
        if args is None:   # error()·find.py가 sys.argv를 다시 보니 나눈 것을 sys.argv에도 반영
            known = self._opts()
            sys.argv[1:] = split_lumped(sys.argv[1:], known)
        return super().parse_args(args, namespace)
    def format_usage(self): return super().format_usage().replace("usage:", "사용법:", 1)
    def format_help(self): return super().format_help().replace("usage:", "사용법:", 1)
    def _unknown_msg(self, bad):
        """모르는 옵션(값은 빼고) + 쓸 수 있는 옵션 목록 + 가장 비슷한 옵션 하나."""
        known = [o for o in self._opts() if o.startswith("--") and o != "--help"]
        return f"모르는 옵션이에요: {' '.join(bad)}.{_close_hint(bad, known)} 쓸 수 있는 옵션: {', '.join(known)}"
    def _fit_opt(self, missing, value):
        """빠진 옵션 중 값 모양에 맞는 것(숫자가 들었으면 숫자 옵션, 「마포구」처럼 글자뿐이면 글자 옵션). 못 고르면 첫째."""
        names = [o.strip() for o in missing.split(",")]
        kinds = {o: a.type for a in self._actions for o in a.option_strings}
        numeric = bool(re.search(r"\d", value))
        fit = [o for o in names if (kinds.get(o) not in (None, str)) == numeric]
        if not fit and not numeric:   # budget.py 마포구: 빠진 건 숫자 옵션뿐이면 값을 받는 글자 옵션(--region)
            fit = [o for a in self._actions if a.nargs != 0 and a.type in (None, str) for o in a.option_strings if o.startswith("--")]
        return (fit or names)[0]
    def _quoted_example(self, words):
        """남은 단어 바로 앞 옵션으로 따옴표 예시(--areas 청주 흥덕 → --areas "청주 흥덕"). 못 찾으면 일반 예시."""
        argv = sys.argv[1:]
        i = next((k for k in range(len(argv) - len(words) + 1) if argv[k:k + len(words)] == words), -1)
        if i >= 2 and argv[i - 2].startswith("--") and not argv[i - 1].startswith("-"):
            return f'{argv[i - 2]} "{" ".join(argv[i - 1:i + len(words)])}"'
        return '--region "성남 분당", --cash "3억 5천"'
    def error(self, message):
        m = re.search(r"required: (.+)", message)
        known = self._opts()
        stray_opts = [w for w in sys.argv[1:] if w.startswith("--") and not _is_known_opt(w, known)]
        if m and stray_opts:   # --budget 9억처럼 이름을 잘못 쓰면 「빠졌어요」보다 「모르는 옵션」이 먼저다
            msg = self._unknown_msg(stray_opts) + f"\n그래서 꼭 넣어야 할 옵션이 빠진 걸로 나와요: {m.group(1)}"
        elif m:
            msg = f"꼭 넣어야 할 옵션이 빠졌어요: {m.group(1)}"
            stray = sys.argv[1:2] and sys.argv[1].strip() and not sys.argv[1].startswith("-")   # 빈 값("")은 「(예: --areas )」가 되니 빼고
            if stray: msg += f". 값만 넣으면 어느 옵션인지 몰라요. 값마다 앞에 옵션 이름을 붙여 주세요(예: {self._fit_opt(m.group(1), sys.argv[1])} {sys.argv[1]})"
        elif (m := re.match(r"argument ([^:]+): expected one argument", message)): msg = f"{m.group(1).split('/')[-1]} 뒤에 값을 넣어 주세요"
        elif (m := re.match(r"argument ([^:]+): invalid \w+ value: '(.*)'", message)): msg = f"{m.group(1).split('/')[-1]} 값을 못 읽었어요('{m.group(2)}'). 숫자로 넣어 주세요"
        elif (m := re.match(r"argument ([^:]+): (.+)", message)): msg = f"{m.group(1).split('/')[-1]}: {m.group(2)}"
        elif (m := re.search(r"unrecognized arguments: (.+)", message)):
            words = m.group(1).split()
            bad = [w for w in words if w.startswith("-") and not re.fullmatch(r"-[\d.,]+.*", w)]   # --debt-payment -3의 「-3」은 값
            if bad: msg = self._unknown_msg(bad)
            else:   # --region 성남 분당, --cash 3억 5천처럼 값에 띄어쓰기가 있어 뒤 단어가 남은 경우
                msg = (f"'{m.group(1)}' 부분이 어느 옵션 값인지 모르겠어요. 값에 띄어쓰기가 있으면 "
                       f"따옴표로 묶어 주세요(예: {self._quoted_example(words)})")
        else: msg = message
        self.exit(2, msg + (f"\n예: {self.example}" if self.example else "") + "\n")

def month_end(y, m):
    """(2028, 2) → 2028-02-29: 그달 말일."""
    return datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)

def eok(man):
    """만원 → '15억 3,800만'. 리포트·analyze 안내 문장 공통. 음수는 앞에 '-'만 붙여요(divmod 음수 버그 방지)."""
    if man is None: return "-"
    n = int(round(man))
    if n < 0: return "-" + eok(-n)
    e, r = divmod(n, 10000)
    return f"{e}억 {r:,}만" if e and r else (f"{e}억" if e else f"{r:,}만")

def _last_sound(word):
    """조사를 고를 끝 글자. 숫자는 읽는 소리로 바꾼다('2' → '이', '84' → '사', '10' → '십')."""
    w = str(word).strip()
    c = w[-1:]
    if c.isdigit(): return "십" if c == "0" and w[:-1].rstrip("0.").isdigit() else "영일이삼사오육칠팔구"[int(c)]
    return c

def josa(word, after_batchim, otherwise):
    """한글 조사 고르기: 끝 글자에 받침이 있으면 앞 것('울릉군'+'은', '3'+'은'), 없으면 뒤 것('현대'+'가', '2'+'는'). 한글·숫자가 아니면 뒤 것."""
    c = _last_sound(word)
    return after_batchim if "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else otherwise

def apt_word(name, quote=False):
    """단지 이름 + ' 단지'. 이름이 이미 '단지'로 끝나면 붙이지 않는다('가재마을6단지 단지는' X)."""
    shown = f"'{name}'" if quote else name
    return shown if str(name).strip().endswith("단지") else f"{shown} 단지"

def ro(word):
    """'으로'/'로' 고르기: 받침이 있으면 '으로'('래미안'+'으로'), 없거나 ㄹ 받침이면 '로'('센트레빌'+'로', '7'+'로')."""
    c = _last_sound(word)
    return "로" if not ("가" <= c <= "힣") or (ord(c) - 0xAC00) % 28 in (0, 8) else "으로"

def basis_span(dates):
    """시세 근거 거래 달들 → 표에 들어갈 짧은 기간 '2026.05~06'(해가 다르면 '2025.12~2026.01'). 없으면 ''.
    report 비교표(마지막 달만 쓰면 그달 거래 하나가 시세인 것처럼 읽혀서)와 watch summary --json이 같이 써요."""
    d = sorted(str(x) for x in (dates or ()) if x)
    if not d: return ""
    if d[0] == d[-1]: return d[0]
    return f"{d[0]}~{d[-1][5:]}" if d[0][:4] == d[-1][:4] else f"{d[0]}~{d[-1]}"
