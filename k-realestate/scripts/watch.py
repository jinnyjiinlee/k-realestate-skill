"""관심 단지 감시: 지난 확인 이후 새 거래 중 신고가·급매(최근 시세보다 5% 이상 싼 중개거래)를 알려준다.
관심 목록: ~/.config/k-realestate/watch.json  [{"area":"마포구","apt":"마포래미안푸르지오","size":84}]
usage: python3 watch.py            → 새 소식만 출력(없으면 '새 거래 없음')
       python3 watch.py add 마포구 마포래미안푸르지오 84
       python3 watch.py summary   → 감시 중인 단지마다 지금 시세·최고가 대비·마지막 거래·전세가율·새 전세 흐름을 한 줄씩
       python3 watch.py summary 2 | summary 래미안  → list 번호나 단지 이름(일부)으로 그 단지만
       python3 watch.py summary --jeonse-months 36  → 새 전세 흐름을 3년 치로(12~36, analyze와 같은 기준)
       python3 watch.py list | remove [지역] <단지명> [전용㎡] [--dong 동]  (전용㎡ 없이 넣으면 그 단지의 평형 전부,
         같은 이름이 다른 지역·동에도 있으면 지역이나 --dong으로 어느 쪽인지 정해야 뺀다)
       python3 watch.py remove 2 [3 …]  → list에 붙은 번호로 빼기(같은 이름이 여러 곳일 때 편함)
단지 이름은 analyze.py와 같은 규칙으로 고른다(흔한 이름 '현대'가 '현대백조'까지 섞이지 않게, 같은 이름 다른 동 분리).
추가할 때 지역·단지 이름을 바로 확인하고 지난 거래를 기준으로 저장한다(오타면 등록하지 않음).
인증키가 없거나 접속이 안 되면 일단 등록하고, 처음 확인할 때 기준만 저장하고 알림을 보내지 않는다."""
import collections, datetime, difflib, json, re, sys, pathlib
from common import usage, int_opt, split_lumped, write_atomic, josa, ro, apt_word, basis_span
from rt import (typo_names, suggest_names, several_names, several_names_msg, load_sgg, busy_complexes, months_back, collect, match_complex, prefixed_dong, is_generic_name, locate_complex, resolve_sgg, province_name, AmbiguousRegion, apt_name, dong_name, is_direct,
                sale_rows, broker_rows, deal_price, deal_order, deal_date, area_type, is_unusual, peak_deal, SAME_SIZE_M2, find_sgg, find_sgg_addr)
from analyze import (split_words as split_add_args, is_size_word, order_mixup, sibling_gu_hit, sibling_gu_text, recent_price, narrow, parse_area, pyeong_big_hint, pyeong_small_hint, pick_area, med_price, jeonse_block, complex_seqs,
                     fresh_jeonse, jeonse_trend, JEONSE_LINE_MONTHS, JEONSE_MONTHS_MAX, merged_label)

CFG = pathlib.Path.home() / ".config" / "k-realestate" / "watch.json"
STATE = pathlib.Path.home() / ".cache" / "k-realestate" / "watch_state.json"
CHEAP = 0.95        # 최근 시세의 95% 미만이면 급매
SIZE_TOL_M2 = 3     # 등록한 전용㎡에서 ±3㎡까지 같은 평형(감시는 analyze의 ±5보다 좁게)
def label(x): return f'{x["area"]} {x["apt"]}' + (f'({x["dong"]})' if x.get("dong") else "") + f' {x["size"]:g}㎡'   # 목록·추가·중복 안내에 같은 꼴로
REMOVE_EMPTY_MSG = "감시 중인 단지가 없어서 뺄 단지도 없어요. 추가는 지역·단지 이름·전용㎡로 해요. 예: python3 watch.py add 마포구 마포래미안푸르지오 84"
EMPTY_MSG = "감시 중인 단지가 없어요. 먼저 지역·단지 이름·전용㎡로 추가해 주세요. 예: python3 watch.py add 마포구 마포래미안푸르지오 84"

def state_key(it):
    """watch_state.json에서 관심 단지 하나를 가리키는 키."""
    return f'{it["area"]}|{it["apt"]}|{it["size"]}' + (f'|{it["dong"]}' if it.get("dong") else "")   # 동이 없던 예전 키는 그대로

def load_state():
    """지난 확인 기준. 파일이 없거나 깨졌으면 빈 기준(이번엔 기준만 다시 저장)."""
    try: st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    except (ValueError, OSError): return {}
    return st if isinstance(st, dict) else {}

def _write(path, text, what):
    """설정 파일 저장. 쓸 수 없으면(권한·디스크 가득) 오류 대신 한 줄로 끝낸다."""
    try: write_atomic(path, text)
    except OSError as e:
        blocker = next((d for d in pathlib.Path(path).parents if d.exists() and not d.is_dir()), None)
        if blocker:   # ~/.config/k-realestate 자리에 같은 이름 파일이 있으면 「File exists」만 나와 무슨 뜻인지 모른다
            raise SystemExit(f"{what}을 저장하지 못했어요. {blocker} 자리에 폴더가 아니라 같은 이름의 파일이 있어요. "
                             "인증키를 그 파일에 적었다면 파일 이름을 바꿔 두고, 같은 이름의 폴더를 만든 뒤 그 안에 data_go_kr.key로 옮겨 주세요")
        raise SystemExit(f"{what}을 저장하지 못했어요({path}: {e.strerror or e}). 폴더 권한이나 남은 디스크 용량을 확인해 주세요")

def save_state(st):
    _write(STATE, json.dumps(st, ensure_ascii=False), "지난 확인 기준")

def broken_hint(text):
    """깨진 관심 목록 글자에서 단지 이름을 건져 「지우고 다시 add」 해도 잃지 않게 알려 준다."""
    def field(blk, k):
        m = re.search(rf'"{k}"\s*:\s*"?([^",}}]+)', blk)
        return m.group(1).strip() if m else ""
    names = list(dict.fromkeys(" ".join(filter(None, (field(b, "area"), field(b, "apt"), field(b, "size"))))
                               for b in re.findall(r"\{[^{}]*\}", text) if field(b, "apt")))
    if not names: return ""
    return f". 지우기 전에 적어 두세요(지역 단지 전용㎡), 들어 있던 단지: {', '.join(names[:10])}" + (f" 외 {len(names) - 10}곳" if len(names) > 10 else "")

def load_items():
    """관심 목록. 파일이 없으면 빈 목록, 모양이 깨졌으면 한 줄로 끝낸다."""
    broken = f"관심 목록 파일이 깨졌어요: {CFG}. 파일을 지우고 python3 watch.py add 로 다시 넣어 주세요"
    try: text = CFG.read_text(encoding="utf-8-sig") if CFG.exists() else ""
    except UnicodeDecodeError: raise SystemExit(broken)
    except OSError:   # 권한·폴더: 지우라고 하면 목록을 잃으니 권한부터 보게 한다
        raise SystemExit(f"관심 목록 파일을 읽을 수 없어요: {CFG}. 파일 권한을 확인해 주세요(맥·리눅스: chmod 600 {CFG})")
    broken += broken_hint(text)
    try: items = json.loads(text) if text.strip() else []   # 빈 파일은 빈 목록
    except ValueError: items = None
    if not isinstance(items, list):
        raise SystemExit(broken)
    for i, x in enumerate(items, 1): check_item(i, x)
    for x in items: x["size"] = item_size(x)   # 빠진 값 안내를 먼저 다 본 뒤에 면적을 읽는다
    return items

