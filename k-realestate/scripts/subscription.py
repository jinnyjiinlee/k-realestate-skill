"""근처 청약: 최근·예정 분양(청약홈) + 1순위 경쟁률. usage: python3 subscription.py "성남" [--months 6]
지역 이름은 공고 주소에 들어 있는 말이면 된다(성남, 분당구, 서울, 서울시 …). 성남시분당구처럼 붙여 써도 시군구로 맞춘다. 최근 공고부터 10곳까지 경쟁률을 붙인다.
competition_rank1 키는 주택형(예: 84A = 전용 84㎡ A타입), 값은 해당지역 1순위 경쟁률(신청÷해당지역 배정 세대수, 청약홈 발표값과 같음, 1 미만이면 미달). 공급 5세대 이하 주택형이 있으면 small_supply_note, 미달 주택형이 있으면 undersubscribed_note. 비어 있으면 competition_note에 이유(접수 전·공공분양 등 자료 없음)."""
import sys, json, datetime, re
from common import usage, call_json, key_error, int_opt, unknown_opts, positionals, split_lumped, ro, josa
from rt import LAND_LEASE_NOTE, RENAMED, find_sgg, guess_text, load_sgg, suggest_sgg

DETAIL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail"
CMPET = "https://api.odcloud.kr/api/ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet"

def odcloud_error(url, j):
    """청약홈(odcloud) 응답에 data 목록이 없으면 사용자용 한 줄, 정상이면 None. 오류 응답은 캐시에 남기지 않는다."""
    if isinstance(j, dict) and isinstance(j.get("data"), list): return None
    msg = str(j.get("msg") or "").strip() if isinstance(j, dict) else ""
    if "인증키" in msg: return key_error(url)
    return f"청약홈이 분양 자료 대신 오류를 돌려줬어요({msg or '사유 없음'}). 잠시 뒤 다시 해 주세요"

def _all(url, cond, cache_days, per=500, check=None):
    """odcloud 페이지를 끝까지 넘겨 data를 모은다(한 페이지에 다 안 들어오는 경우 대비). check는 첫 페이지만 본다."""
    rows, page = [], 1
    while True:
        first = check if page == 1 else None
        bad = lambda j: odcloud_error(url, j) or (first(j) if first else None)
        j = call_json(url, {"page": page, "perPage": per, **cond}, cache_days=cache_days, check=bad)
        got = j["data"]   # bad에 걸린 응답은 call_json이 돌려주지 않는다(못 받으면 Unreachable 한 줄)
        rows += got
        try: total = int(j.get("matchCount") or 0)
        except (TypeError, ValueError): total = 0   # 개수를 못 읽으면 받은 페이지까지만(끝없이 넘기지 않게)
        if not got or len(rows) >= total: return rows
        page += 1

PROVINCE_SHORT = {"경남": "경상남도", "경북": "경상북도", "충남": "충청남도", "충북": "충청북도", "전남": "전라남도", "전북": "전라북도"}
OLD_GWANGJU_GU = {"동구", "서구", "남구", "북구", "광산구"}   # 전남광주통합특별시 안의 옛 광주광역시 구

def is_old_gwangju(parts):
    """['전남광주통합특별시', '북구', …]처럼 통합시 주소 낱말의 두 번째가 옛 광주광역시 구인가."""
    return len(parts) > 1 and parts[1] in OLD_GWANGJU_GU

def addr_parts(addr):
    """대표 주소(첫 쉼표 앞)의 낱말. 2026년 광주·전남 통합 전후 주소가 서로 찾아지게 옛·새 시·도 이름을 덧붙인다:
    '전남광주통합특별시 북구' → +광주광역시, '전남광주통합특별시 광양시' → +전라남도, '광주광역시'·'전라남도' → +전남광주통합특별시."""
    parts = addr.split(",")[0].split()
    if parts and parts[0] == "전남광주통합특별시":
        parts.append("광주광역시" if is_old_gwangju(parts) else "전라남도")
    elif parts and parts[0] in ("광주광역시", "전라남도"): parts.append("전남광주통합특별시")
    return parts

def word_variants(t, toks):
    """낱말 하나로 맞춰 볼 이름들: 그대로, '서울시'·'제주도'의 시·도 뗀 꼴, '경남' → 경상남도,
    인천 옛 구(서구) → 2026-07 개편 새 구(서해구·검단구). 새 구로 옛 주소를 찾는 건 동마다 갈라져 넣지 않는다."""
    v = [t]
    if len(t) > 2 and t.endswith(("시", "도")): v.append(t[:-1])
    if t in PROVINCE_SHORT: v.append(PROVINCE_SHORT[t])
    if ("인천", t) in RENAMED and any(x.startswith("인천") for x in toks): v += RENAMED[("인천", t)]
    return v

def addr_match(word, addr):
    """모든 낱말이 주소에 있어야 한다(word_variants의 다른 이름도 인정).
    주소는 첫 쉼표 앞(대표 주소)만 본다: '인천광역시 계양구 귤현동, …, 서울특별시 강서구 오곡동 일원'이 서울로 잡히지 않게.
    낱말 앞부분으로 맞춘다: '대구'가 '부산광역시 해운대구'에 걸리지 않게."""
    parts, toks = addr_parts(addr), word.split()
    return all(any(p.startswith(v) for v in word_variants(t, toks) for p in parts) for t in toks)

FULL_SUFFIX = ("특별자치시", "특별자치도", "특별시", "광역시")

def name_pieces(part):
    """'서울특별시' → {'서울특별시', '서울'}, '영통구' → {'영통구', '영통'}: 붙여 쓴 지역 이름을 나눌 때 쓰는 꼴."""
    out = {part}
    for suf in FULL_SUFFIX + ("시", "군", "구", "도"):
        if part.endswith(suf) and len(part) > len(suf) + 1: out.add(part[:-len(suf)]); break
    return out

def spells(word, parts):
    """붙여 쓴 word가 시군구 이름 낱말을 차례로(앞 낱말은 건너뛸 수 있게) 이어 붙인 꼴인가: '수원영통' ← 경기도 수원시 영통구."""
    if not word: return True
    return any(word.startswith(x) and spells(word[len(x):], parts[i + 1:])
               for i, p in enumerate(parts) for x in name_pieces(p))

def glued_names(word):
    """띄어쓰기 없이 붙여 쓴 지역(성남시분당구·서울강남구·수원영통)이면 그 시군구 전체 이름들, 아니면 [].
    동 이름(여의도 → 영등포구)처럼 이름을 나눠 맞출 수 없으면 넓히지 않는다."""
    if " " in word.strip(): return []
    return [n for _, n in find_sgg(word) if spells(word.strip(), n.split())]

def mixed_gwangju_note(word, out):
    """'광주'만 넣으면 경기도 광주시와 옛 광주광역시 공고가 섞인다: 둘 다 나왔을 때 한 줄. 아니면 None."""
    if word.split() != ["광주"]: return None
    gg = {n["addr"].startswith("경기") for n in out}
    return ("참고: '광주'에 경기도 광주시와 옛 광주광역시(전남광주통합특별시) 공고가 같이 나왔어요. "
            "하나만 보려면 '경기 광주' 또는 '광주광역시'로 넣어 주세요") if gg == {True, False} else None

SHORT_PROVINCE = {v: k for k, v in PROVINCE_SHORT.items()}

def short_province(addr):
    """공고 주소의 시·도 짧은 이름(대구광역시 → 대구, 충청남도 → 충남). 통합시는 옛 광주 구면 광주, 아니면 전남."""
    parts = addr_parts(addr)
    if not parts: return ""
    p = parts[0]
    if p == "전남광주통합특별시": return "광주" if is_old_gwangju(parts) else "전남"
    if p in SHORT_PROVINCE: return SHORT_PROVINCE[p]
    for suf in FULL_SUFFIX + ("도",):
        if p.endswith(suf) and len(p) > len(suf) + 1: return p[:-len(suf)]
    return p