ITEM_FIELDS = {"area": "지역", "apt": "단지 이름", "size": "전용면적"}

def check_item(i, x):
    """관심 목록 i번째 항목에 빠진 값·못 읽는 값이 있으면 그 항목만 고치게 안내한다(전부 지우라고 하지 않는다).
    손으로 고친 파일의 따옴표 없는 숫자 이름은 글자로 맞춘다."""
    need = ITEM_FIELDS
    miss = [k for k in need if x.get(k) in (None, "")] if isinstance(x, dict) else list(need)
    for k in ("area", "apt", "dong"):   # "apt": 5처럼 따옴표 없는 숫자는 글자로, 목록·묶음은 틀린 값
        v = x.get(k) if isinstance(x, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool): x[k] = f"{v:g}"
        elif v is not None and not isinstance(v, str):
            raise SystemExit(f"관심 목록 {i}번째 항목의 {need.get(k, '동')} 값({json.dumps(v, ensure_ascii=False)})을 못 읽었어요: {CFG}. "
                             f'"마포구"처럼 따옴표 안 글자 하나로 고치거나 그 항목을 지워 주세요')
    if miss:
        raise SystemExit(f"관심 목록 {i}번째 항목에 빠진 게 있어요({'·'.join(need[k] for k in miss)}): {CFG}. "
                         f'그 항목만 {{"area": "마포구", "apt": "마포래미안푸르지오", "size": 84}}처럼 채우거나 지워 주세요(나머지 단지는 그대로 둬도 돼요)')

def item_size(x):
    """항목의 전용면적 → 숫자. 손으로 고친 파일의 "84"·"34평"처럼 글자로 넣은 면적도 읽는다."""
    if isinstance(x["size"], (int, float)) and not isinstance(x["size"], bool): return x["size"]
    try: return parse_area(str(x["size"]))
    except SystemExit: raise SystemExit(f'관심 목록에서 {x["apt"]}의 전용면적({x["size"]})을 못 읽었어요. '
                                        f"{CFG}에서 84처럼 숫자로 고치거나 지우고 다시 add 해 주세요")

def region_key(area):
    """지역 이름 → 같은 곳이면 같은 값('노원구'·'서울 노원구' 둘 다 11350). 못 찾으면 넣은 글자 그대로."""
    return tuple(sorted(c for c, _ in find_sgg_addr(area))) or area.strip()

def already_watching(items, it):
    """같은 지역(이름이 달라도 같은 구면 같음)·단지·면적·동이 이미 목록에 있나."""
    me = (region_key(it["area"]), it["apt"], it["size"], it.get("dong"))
    return any((region_key(x["area"]), x["apt"], x["size"], x.get("dong")) == me for x in items)

def stopped_line(items, i, err):
    """인터넷 끊김·한도 초과로 i번째부터 못 본 단지들을 한 줄로."""
    names = dict.fromkeys(x["apt"] for x in items[i:])   # 같은 단지 다른 평형을 두 번 적지 않게
    return f'[중단] 확인하지 못한 단지: {", ".join(names)}. 이유: {err}'

def same_region(a, b):
    """두 지역 이름이 같은 곳을 가리키나('마포구'·'서울 마포구'). '중구'처럼 여러 곳이면 그중 하나라도 겹치면 같다고 본다."""
    ka, kb = region_key(a), region_key(b)
    if isinstance(ka, tuple) and isinstance(kb, tuple): return bool(set(ka) & set(kb))
    return str(a).strip() == str(b).strip()

def split_region(args, items):
    """remove 첫머리의 지역(「부산 중구」처럼 두세 단어도)을 떼어 낸다. 감시 중인 단지 이름에 든 말은 지역으로 보지 않는다.
    → (지역 또는 None, 남은 인자)"""
    for n in (3, 2, 1):
        if len(args) > n and not any(a.strip() in x["apt"] for a in args[:n] for x in items) and find_sgg(" ".join(args[:n])):
            return " ".join(args[:n]), args[n:]
    return None, args

def same_dong(want, have):
    """--dong 공덕·공덕동 둘 다 받는다."""
    return bool(have) and want.strip() in (have, have[:-1] if have.endswith("동") else have)

def pick_numbers(args, items):
    """remove 2 3처럼 인자가 전부 숫자면 list 번호로 본다(단지 이름이 그 숫자인 경우는 이름으로). → 뺄 목록 또는 None"""
    if not args or not all(a.strip().isdigit() for a in args) or any(x["apt"] == a.strip() for a in args for x in items):
        return None
    nums = sorted({int(a) for a in args})
    bad = [n for n in nums if not 1 <= n <= len(items)]
    if bad:
        raise SystemExit(f"{', '.join(map(str, bad))}번은 목록에 없어요. 지금 목록은 " + ("1번 하나예요" if len(items) == 1 else f"1~{len(items)}번이에요") + ":\n" + numbered(items)
                         if items else EMPTY_MSG)
    return [items[n - 1] for n in nums]

def numbered(items):
    """list·안내에 쓰는 번호 붙은 목록. remove 번호와 같은 순서."""
    return "\n".join(f"{i}. {label(x)}" for i, x in enumerate(items, 1))

def remove_items(items, name, size=None, area=None, dong=None):
    """감시 목록에서 단지 이름(앞뒤 빈칸 무시)이 같은 것을 뺀다. 같은 이름이 없으면 그 글자가 들어간 단지가 하나일 때 그것.
    size(전용㎡)를 주면 그 평형(±3㎡)만, area(지역)·dong(동)을 주면 그곳 것만.
    같은 이름이 다른 지역·동에 둘 이상이고 area·dong이 없으면 어느 쪽인지 묻는다(한꺼번에 몰래 빼지 않게).
    → (남길 목록, 뺀 목록). 없으면 지금 목록이나 그 단지의 평형을 알려주며 끝낸다."""
    name = name.strip()
    if not items: raise SystemExit(EMPTY_MSG)   # 빈 목록에서 remove 래미안: 「에는 감시 중인…」처럼 이름 없는 문장이 되지 않게
    pool = [x for x in items if (not area or same_region(area, x["area"])) and (not dong or same_dong(dong, x.get("dong")))]
    if not pool:
        where = " ".join(w for w in (area, dong) if w)
        raise SystemExit(f"{where}에는 감시 중인 단지가 없어요. 지금 목록: " + (", ".join(label(x) for x in items) or "비어 있음"))
    same = [x for x in pool if x["apt"] == name]
    if not same and name:   # add가 실제 단지 이름으로 바꿔 저장했으면, 넣었던 일부 이름으로도 지울 수 있게(한 단지로 좁혀질 때만)
        part = [x for x in pool if name in x["apt"]]
        apts = sorted({x["apt"] for x in part})
        if len(apts) > 1:
            raise SystemExit(f"'{name}'{josa(name, '이', '가')} 들어간 단지가 여러 곳이에요: {', '.join(apts)}. 정확한 이름으로 넣어 주세요")
        same = part
    if not same:
        raise SystemExit(f"감시 목록에 없는 단지예요: {name}. 지금 목록: " + (", ".join(label(x) for x in pool) or "비어 있음"))
    gone = [x for x in same if size is None or abs(x["size"] - size) <= SIZE_TOL_M2]
    if not gone:
        raise SystemExit(f"{name} {size:g}㎡는 감시 목록에 없어요. 감시 중인 평형: "
                         + ", ".join(f'{x["size"]:g}㎡' for x in same))
    if not (area or dong): ask_which_place(items, gone, name)
    return [x for x in items if x not in gone], gone