def mixed_region_note(word, out):
    """'중구'·'남구'처럼 여러 시·도에 있는 이름이면 공고가 섞여 나온다: 시·도가 2곳 이상이면 한 줄(광주는 mixed_gwangju_note). 아니면 None."""
    if word.split() == ["광주"]: return mixed_gwangju_note(word, out)
    provs = [p for p in dict.fromkeys(short_province(n.get("addr") or "") for n in out) if p]
    if len(provs) < 2: return None
    return (f"참고: '{word}'{josa(word, '이', '가')} 들어간 주소가 여러 시·도({', '.join(provs)})에 있어 공고가 같이 나왔어요. "
            f"하나만 보려면 '{provs[0]} {word}'처럼 시·도 이름을 앞에 붙여 주세요")

def house_type(t):
    """'084.9800A' → '84A' (전용 84㎡ A타입)"""
    m = re.match(r"^0*(\d+)(?:\.\d+)?([A-Z가-힣]*)", str(t).strip())
    return f"{m.group(1)}{m.group(2)}" if m else str(t)

NO_NOTICES_MSG = ("청약홈이 지금 분양 공고를 한 건도 돌려주지 않아요(전국 0건이라 점검 중이거나 일시 오류로 보여요). "
                  "잠시 뒤 다시 해 주세요. 급하면 청약홈(applyhome.co.kr) 분양정보에서 직접 볼 수 있어요")

def nationwide_empty(j):
    """전국 공고 첫 페이지가 비었으면 안내 한 줄. 전국에 한 달 공고가 0건인 일은 없어서 점검 중 빈 응답으로 본다."""
    return NO_NOTICES_MSG if isinstance(j, dict) and not j.get("data") else None

def notices(region_word, months=6):
    since = (datetime.date.today() - datetime.timedelta(days=30 * months)).isoformat()
    rows = _all(DETAIL, {"cond[RCRIT_PBLANC_DE::GTE]": since}, 0.5, check=nationwide_empty)
    hit = [r for r in rows if addr_match(region_word, r.get("HSSPLY_ADRES") or "")]
    if not hit:   # 성남시분당구처럼 붙여 쓰면 주소 낱말과 안 맞는다: 시군구 이름으로 다시 맞춘다
        names = glued_names(region_word)
        hit = [r for r in rows if any(addr_match(n, r.get("HSSPLY_ADRES") or "") for n in names)]
    rows = hit
    rows.sort(key=lambda r: r.get("RCRIT_PBLANC_DE") or "", reverse=True)
    return [{"name": str(r["HOUSE_NM"]).strip(), "addr": str(r["HSSPLY_ADRES"]).strip(), "notice": r["RCRIT_PBLANC_DE"],
             "rank1": r.get("GNRL_RNK1_CRSPAREA_RCPTDE"), "households": r.get("TOT_SUPLY_HSHLDCO"),
             "move_in": ym_dash(r.get("MVN_PREARNGE_YM")), "no": r["PBLANC_NO"], "url": r.get("PBLANC_URL"),
             **({"land_lease": LAND_LEASE_NOTE} if "토지임대부" in str(r["HOUSE_NM"]) else {})} for r in rows]

def ym_dash(ym):
    """입주 예정 '203005' → '2030-05'(공고일 2026-12-11과 같은 꼴). 모르는 꼴이면 그대로."""
    s = str(ym or "").strip()
    return f"{s[:4]}-{s[4:]}" if re.fullmatch(r"\d{6}", s) else (s or None)

def local_supply(req, supply, rate):
    """해당지역 1순위에 배정된 세대수. SUPLY_HSHLDCO는 주택형 전체 일반공급이라, 세종·인천·경기처럼 해당지역 몫이
    일부(예: 50%)인 곳은 청약홈 해당지역 경쟁률이 신청÷전체공급보다 높다(세종 84A 989명: 전체 114세대면 8.68, 청약홈 14.54).
    청약홈이 낸 CMPET_RATE에서 되짚는다: 숫자면 신청÷경쟁률, '(△478)'(미달 세대수)면 신청+478. 못 읽으면 전체 공급."""
    t = str(rate or "").replace(",", "").strip()
    m = re.fullmatch(r"\(?△\s*(\d+)\)?", t)
    try: eff = req + int(m.group(1)) if m else (req / float(t) if req > 0 and float(t) > 0 else 0)
    except ValueError: eff = 0
    return float(min(round(eff), supply)) if eff >= 1 else supply

def rank1_counts(rows):
    """주택형별 해당지역 1순위 (신청 수, 공급 세대수). 청약홈 CMPET_RATE의 '(△478)'은
    경쟁률이 아니라 미달 세대수라서 쓰지 않고, 기타지역 줄(해당지역에서 남은 물량 기준)도 섞지 않는다."""
    per_ty = {}   # 원래 주택형(084.9409A)마다 한 줄: 같은 줄이 두 번 와도 두 번 세지 않는다
    for r in rows:
        if str(r.get("SUBSCRPT_RANK_CODE")) != "1" or str(r.get("RESIDE_SECD", "01")).strip() != "01": continue
        try: q, s = float(str(r.get("REQ_CNT", "")).replace(",", "")), float(str(r.get("SUPLY_HSHLDCO") or 0).replace(",", ""))
        except ValueError: continue
        per_ty[str(r["HOUSE_TY"]).strip()] = (q, local_supply(q, s, r.get("CMPET_RATE")))
    req, sup = {}, {}
    for ty, (q, s) in per_ty.items():   # 짧은 이름(84A)이 겹치는 주택형은 신청·공급을 둘 다 더한다
        t = house_type(ty)
        req[t] = req.get(t, 0) + q; sup[t] = sup.get(t, 0) + s
    return req, sup

def rank1_rates(rows, counts=None):
    """주택형별 해당지역 1순위 경쟁률 = 신청 ÷ 해당지역 배정 세대수(1 미만이면 미달). counts(rank1_counts 결과)를 주면 다시 세지 않는다."""
    req, sup = counts or rank1_counts(rows)
    return {t: round(req[t] / sup[t], 2) for t in req if sup[t] > 0}

SMALL_SUPPLY = 5   # 공급이 이 세대수 이하인 주택형은 몇 명만 넣어도 경쟁률이 크게 보인다

def small_supply_note(rows, counts=None):
    """공급이 몇 세대뿐인데 경쟁률이 1 이상인 주택형: '74A 1세대'처럼 경쟁률을 부풀려 읽지 않게 한 줄. 없으면 None.
    미달(1 미만)인 주택형은 부풀려 보일 게 없어서 넣지 않는다(미달 안내에 따로 나온다)."""
    req, sup = counts or rank1_counts(rows)
    few = [f"{t} {int(n)}세대" for t, n in sup.items() if 0 < n <= SMALL_SUPPLY and req.get(t, 0) >= n]
    if not few: return None
    # 모든 주택형이 몇 세대뿐이면 「공급이 많은 주택형」이 없다(제주 삼도이동 1지구 32세대: 49A 2·59A 5세대)
    if all(n <= SMALL_SUPPLY for n in sup.values() if n > 0):
        return (f"{', '.join(few)}로 주택형마다 공급이 아주 적어서 몇 명만 넣어도 경쟁률이 크게 보여요. "
                "경쟁률 숫자만으로 동네 수요를 판단하지 마세요")
    return f"{', '.join(few)}는 공급이 아주 적어서 몇 명만 넣어도 경쟁률이 크게 보여요. 동네 수요는 공급이 많은 주택형 경쟁률로 보세요"

def competition_note(rank1_date, today):
    """경쟁률이 비었을 때 이유: 1순위 접수 전이거나, 공공분양(LH·SH 등)처럼 이 자료에 경쟁률이 없는 공고."""
    if rank1_date and rank1_date > today: return f"1순위 접수({rank1_date}) 전이라 경쟁률이 아직 없어요"
    if rank1_date == today: return "오늘이 1순위 접수일이라 경쟁률은 접수가 끝난 뒤 나와요"
    return "이 공고는 청약홈 경쟁률 자료에 없어요(공공분양 등). 공고 url의 청약홈 페이지에서 확인해 주세요"