def ask_which_place(items, gone, name):
    """뺄 단지가 다른 지역·동 여러 곳에 걸치면(지역 이름이 달라도 같은 구면 한 곳) 어느 쪽인지 묻고 끝낸다."""
    places = []
    for x in gone:
        if not any(same_region(x["area"], a) and x.get("dong") == d for a, d in places): places.append((x["area"], x.get("dong")))
    if len(places) > 1:
        diff_area = not all(same_region(places[0][0], a) for a, _ in places[1:])
        hint = (f'remove {places[0][0]} {name}처럼 지역을 앞에 붙여' if diff_area
                else f'remove {name} --dong {next(d for _, d in places if d)}처럼 동을 붙여')   # 동 없는 곳이 먼저여도 실제 동 이름으로
        raise SystemExit(f"'{name}'{josa(name, '이', '가')} 여러 곳에서 감시 중이에요: {', '.join(f'{items.index(x) + 1}번 {label(x)}' for x in gone)}. "
                         f"어느 곳을 뺄지 {hint} 다시 넣어 주세요(번호로 remove {items.index(gone[0]) + 1}처럼 빼도 돼요)")

def save_items(items):
    _write(CFG, json.dumps(items, ensure_ascii=False, indent=1), "관심 단지 목록")

def deal_key(r):
    """거래 하나를 가리키는 키(watch_state.json에 저장되니 형식을 바꾸면 기준이 전부 새 거래로 보인다)."""
    return f'{r["aptNm"]}|{r["dealYear"]}{int(r["dealMonth"]):02d}{int(r["dealDay"]):02d}|{r["floor"]}|{r["dealAmount"]}'

def tag_of(r, peak, ref):
    """새 거래 하나의 꼬리표: 직거래 · 신고가(지난 최고가 초과) · 특이(시세보다 20% 넘게 쌈: 지분·가족 간 등 의심)
    · 급매(최근 시세의 95% 미만) · 거래."""
    p = deal_price(r)
    if is_direct(r): return "직거래"
    if peak and p > peak: return "신고가"
    if ref and p < ref and is_unusual(p, ref): return "특이"
    if ref and p < ref * CHEAP: return "급매"
    return "거래"

def complex_pick(item, fix_name=False):
    """관심 단지 하나의 지난 24개월 매매(해제 뺌, 같은 동, 모든 평형)
    → (지역 코드, 거래들, 고른 이름들, 이름 후보[(이름, 거래수)], 같은 이름 단지가 있는 다른 동들). 이름을 못 찾으면 ValueError.
    item에 dong이 있으면(add 때 고정) 그 동만 본다. fix_name(add 때)이면 1~4단지를 합쳐 본 짧은 이름을 공통 이름으로 바꿔 둔다."""
    if is_generic_name(item["apt"]):   # 이름이 아닌 말이면 구 전체 거래를 받기 전에 멈춘다(API 호출 아끼기)
        raise ValueError(f"'{item['apt']}'만으로는 단지를 고를 수 없어요. 단지 이름을 넣어 주세요(예: watch.py add 마포구 마포래미안푸르지오 84)")
    code, _ = locate_complex(item["area"], item["apt"])
    rows = sale_rows(collect("trade", code, 24))
    cands = match_complex(rows, item["apt"])
    if not any(c for _, c in cands):
        alt = sibling_gu_hit(code, load_sgg().get(code, ""), item["apt"], typo=not typo_names(rows, item["apt"]))   # 에코시티를 완산구로 넣음 → 덕진구에 있다고
        if alt:
            city, gu, head = sibling_gu_text(alt)
            more = f". {head}. " + (f"그 단지라면 지역을 '{city} {gu}', 단지를 '{alt['apt']}'로 넣어 다시 add 해 주세요" if alt.get("typo")
                                    else f"지역을 '{city} {gu}'로 넣어 다시 add 해 주세요")
        elif parts := several_names(item["apt"]):   # '래미안푸르지오, 마포자이'를 한 칸에
            more = ". " + several_names_msg(parts, f'python3 watch.py add "{item["area"]}" "{parts[0]}" {item["size"]:g}')
        elif cands: more = f'(비슷한 이름: {", ".join(suggest_names([n for n, _ in cands], item["apt"])[:3])})'
        else:   # analyze와 같이 거래 많은 단지로 이름 고르는 길을 준다
            busy = [n for n, _ in busy_complexes(rows)]
            more = f". 이 지역에서 거래가 많은 단지: {', '.join(busy)}. 단지 이름을 짧게(예: 래미안, 푸르지오) 넣어 보세요" if busy else ""
        raise ValueError(f'{item["area"]}에서 \'{item["apt"]}\' 거래를 못 찾았어요' + more)
    mine, names, dong, counts = narrow(rows, item["apt"], cands, item.get("dong"))   # analyze와 같은 좁히기
    if dong is None: raise ValueError(f"{item['dong']}에는 '{item['apt']}' 거래가 없어요(거래 있는 동: {', '.join(sorted(counts))})")
    if item.get("dong") or prefixed_dong(rows, item["apt"]): item["dong"] = dong   # '사파'로 넣었으면 '사파동'으로, '여의도시범'은 여의도동을 저장(이름이 '시범'으로 바뀌어도 그 동만)
    if fix_name and len(names) > 1: item["apt"] = merged_name(rows, item, names)
    return code, mine, names, cands, sorted(d for d in counts if d != dong)

def merged_name(rows, item, names):
    """'래미안'으로 1~4단지를 합쳐 봤으면 공통 이름('마포래미안푸르지오')으로. 바꾼 이름으로 다시 좁혀도 같은 단지들이 나올 때만 바꾼다
    (공통 이름이 그대로 한 단지 이름이면 그 단지만 보게 되니까). 안 되면 넣은 이름 그대로."""
    label = merged_label(names, item["apt"])
    if label == item["apt"]: return label
    again = narrow(rows, label, match_complex(rows, label), item.get("dong"))
    return label if again[2] is not None and set(again[1]) == set(names) else item["apt"]

def resolve_name(it, names, cands, asked=None):
    """'아이파크'처럼 이름 일부나 다른 표기('범어SK뷰')로 넣었으면 실제로 고른 단지 이름으로 바꿔 저장 → 안내 한 줄(바꿀 게 없으면 "").
    일부 이름 그대로 두면 목록·요약에 어느 단지인지 안 보이고, 나중에 같은 지역에 비슷한 이름이 늘면 다른 단지로 바뀐다."""
    if it["apt"] in names: return ""
    if len(names) > 1:   # 1~4단지처럼 합쳐 보는 이름: 공통 이름(merged_name)으로 둬야 다음 확인도 analyze처럼 전부 합쳐 본다
        names, asked = sorted(names), asked or it["apt"]
        head = f"'{asked}'{ro(asked)} 넣은 단지를 {it['apt']}{ro(it['apt'])} 등록했어요. " if asked != it["apt"] else f"'{asked}'{ro(asked)} "
        return head + f"{', '.join(names)}{josa(names[-1], '을', '를')} 합쳐서 봐요\n"
    asked, it["apt"] = it["apt"], names[0]
    others = [n for n, c in cands if c and n not in names][:3]
    if not others: return f"실거래 자료에 적힌 이름 {it['apt']}{ro(it['apt'])} 등록했어요('{asked}'{ro(asked)} 찾음)\n"
    return (f"'{asked}'{ro(asked)} 찾은 단지 중 거래가 가장 많은 {it['apt']}{ro(it['apt'])} 등록했어요"
            f"(다른 후보: {', '.join(others)}. 다른 단지면 remove 하고 정확한 이름으로 다시 add 해 주세요)\n")

def size_type(rows, size):
    """등록 면적에 맞는 실제 평형(analyze의 area_type, 84.97 → 84) 하나. ±3㎡ 안에서 가장 가까운 것, 같으면 거래 많은 것.
    ±3㎡ 안을 통째로 묶으면 한 단지의 83㎡·85.9㎡처럼 다른 평형이 섞여 시세·최고가가 틀어진다."""
    counts = collections.Counter(map(area_type, rows))
    near = [t for t in counts if abs(t - size) <= SIZE_TOL_M2]
    return min(near, key=lambda t: (abs(t - size), -counts[t])) if near else None

def same_size(rows, size):
    t = size_type(rows, size)
    return [r for r in rows if area_type(r) == t] if t is not None else []

def complex_deals(item):
    """관심 단지 하나의 지난 24개월 매매 중 등록 평형(±3㎡ 안 가장 가까운 평형 하나)만."""
    return same_size(complex_pick(item)[1], item["size"])

def snap_size(rows, size):
    """등록 면적(±3㎡)에 거래가 없는데 ±5㎡ 안에 거래 있는 평형이 있으면 그 평형(평 단위로 넣어 조금 어긋난 경우)."""
    if not rows or same_size(rows, size): return size
    area, _ = pick_area(rows, size)
    return area if abs(area - size) <= SAME_SIZE_M2 else size

def brokered(rows):
    """중개거래만 날짜순(오래된 것 → 최근). market·peak_deal에 넘기는 꼴."""
    return sorted(broker_rows(rows), key=deal_order)

def market(brk):
    """중개거래(오래된 것 → 최근)로 (최고가, 최근 5건 중위). 최근 5건은 날짜 기준(값 상위 5건 아님)."""
    peak = max(map(deal_price, brk), default=0)
    return peak, med_price(brk[-5:]) or 0   # 짝수 건이면 가운데 두 값 평균(analyze와 같은 중위)

def summary_ref(brk):
    """summary의 최근 시세: analyze와 같은 기준(최근 6개월 최신 3건 중위, 없으면 마지막 거래부터 6개월 안 최신 3건) → (시세, 쓴 거래들).
    알림의 급매 기준(market, 최근 5건)과는 따로 둔다: 요약 숫자는 리포트와 같아야 한다."""
    return recent_price(brk, months_back(6))

def eok_dec(v):
    """만원 → 소수 둘째 자리 억(15.38억). 한 줄 요약·알림용(리포트의 report.eok는 「15억 3,800만」)."""
    return f"{v / 10000:.2f}억"

def jeonse_of(code, rows, mine, ref, jm=JEONSE_LINE_MONTHS):
    """summary용 전세: analyze와 같은 jeonse_block(최근 6개월 순수 전세 중위, 같은 동·같은 평형, 단지 번호도 봄)
    + analyze와 같은 jeonse_trend(최근 jm개월(기본 12, --jeonse-months) 중 앞 3달 → 최근 3달 새 전세 중위, 건수가 모자라면 없음).
    rows = 같은 단지 모든 평형, mine = 감시 평형, ref = 최근 시세. 전월세를 못 받으면(미신청·끊김) None."""
    if not mine or not ref: return None
    try: rents = collect("rent", code, jm)   # analyze와 같은 달 수라 캐시를 같이 쓴다
    except SystemExit: return None   # 전세만 빼고 매매 요약은 그대로 보여 준다
    names, area, dong, seqs = {apt_name(r) for r in rows}, area_type(mine[0]), dong_name(rows[0]), complex_seqs(rows)
    out = jeonse_block(rents, names, area, ref, months_back(6), dong, seqs)
    trend = jeonse_trend(fresh_jeonse(rents, names, area, dong, seqs), months_back(jm))
    if trend: out["trend"] = trend
    return out

def jeonse_text(j):
    """전세 한 토막: ' · 전세 5.20억(전세가율 56.5%, 최근 6개월 4건)'. 이 평형 전세 신고가 없으면 그렇다고."""
    if not j: return ""
    if not j.get("jeonse_median"): return " · 최근 6개월 이 평형 전세(월세 0) 신고 없음"
    # 새 계약이 모자라 5% 상한 갱신 계약까지 섞었으면 그렇다고(analyze basis_note와 같은 경우, 지금 시세보다 낮게 보일 수 있다)
    mixed = ", 갱신 계약 섞여 실제보다 낮을 수 있음" if j.get("basis_note") else ""
    public = f', 공공임대로 보이는 같은 금액 {j["public_excluded"]}건 뺌' if j.get("public_excluded") else ""
    return f' · 전세 {eok_dec(j["jeonse_median"])}(전세가율 {j["ratio_pct"]:.1f}%, 최근 6개월 {j["n"]}건{mixed}{public})' + jeonse_trend_text(j.get("trend"))

def jeonse_trend_text(t):
    """새 전세 흐름 한 토막: ' · 새 전세 2026.01~2026.03 5.00억 → 2026.10~2026.12 5.20억(+4.0%)'. 건수가 모자라 흐름이 없으면 빈 문자열."""
    if not t or t.get("change_pct") is None: return ""
    c = t["change_pct"]
    move = "그대로" if abs(c) < 0.5 else f"{c:+.1f}%"
    return f' · 새 전세 {t["from_months"]} {eok_dec(t["from"])} → {t["to_months"]} {eok_dec(t["to"])}({move})'

def peak_skip_text(lone, wait):
    """최고가에서 뺀 거래 안내를 괄호 하나로: '(앞뒤 시세보다 15% 넘게 비싼 1건, 뒤 거래로 확인 전인 튀는 최근 거래 1건 뺌)'."""
    parts = ([f"앞뒤 시세보다 15% 넘게 비싼 {len(lone)}건"] if lone else []) + \
            ([f"뒤 거래로 확인 전인 튀는 최근 거래 {len(wait)}건"] if wait else [])
    return f"({', '.join(parts)} 뺌)" if parts else ""