def undersubscribed_note(rates, sup=None):
    """1순위 해당지역 경쟁률이 1 미만(미달)인 주택형 안내 한 줄. 0.07을 '7대 1'로 잘못 읽지 않게. 없으면 None.
    미달 주택형이 공급의 절반 이상이면(sup 없으면 주택형 수로) 단지 전체 인기가 낮았다고, 아니면 그 주택형만이라고 말한다."""
    low = [t for t, v in rates.items() if v < 1]
    if not low: return None
    who = "모든 주택형이" if len(low) == len(rates) else "·".join(low) + " 주택형은"
    share = (sum(sup.get(t, 0) for t in low) / (sum(sup.get(t, 0) for t in rates) or 1) if sup else len(low) / len(rates))
    tail = ("인기가 낮았던 단지라 입주 때 시세를 따로 확인해 보세요" if share >= 0.5 else
            "단지 전체로는 공급 절반 넘게 1순위에서 찼어요. 미달 주택형을 노린다면 입주 때 시세를 따로 확인해 보세요")
    return (f"{who} 1순위 해당지역에서 미달이에요(경쟁률 1 미만 = 신청이 공급보다 적음). "
            f"남은 물량은 기타지역·2순위·무순위로 넘어가요. {tail}")

def competition_cache_days(rank1, today):
    """경쟁률 캐시 기간(일). 접수 직후 일주일은 집계가 채워지는 중이라 6시간(접수 당일 빈 응답을 하루 내내 쓰지 않게),
    접수 한 달이 지난 공고는 경쟁률이 더 안 바뀌니 30일(매번 공고 10곳을 다시 부르지 않게), 그 사이는 하루."""
    try: age = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(str(rank1)[:10])).days
    except ValueError: return 1
    return 0.25 if age <= 7 else 30 if age > 30 else 1

def competition(pblanc_no, cache_days=1):
    """→ (주택형별 1순위 경쟁률, 공급이 아주 적은 주택형 안내 또는 None, 미달 안내 또는 None)"""
    rows = _all(CMPET, {"cond[PBLANC_NO::EQ]": pblanc_no}, cache_days)
    counts = rank1_counts(rows)   # 경쟁률·공급·미달 안내가 같은 집계를 쓴다(두 번 세지 않게)
    rates = rank1_rates(rows, counts)
    return rates, small_supply_note(rows, counts), undersubscribed_note(rates, counts[1])

def attach_competition(n, today):
    """공고 하나에 1순위 경쟁률·안내를 붙인다. 1순위 접수일이 아직 안 왔으면 경쟁률이 있을 수 없으니 API를 부르지 않는다."""
    rank1 = n.get("rank1")
    if rank1 and str(rank1) > today: rates, small, under = {}, None, None
    else: rates, small, under = competition(n["no"], competition_cache_days(rank1, today))
    n["competition_rank1"] = rates
    if small: n["small_supply_note"] = small
    if under: n["undersubscribed_note"] = under
    if not rates: n["competition_note"] = competition_note(rank1, today)

def attach_all(top, today):
    """최근 공고들에 경쟁률을 붙인다. 경쟁률 API만 막히면(활용신청 안 함·접속 끊김) 받아 둔 공고는 그대로 보여주고
    남은 공고는 다시 부르지 않은 채(공고마다 재시도 6초) 경쟁률 칸에 이유만 적는다."""
    for i, n in enumerate(top):
        try: attach_competition(n, today)
        except SystemExit as e:
            why = str(e)
            print(f"참고: 경쟁률은 못 받았어요. {why}", file=sys.stderr)
            for k, m in enumerate(top[i:]):
                m.setdefault("competition_rank1", {})
                m["competition_note"] = (f"경쟁률을 지금 받지 못했어요({why}). url의 청약홈 페이지에서 볼 수 있어요" if k == 0
                                         else "위 공고와 같은 이유로 경쟁률을 받지 못했어요. url의 청약홈 페이지에서 볼 수 있어요")
            return

MAX_COMPETITION = 10   # 경쟁률을 붙이는 최근 공고 수(공고마다 API 1번)