def last_day_deals(brk):
    """마지막 거래일의 중개거래(3건까지). 신고 자료엔 시각이 없어 그날 거래는 다 같이 보여 준다."""
    return [r for r in brk if deal_order(r) == deal_order(brk[-1])][:3]

def last_deal_text(brk, ref):
    """summary의 마지막 거래 토막: ' · 마지막 거래 2026.12.10 2.58억·2.31억(같은 날 2건)'. brk = 중개거래(오래된 것 → 최근).
    마지막 날 거래가 여러 건이면 3건까지 다 보인다: 신고 자료엔 시각이 없어 어느 게 마지막인지 모르고, 한 건만 고르면
    analyze 최근 거래 목록과 다른 값을 보였다(창원 성원 59㎡ 2026.12.10 2.58억·2.31억 중 summary는 2.31억만)."""
    day = last_day_deals(brk)
    odd = any(is_unusual(deal_price(r), ref) for r in day)
    return (f' · 마지막 거래 {deal_date(brk[-1])} {"·".join(eok_dec(deal_price(r)) for r in day)}'
            + (f'(같은 날 {len(day)}건)' if len(day) > 1 else "")
            + ("(시세와 20% 넘게 차이 나는 특이 거래" + (" 섞임)" if len(day) > 1 else ")") if odd else ""))

def summary_facts(item, mine):
    """summary_line·summary_data가 같이 쓰는 숫자를 한 번에: 거래 평형(감시 평형과 다를 때만), 중개거래,
    최근 시세와 쓴 거래, 최고가 거래와 뺀 거래(혼자 튀는 비싼 거래는 analyze와 같은 기준으로 뺌), 최고가 대비 %.
    중개거래가 없으면 brk만 빈 목록."""
    t = area_type(mine[0]) if mine and mine[0].get("excluUseAr") else None
    f = {"trade_size": t if t is not None and t != int(item["size"]) else None, "brk": brokered(mine)}
    if not f["brk"]: return f
    f["ref"], f["used"] = summary_ref(f["brk"])
    f["top"], f["lone"], f["wait"] = peak_deal(f["brk"])
    f["peak"] = deal_price(f["top"])
    # 중개거래가 1건뿐이면 시세와 최고가가 같은 거래라 「최고가 수준」은 비교가 아니다(헬리오시티 150㎡ 2026-12) → None
    f["gap"] = (f["ref"] / f["peak"] - 1) * 100 if len(f["brk"]) > 1 else None
    return f

def summary_line(item, mine, jeonse=None, num=None, facts=None):
    """감시 단지 하나를 한 줄로: 최근 시세 · 24개월 최고가 대비 · 마지막 거래 · 24개월 거래 수(직거래는 시세에서 뺌)
    · 전세(jeonse = jeonse_block 결과, 없으면 생략). num을 주면 「- 」 대신 list 번호(「2. 」)로 시작한다.
    facts = 이미 구한 summary_facts(summary_data가 다시 계산하지 않게)."""
    f = facts or summary_facts(item, mine)
    head = (f"{num}. " if num else "- ") + label(item) + (f'(거래 평형 {f["trade_size"]}㎡)' if f["trade_size"] is not None else "") + ": "
    brk = f["brk"]
    if not brk:
        return head + "지난 24개월 중개거래가 없어요" + (f' (직거래 {len(mine)}건만 있음)' if mine else "")
    used = f["used"]
    n = f"{len(used)}건 중위" if len(used) > 1 else "1건"   # 1건이면 「중위」가 아니라 그 거래 값
    basis = (f"최근 거래 {n}" if used[0]["ym"] in months_back(6) else f"최근 6개월 거래가 없어 마지막 {n}")   # 「최근 6개월 3건」은 6개월에 3건뿐인 걸로 읽힌다(실제 80건)
    peak = (" · 거래가 1건뿐이라 최고가 비교 없음" if f["gap"] is None
            else f' · 24개월 최고가 {eok_dec(f["peak"])}' +   # analyze는 36개월에서 찾아 값이 다를 수 있어 기간을 붙인다
            # 마지막 거래가 곧 최고가면 「최고가 대비 -3.7%」가 값이 내려간 걸로 읽힌다(도룡에스케이뷰 2026-11 13.5억)
            ("(마지막 거래)" if deal_date(f["top"]) == deal_date(brk[-1]) else "") +
            (" · 지금이 최고가 수준" if f["gap"] > -0.5 else f' 대비 {f["gap"]:.1f}%'))
    return (head + f'최근 시세 {eok_dec(f["ref"])}({basis})' + peak +
            peak_skip_text(f["lone"], f["wait"]) + last_deal_text(brk, f["ref"]) +
            f' · 24개월 {len(brk)}건' + (f'(직거래 {len(mine) - len(brk)}건 따로)' if len(mine) > len(brk) else "")
            + jeonse_text(jeonse))

def jeonse_data(jeonse):
    """summary --json의 전세 칸: jeonse_block 결과에서 리포트 표가 쓰는 것만."""
    j = {"median": jeonse.get("jeonse_median"), "ratio_pct": jeonse.get("ratio_pct"), "n": jeonse.get("n")}
    if jeonse.get("basis_note"): j["mixed_renewals"] = True
    if jeonse.get("public_excluded"): j["public_excluded"] = jeonse["public_excluded"]
    tr = jeonse.get("trend")
    if tr and tr.get("change_pct") is not None:
        j["trend"] = {k: tr[k] for k in ("from_months", "from", "to_months", "to", "change_pct")}
    return j

def summary_data(item, mine, jeonse=None, num=None, facts=None):
    """summary --json 한 단지: summary_line과 같은 숫자를 칸으로(금액은 만원). 결정 리포트 spec "watch"에 통째로 넣는다.
    line = 같은 단지의 summary 한 줄(말로 전할 때 그대로 읽는다). facts = 이미 구한 summary_facts."""
    f = facts or summary_facts(item, mine)
    d = {"num": num, "label": label(item), "line": summary_line(item, mine, jeonse, num, f)}
    if f["trade_size"] is not None: d["trade_size"] = f["trade_size"]
    brk = f["brk"]
    if not brk:
        d.update(no_broker=True, direct_24m=len(mine)); return d
    used = f["used"]
    d.update(price=f["ref"], price_n=len(used), price_recent=used[0]["ym"] in months_back(6),
             price_basis=basis_span(deal_date(r)[:7] for r in used),
             peak=f["peak"], peak_date=deal_date(f["top"]), from_peak_pct=None if f["gap"] is None else round(f["gap"], 1),
             last_date=deal_date(brk[-1]), last_prices=[deal_price(r) for r in last_day_deals(brk)],
             trades_24m=len(brk), direct_24m=len(mine) - len(brk))
    if f["lone"] or f["wait"]: d["peak_skipped"] = len(f["lone"]) + len(f["wait"])
    if jeonse: d["jeonse"] = jeonse_data(jeonse)
    return d