def empty_note(word, months):
    """공고 0건일 때 한 줄. 지역 이름 오타면 결과 0건 대신 짐작을 같이."""
    hits = find_sgg(word)
    guess = suggest_sgg(word.split()[-1]) if not hits else []
    if guess: return guess_text(word, guess)
    if not hits:   # 에코델타처럼 동네 표에 없는 신도시·동 이름은 공고 주소에 안 들어갈 수 있다: 「공고 없음」으로 단정하지 않는다
        toks = word.split()
        if len(toks) > 1 and find_sgg(toks[0]):
            return f"최근 {months}개월 '{word}' 주소의 아파트 분양 공고가 없어요. 동 이름을 빼고 '{toks[0]}'{ro(toks[0])} 넓혀 보세요"
        return (f"'{word}' 이름으로는 시·군·구를 못 찾았고, 이 이름이 들어간 공고 주소도 최근 {months}개월에 없어요. "
                "신도시·동 이름은 공고 주소에 안 들어갈 수 있으니 시·구 이름(예: 성남, 하남, 송파구)으로 다시 넣어 주세요")
    # 넓힐 곳: 찾은 시군구들이 같이 속한 더 큰 지역(유성구 → 대전광역시, 수원 영통 → 경기도 수원시).
    # 이미 시·도 전체(대전·세종·서울)면 더 넓힐 이름이 없어 기간만 늘리게 한다(「시·도 이름처럼 넓게」는 헛말).
    # 셀 때 「경기도 성남시」 같은 상위 이름 자체는 빼야 '성남'(구 3곳 = 성남시 전체)에 같은 범위 '경기도 성남시'를 권하지 않는다
    sgg = load_sgg()
    names = [n.split() for _, n in hits]
    wider = next((" ".join(names[0][:k]) for k in range(len(names[0]) - 1, 0, -1)
                  if all(n[:k] == names[0][:k] for n in names)
                  and sum(n.startswith(" ".join(names[0][:k]) + " ") for n in sgg.values()) > len(hits)), None)
    if wider == "전남광주통합특별시":   # 통합시 전체는 너무 넓다: 옛 광주광역시 구면 광주광역시, 아니면 전라남도(addr_parts가 둘 다 찾게 해 둠)
        wider = "광주광역시" if all(n[-1] in OLD_GWANGJU_GU for n in names) else "전라남도"
    more = f"--months {min(36, months * 2)}처럼 기간을 늘려" if months < 36 else ""
    head = f"최근 {months}개월 '{word}' 주소의 아파트 분양 공고가 없어요. "
    if wider: return head + f"'{wider}'{ro(wider)} 넓히" + ("거나 " + more if more else "") + " 보세요"
    return head + (more + " 보세요" if more else "가장 긴 기간으로 봐도 없으니 이웃 시·군 이름으로 넣어 보세요")

def main(argv):
    argv = split_lumped(argv, ("--months",))
    words = positionals(argv, ("--months",))
    if not {"-h", "--help"} & set(argv):   # --region 성남처럼 옵션을 잘못 쓰면 사용법보다 그 안내가 먼저
        unknown_opts(argv, ("--months",), 'python3 subscription.py "성남" --months 6')
    if not words or not words[0].strip() or {"-h", "--help"} & set(argv):
        usage('사용법: python3 subscription.py "<지역 이름 일부>" [--months 6]  예: python3 subscription.py "성남"', argv)
    months = int_opt(argv, "--months", 6, 1, 36)
    # 따옴표 없이 「화성 동탄」처럼 띄어 넣으면 낱말이 나뉘어 들어온다: 앞 낱말(화성)만 쓰면 병점·향남까지 섞이니 합친다
    words = [" ".join(w.strip() for w in words if w.strip())]
    out = notices(words[0], months)
    today = datetime.date.today().isoformat()
    attach_all(out[:MAX_COMPETITION], today)
    for n in out[MAX_COMPETITION:]:   # 11번째부터는 API를 아끼느라 경쟁률을 안 붙인다: 비어 있는 이유를 같이 적는다
        n["competition_note"] = (f"경쟁률은 최근 공고 {MAX_COMPETITION}곳까지만 붙였어요. "
                                 "이 공고는 url의 청약홈 페이지에서 보거나, 지역을 좁히거나 --months를 줄여 다시 찾아 주세요")
    mixed = mixed_region_note(words[0], out)
    if mixed: print(mixed, file=sys.stderr)
    print(json.dumps(out or {"results": [], "note": empty_note(words[0], months)}, ensure_ascii=False, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