def check(item, seen, mine=None):
    """→ (알림 문장들, 이번에 본 거래 키들). 이름을 못 찾으면 ValueError. mine을 주면 다시 받지 않는다."""
    if mine is None: mine = complex_deals(item)
    old = [r for r in mine if deal_key(r) in seen]
    new = [r for r in mine if deal_key(r) not in seen]
    peak, ref = market(brokered(old))
    msgs = []
    for r in sorted(new, key=deal_order):
        when = deal_date(r)   # analyze last_deals와 같은 꼴(2026.09.21)
        tag = tag_of(r, peak, ref)
        if not is_direct(r): peak = max(peak, deal_price(r))   # 새 거래끼리도 순서대로 신고가를 따진다
        msgs.append(f'[{tag}] {apt_name(r)} {area_type(r)}㎡ {r["floor"]}층 '
                    f'{eok_dec(deal_price(r))} ({when})' +
                    (" - 시세보다 20% 넘게 싸요. 지분·가족 간 거래일 수 있으니 급매로 보기 전에 확인하세요" if tag == "특이" else ""))
    return msgs, [deal_key(r) for r in mine]

REMOVE_USAGE = "watch.py remove [지역] <단지명> [전용㎡] [--dong 동]  또는  remove <list 번호>"
USAGE = ("사용법: python3 watch.py                       → 새 신고가·급매·특이·직거래 확인\n"
         "        python3 watch.py add <지역> <단지명> <전용㎡> [--dong 동]  예: python3 watch.py add 마포구 마포래미안푸르지오 84\n"
         "        python3 watch.py summary [번호|단지명] [--json] [--jeonse-months 36]  → 단지마다 지금 시세·최고가 대비·마지막 거래·전세가율·새 전세 흐름 한 줄(번호·이름을 주면 그 단지만, --json은 결정 리포트 spec \"watch\"용, --jeonse-months는 새 전세 흐름 기간 12~36개월)\n"
         "        python3 watch.py list                  → 감시 중인 단지를 번호와 함께 보기\n"
         "        python3 " + REMOVE_USAGE + " → 감시 그만하기(전용㎡ 없으면 그 단지 평형 전부, 같은 이름이 여러 곳이면 지역이나 --dong)")
CMDS = ("add", "list", "remove", "summary")
# 명령을 한글이나 다른 영어 낱말로 넣었을 때 짐작(바로 실행하지 않고 영어 명령을 알려 준다)
CMD_ALIASES = {**dict.fromkeys(("추가", "등록", "더하기", "넣기", "new", "append", "insert", "plus"), "add"),
               **dict.fromkeys(("삭제", "빼기", "해제", "제거", "지우기", "delete", "del", "rm", "drop", "unwatch"), "remove"),
               **dict.fromkeys(("목록", "보기", "리스트", "ls", "show"), "list"),
               **dict.fromkeys(("요약", "현황", "시세", "status", "report"), "summary"),
               **dict.fromkeys(("확인", "체크", "검사"), "check")}

def summary_pick(args, items):
    """summary 뒤 인자로 볼 단지 고르기 → [(list 번호, 단지)]. 없으면 전부, 숫자면 list 번호(remove와 같은 규칙),
    아니면 [지역] 단지 이름(같은 이름 → 없으면 이름 일부가 든 단지 전부. 보기만 하니 여럿이어도 다 보여 준다), 지역만 주면 그 지역 단지 전부."""
    args = [a.strip() for a in args if a.strip()]
    if not args: return list(enumerate(items, 1))
    nums = [a[:-1] if a.endswith("번") and a[:-1].isdigit() else a for a in args]   # 「2번」도 번호로
    picked = pick_numbers(nums, items)
    if picked is None:
        area, rest = split_region(args, items)   # 「마포구 래미안」처럼 지역을 앞에 붙여도
        pool = [x for x in items if not area or same_region(area, x["area"])] if rest else items
        name = " ".join(rest if rest else args)
        picked = [x for x in pool if x["apt"] == name] or [x for x in pool if name.replace(" ", "") in x["apt"].replace(" ", "")]
        if not picked and not area and find_sgg(name):   # 「summary 수성구」: 그 지역 단지 전부
            picked = [x for x in items if same_region(name, x["area"])]
        if not picked:
            what = f"{name}에는 감시 중인 단지가 없어요" if not area and find_sgg(name) else f"감시 목록에 없는 단지예요: {' '.join(args)}"
            raise SystemExit(f"{what}. 번호나 이름으로 골라 주세요(예: summary 1). 지금 목록:\n" + numbered(items))
    return [(items.index(x) + 1, x) for x in picked]

def summary_note(jm=JEONSE_LINE_MONTHS):
    """summary 끝 안내. 새 전세 흐름 기간은 --jeonse-months를 따른다(12 → 1년, 24 → 2년, 그 밖엔 N개월)."""
    span = f"{jm // 12}년" if jm % 12 == 0 else f"{jm}개월"
    return ("시세는 중개거래만, 최근 1~2달 거래는 아직 신고 전이라 빠져 있을 수 있어요. 전세가율 = 최근 6개월 전세 중위(새 계약이 2건 이상이면 5% 상한 갱신 계약은 뺌) ÷ 최근 시세. "
            f"새 전세 흐름 = {span} 중 앞 3달과 최근 3달 새 계약 중위(두 구간 모두 2건 이상일 때만)")

def cmd_summary(items, args=(), as_json=False, jm=JEONSE_LINE_MONTHS):
    """단지마다 한 줄 요약(args로 list 번호·단지 이름을 주면 그 단지만). 기준(watch_state)은 건드리지 않는다:
    요약을 봐도 다음 알림이 사라지지 않게. as_json이면 단지마다 summary_data를 묶어 JSON 하나로.
    jm = 새 전세 흐름 기간(개월, --jeonse-months). → 종료코드"""
    if not items: raise SystemExit(EMPTY_MSG)
    chosen = summary_pick(args, items)
    out, code_ = [], 0
    for i, (n, it) in enumerate(chosen):
        try:
            code, rows, *_ = complex_pick(it)
            mine = same_size(rows, it["size"])
            facts = summary_facts(it, mine)   # 시세·최고가를 한 번만 구해 전세가율·한 줄·JSON이 같이 쓴다
            jeonse = jeonse_of(code, rows, mine, facts.get("ref"), jm)
            if as_json: out.append(summary_data(it, mine, jeonse, n, facts))
            else: print(summary_line(it, mine, jeonse, n, facts))
        except (AmbiguousRegion, ValueError) as e:
            if as_json: out.append({"num": n, "label": label(it), "error": str(e)})
            else: print(f'{n}. [확인 필요] {it["apt"]}: {e}')
        except SystemExit as e:
            if not as_json: print(stopped_line([x for _, x in chosen], i, e)); return 1
            # JSON: 못 본 단지도 하나씩 남겨 리포트 표에서 빠지지 않게(이름이 이미 label에 있으니 이유만)
            out += [{"num": m, "label": label(x), "error": str(e)} for m, x in chosen[i:]]
            code_ = 1; break
    if as_json:
        res = {"date": datetime.date.today().isoformat(), "items": out, "note": summary_note(jm)}
        if jm != JEONSE_LINE_MONTHS: res["jeonse_months"] = jm   # analyze의 jeonse.months처럼 기본과 다를 때만
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else: print(summary_note(jm))
    return code_

def cmd_remove(items, args, dong=None, area=None):
    """remove [지역] <단지명> [전용㎡] [--area 지역] [--dong 동]. add처럼 지역을 앞에 넣어도 받는다."""
    args = [a for a in args if a.strip()]
    if not items: raise SystemExit(REMOVE_EMPTY_MSG)
    if not args:
        raise SystemExit("사용법: " + REMOVE_USAGE + "  (목록은 python3 watch.py list)")
    picked = None if (area or dong) else pick_numbers(args, items)   # remove 2 3: list 번호로
    if picked is not None:
        return finish_remove(items, picked)
    if not area: area, args = split_region(args, items)   # add처럼 「마포구 래미안 84」 지역부터 넣은 경우
    if len(args) > 2: raise SystemExit("사용법: " + REMOVE_USAGE)
    return finish_remove(items, remove_items(items, args[0], parse_area(args[1]) if len(args) > 1 else None, area, dong)[1])

def finish_remove(items, gone):
    """목록에서 빼고 지운 단지의 지난 기준도 정리한다. → 종료코드"""
    keep = [x for x in items if x not in gone]
    save_items(keep)
    st = load_state()   # 지운 단지의 지난 기준도 같이 지워서, 다시 등록하면 처음부터 기준을 잡게
    for x in gone: st.pop(state_key(x), None)
    save_state(st)
    print("감시 해제:", ", ".join(label(x) for x in gone))
    return 0

def no_size_msg(it, rows):
    """단지 거래는 있는데 등록 평형 거래가 없을 때: 거래 있는 평형을 많은 순으로 알려 준다."""
    top = collections.Counter(map(area_type, rows)).most_common(3)
    return (f"{apt_word(it['apt'])}는 지난 24개월 전용 {it['size']:g}㎡ 거래가 없어요. 거래 있는 평형: "
            + ", ".join(f"{a}㎡ {n}건" for a, n in top) + f". 이 중 하나로 다시 넣어 주세요(예: add {it['area']} {it['apt']} {top[0][0]})")

def baseline(it):
    """새로 넣는 단지의 이름·평형을 확인하고 지난 24개월 거래를 기준으로 저장 → 안내 문장.
    면적은 거래 있는 평형으로 맞춰 it["size"]를 바꿀 수 있다. 이름을 못 찾으면 SystemExit(등록 안 함)."""
    note = ""
    try:
        asked = it["apt"]
        _, rows, names, cands, other_dongs = complex_pick(it, fix_name=True)
        note = resolve_name(it, names, cands, asked)
        if other_dongs and rows and not it.get("dong"):   # 같은 이름 단지가 다른 동에도 있으면 고른 동을 고정한다(나중에 거래 수가 바뀌어도 다른 단지로 안 넘어가게)
            it["dong"] = dong_name(rows[0])
            note += (f"같은 이름 단지가 {', '.join(other_dongs)}에도 있어서 거래가 가장 많은 {it['dong']} 단지로 등록했어요. "
                     f"다른 동이면 remove 하고 add 끝에 --dong {other_dongs[0]}처럼 붙여 다시 넣어 주세요\n")
        size = snap_size(rows, it["size"])
        if size != it["size"]:
            note += f"전용 {it['size']:g}㎡ 거래가 없어서 거래가 있는 {size:g}㎡ 평형으로 등록했어요\n"
            it["size"] = size
        mine = same_size(rows, size)
        if rows and not mine:   # 단지는 있는데 이 평형 거래가 없으면 평생 「새 거래 없음」만 나오니 등록하지 않는다
            raise ValueError(no_size_msg(it, rows))
        _, keys = check(it, set(), mine)
        st = load_state(); st[state_key(it)] = keys; save_state(st)
        return note + (f"지난 24개월 거래 {len(keys)}건을 기준으로 저장했어요. 다음부터 새 거래만 알려줘요" if keys else
                       f"지난 24개월 {it['size']:g}㎡ 거래가 한 건도 없어요. 면적이 맞는지 analyze.py의 areas(평형별 거래 수)로 확인해 주세요")
    except (AmbiguousRegion, ValueError) as e: raise SystemExit(f"등록하지 않았어요. {e}")
    except SystemExit as e:   # 키 없음·접속 끊김: 등록은 하고 이름 확인은 처음 실행할 때
        return f"등록은 했지만 지금은 거래를 확인하지 못했어요. 이름 확인은 처음 실행할 때 해요.\n이유: {e}"

def say_watching(it):
    """add한 단지가 이미 목록에 있을 때 한 줄(오류 아님) → 종료코드 0."""
    print(f"이미 감시 중인 단지예요: {label(it)}")
    return 0

def add_item(args, dong=None):
    """add 뒤 글자(지역·단지·면적, 따옴표로 묶여도) → 저장할 항목 {"area", "apt", "size"[, "dong"]}.
    빠지거나 순서가 바뀐 입력은 한 줄 안내로 멈춘다(인터넷 없이)."""
    example = "예: python3 watch.py add 마포구 마포래미안푸르지오 84"
    words = " ".join(args).split()
    if len(args) < 3 and len(words) >= 3 and is_size_word(words[-1]):   # '송파구 헬리오시티 84'를 따옴표 하나로 묶음
        args = words
    if len(args) == 2: raise SystemExit(f"전용면적(㎡)이 빠졌어요. 단지 이름 뒤에 넣어 주세요. {example}")
    if len(args) == 1: raise SystemExit(f"단지 이름과 전용면적(㎡)이 빠졌어요. 지역 뒤에 차례로 넣어 주세요. {example}")
    if len(args) < 3: raise SystemExit(f"사용법: python3 watch.py add <지역> <단지명> <전용㎡> [--dong 동]  {example}")
    if len(args) > 3: args = split_add_args(args)
    if not args[0].strip() or not args[1].strip():
        raise SystemExit(f"지역과 단지 이름을 비우지 말고 넣어 주세요. {example}")
    if (mixup := order_mixup(args, "watch.py add")): raise SystemExit(mixup)
    return {"area": args[0].strip(), "apt": args[1].strip(), "size": parse_area(args[2]), **({"dong": dong.strip()} if dong else {})}, args[2]

def cmd_add(items, args, dong=None):
    it, size_raw = add_item(args, dong)
    if already_watching(items, it): return say_watching(it)
    try: resolve_sgg(it["area"])   # 지역 오타는 인터넷 없이 바로 거른다
    except AmbiguousRegion as e:
        if not province_name(it["area"]): raise SystemExit(f"등록하지 않았어요. {e}")
        # '부산 엘시티'처럼 시·도만 넣었으면 단지가 있는 구를 찾아 그 구로 저장한다(매번 시·도 전체를 훑지 않게)
        try: _, it["area"] = locate_complex(it["area"], it["apt"])
        except AmbiguousRegion as e2: raise SystemExit(f"등록하지 않았어요. {e2}")
        if already_watching(items, it): return say_watching(it)
    big = pyeong_big_hint(size_raw)
    small = pyeong_small_hint(size_raw)   # 34 → 34㎡ 거래 없음: 34평(84㎡)을 말했을 수 있다
    try: note = baseline(it)
    except SystemExit as e:
        extra = big or (small if "거래 있는 평형" in str(e) else "")
        raise SystemExit(f"{e}. {extra}" if extra else e)
    if big and note.startswith("등록은 했지만"):   # 인터넷이 안 돼 거래로 못 거른 84평 같은 실수: 등록은 하되 바로 알린다
        note += f"\n{big}(remove 하고 다시 add)"
    if already_watching(items, it): return say_watching(it)   # 면적을 맞춘 뒤 다시 보면 겹칠 수 있다
    items.append(it)
    save_items(items)
    print(f"관심 단지 추가: {label(it)}"); print(note)
    return 0

def cmd_check(items):
    """지난 확인 이후 새 거래만 알린다. 처음 보는 단지는 기준만 저장. 중간에 끊기면 본 데까지 저장하고 1."""
    if not items: raise SystemExit(EMPTY_MSG)
    state = load_state()
    out, baselined, stopped = [], [], None
    for i, it in enumerate(items):
        k = state_key(it)
        try: msgs, keys = check(it, set(state.get(k, [])))
        except (AmbiguousRegion, ValueError) as e:
            out.append(f'[확인 필요] {it["apt"]}: {e}'); continue
        except SystemExit as e:   # 인터넷 끊김·한도 초과: 앞에서 본 단지 결과는 살리고 멈춘다
            stopped = stopped_line(items, i, e); break
        if k in state: out += msgs
        else: baselined.append(it["apt"])   # 처음 보는 단지: 지난 24개월 거래를 '새 거래'로 쏟아내지 않는다
        state[k] = keys
    save_state(state)
    if baselined: print("처음 등록이라 기준만 저장했어요:", ", ".join(baselined))
    if stopped: out.append(stopped)
    if out or not baselined: print("\n".join(out) or "새 거래 없음")
    return 1 if stopped else 0

# 명령마다 받는 옵션 → (뜻, 예). 같은 이름 단지가 여러 동에: add 마포구 래미안 84 --dong 공덕동
# add는 지역이 첫 칸이라 --area를 받지 않는다(넣으면 bad_opt_msg가 remove에서 쓰는 옵션이라고 안내)
OPT_HINT = {"--dong": ("동", "공덕동"), "--area": ("지역", "마포구")}
CMD_OPTS = {"add": ("--dong",), "remove": ("--dong", "--area")}
FLAGS = {"summary": ("--json",)}   # 값 없는 옵션
NUM_OPTS = {"summary": ("--jeonse-months",)}   # 뒤 한 칸이 숫자인 옵션(int_opt로 범위 확인)

# 옵션마다 쓰는 명령과 예(다른 명령에 붙였을 때 안내용)
OPT_WHERE = {"--dong": ("add·remove", "add 마포구 래미안 84 --dong 공덕동"), "--area": ("remove", "remove 래미안 --area 마포구"),
             "--json": ("summary", "summary --json"), "--jeonse-months": ("summary", "summary --jeonse-months 24")}

def bad_opt_msg(bad):
    """받지 않는 --옵션 한 줄. 다른 명령에서 쓰는 옵션(watch.py --json · add … --json)이면 그 명령과 예를, 아니면 사용법을."""
    o = next((b for b in bad if b in OPT_WHERE), None)
    if o: return f"{o} 옵션은 {OPT_WHERE[o][0]} 명령에서 써요. 예: python3 watch.py {OPT_WHERE[o][1]}"
    return f"watch.py에는 --옵션이 없어요: {' '.join(bad)}\n" + USAGE

def take_opts(argv, names):
    """argv에서 names 옵션과 값을 떼어 낸다 → ({옵션: 값}, 남은 argv). 값이 빠졌으면 예를 들어 한 줄로 멈춘다."""
    opts = {}
    for opt in names:
        if opt not in argv: continue
        i = argv.index(opt)
        if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
            what, ex = OPT_HINT[opt]
            raise SystemExit(f"{opt} 뒤에 {what} 이름을 넣어 주세요. 예: {opt} {ex}")
        opts[opt], argv = argv[i + 1], argv[:i] + argv[i + 2:]
    return opts, argv

def main(argv):
    argv = split_lumped(argv, ("--dong", "--area", "--jeonse-months", "--json"))
    if argv and len(argv[0].split()) > 1 and argv[0].split()[0] in CMDS + ("check",):   # 「summary 2」가 따옴표로 한 덩어리
        argv = argv[0].split() + argv[1:]
    if argv[:1] == ["check"]: argv = argv[1:]   # 「watch check」도 기본 확인으로 받는다
    cmd = argv[0] if argv else ""
    if cmd and cmd not in CMDS:   # 도움말·오타 명령은 목록 파일을 읽기 전에 안내(깨진 파일이어도 사용법은 보이게)
        if {"-h", "--help"} & set(argv): usage(USAGE, argv)
        if cmd.startswith("--"): raise SystemExit(bad_opt_msg([cmd]))   # watch check --days 0 · watch.py --json
        near = [CMD_ALIASES[cmd.lower()]] if cmd.lower() in CMD_ALIASES else difflib.get_close_matches(cmd, CMDS, n=1, cutoff=0.6)
        if near:   # 「watch.py 삭제 1」: 명령만 영어로 바꾼 같은 줄을 그대로 보여 준다
            again = " ".join(["python3 watch.py", near[0]] + [f'"{w}"' if " " in w else w for w in argv[1:]])
            raise SystemExit(f"모르는 명령이에요: {cmd}. 혹시 {near[0]}인가요? 명령은 영어로 넣어 주세요. 예: {again}")
        raise SystemExit(f"모르는 명령이에요: {cmd}\n" + USAGE)
    opts, argv = take_opts(argv, CMD_OPTS.get(cmd, ()))
    nums = {}
    for opt in NUM_OPTS.get(cmd, ()):
        nums[opt] = int_opt(argv, opt, JEONSE_LINE_MONTHS, JEONSE_LINE_MONTHS, JEONSE_MONTHS_MAX)
        if opt in argv: i = argv.index(opt); argv = argv[:i] + argv[i + 2:]
    dong = opts.get("--dong")
    flags = {a for a in argv if a in FLAGS.get(cmd, ())}
    argv = [a for a in argv if a not in flags]
    bad = [a for a in argv if a.startswith("--")]
    if bad: raise SystemExit(bad_opt_msg(bad))
    items = load_items()
    if cmd == "list":
        print(numbered(items) + "\n빼려면 python3 watch.py remove <번호>" if items else EMPTY_MSG); return 0
    if cmd == "summary": return cmd_summary(items, argv[1:], "--json" in flags, nums.get("--jeonse-months", JEONSE_LINE_MONTHS))
    if cmd == "remove": return cmd_remove(items, argv[1:], dong, opts.get("--area"))
    if cmd == "add": return cmd_add(items, argv[1:], dong)
    return cmd_check(items)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
