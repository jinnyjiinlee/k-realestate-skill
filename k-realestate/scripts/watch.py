"""관심 단지 감시: 지난 확인 이후 새 거래 중 신고가·급매(최근 시세보다 5% 이상 싼 중개거래)를 알려준다.
관심 목록: ~/.config/k-realestate/watch.json  [{"area":"마포구","apt":"마포래미안푸르지오","size":84}]
usage: python3 watch.py            → 새 소식만 출력(없으면 '새 거래 없음')
       python3 watch.py add 마포구 마포래미안푸르지오 84
       python3 watch.py list | remove <단지명>
단지 이름은 analyze.py와 같은 규칙으로 고른다(흔한 이름 '현대'가 '현대백조'까지 섞이지 않게, 같은 이름 다른 동 분리).
새로 추가한 단지는 처음 한 번 기준만 저장하고 알림을 보내지 않는다."""
import json, sys, pathlib
from rt import collect, match_complex, _num, locate_complex, AmbiguousRegion
from analyze import is_direct, pick_names, parse_area

CFG = pathlib.Path.home() / ".config" / "k-realestate" / "watch.json"
STATE = pathlib.Path.home() / ".cache" / "k-realestate" / "watch_state.json"
CHEAP = 0.95

def key(r): return f'{r["aptNm"]}|{r["dealYear"]}{int(r["dealMonth"]):02d}{int(r["dealDay"]):02d}|{r["floor"]}|{r["dealAmount"]}'

def tag_of(r, peak, ref):
    p = _num(r["dealAmount"])
    if is_direct(r): return "직거래"
    if peak and p > peak: return "신고가"
    if ref and p < ref * CHEAP: return "급매"
    return "거래"

def check(item, seen):
    """→ (알림 문장들, 이번에 본 거래 키들). 이름을 못 찾으면 ValueError."""
    code, _ = locate_complex(item["area"], item["apt"])
    rows = [r for r in collect("trade", code, 24) if str(r.get("cdealType", "")).strip() != "O"]
    cands = match_complex(rows, item["apt"])
    if not any(c for _, c in cands):
        raise ValueError(f'{item["area"]}에서 \'{item["apt"]}\' 거래를 못 찾았어요' +
                         (f' (비슷한 이름: {", ".join(n for n, _ in cands[:3])})' if cands else ""))
    names = pick_names(rows, item["apt"], cands)
    mine = [r for r in rows if str(r["aptNm"]).strip() in names]
    dongs = {}
    for r in mine: dongs[str(r.get("umdNm")).strip()] = dongs.get(str(r.get("umdNm")).strip(), 0) + 1
    dong = item.get("dong") or max(dongs, key=dongs.get)
    mine = [r for r in mine if str(r.get("umdNm")).strip() == dong and abs(_num(r["excluUseAr"]) - item["size"]) <= 3]
    old = [r for r in mine if key(r) in seen]
    new = [r for r in mine if key(r) not in seen]
    brk_old = [_num(r["dealAmount"]) for r in old if not is_direct(r)]
    peak = max(brk_old, default=0)
    recent = sorted(_num(r["dealAmount"]) for r in sorted((r for r in old if not is_direct(r)),
                    key=lambda r: (r["ym"], int(r["dealDay"])))[-5:])   # 최근 5건 중위(값 상위 5건 아님)
    ref = recent[len(recent) // 2] if recent else 0
    msgs = []
    for r in sorted(new, key=lambda r: (r["ym"], int(r["dealDay"]))):
        when = f'{r["dealYear"]}.{int(r["dealMonth"])}.{int(r["dealDay"])}'
        msgs.append(f'[{tag_of(r, peak, ref)}] {r["aptNm"]} {round(_num(r["excluUseAr"]))}㎡ {r["floor"]}층 '
                    f'{_num(r["dealAmount"])/10000:.2f}억 ({when})')
    return msgs, [key(r) for r in mine]

if __name__ == "__main__":
    USAGE = ("사용법: python3 watch.py                       → 새 신고가·급매·직거래 확인\n"
             "        python3 watch.py add <지역> <단지명> <전용㎡>  예: python3 watch.py add 마포구 마포래미안푸르지오 84\n"
             "        python3 watch.py list                  → 감시 중인 단지 보기\n"
             "        python3 watch.py remove <단지명>       → 감시 그만하기")
    try: items = json.loads(CFG.read_text()) if CFG.exists() else []
    except ValueError: raise SystemExit(f"관심 목록 파일이 깨졌어요: {CFG}. 파일을 지우고 python3 watch.py add 로 다시 넣어 주세요")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("", "add", "list", "remove"): raise SystemExit(USAGE)
    if cmd == "list":
        print("\n".join(f'- {x["area"]} {x["apt"]} {x["size"]:g}㎡' for x in items) or "감시 중인 단지가 없어요"); sys.exit()
    if cmd == "remove":
        if len(sys.argv) < 3: raise SystemExit("사용법: python3 watch.py remove <단지명>  (목록은 python3 watch.py list)")
        keep = [x for x in items if x["apt"] != sys.argv[2]]
        if len(keep) == len(items):
            raise SystemExit(f"감시 목록에 없는 단지예요: {sys.argv[2]}. 지금 목록: " + (", ".join(x["apt"] for x in items) or "비어 있음"))
        CFG.write_text(json.dumps(keep, ensure_ascii=False, indent=1))
        print("감시 해제:", sys.argv[2]); sys.exit()
    if cmd == "add":
        if len(sys.argv) < 5: raise SystemExit("사용법: python3 watch.py add <지역> <단지명> <전용㎡>  예: python3 watch.py add 마포구 마포래미안푸르지오 84")
        it = {"area": sys.argv[2], "apt": sys.argv[3], "size": parse_area(sys.argv[4])}
        if any((x["area"], x["apt"], x["size"]) == (it["area"], it["apt"], it["size"]) for x in items):
            print("이미 감시 중인 단지예요:", it["apt"]); sys.exit()
        items.append(it)
        CFG.parent.mkdir(parents=True, exist_ok=True); CFG.write_text(json.dumps(items, ensure_ascii=False, indent=1))
        print("관심 단지 추가:", it["apt"]); sys.exit()
    if not items: raise SystemExit("감시 중인 단지가 없어요. 먼저 python3 watch.py add <지역> <단지명> <전용㎡> 로 추가해 주세요")
    try: state = json.loads(STATE.read_text()) if STATE.exists() else {}
    except ValueError: state = {}   # 깨진 기준 파일은 새로 만든다(이번엔 기준만 다시 저장)
    out, baselined = [], []
    for it in items:
        k = f'{it["area"]}|{it["apt"]}|{it["size"]}'
        try: msgs, keys = check(it, set(state.get(k, [])))
        except (AmbiguousRegion, ValueError) as e:
            out.append(f'[확인 필요] {it["apt"]}: {e}'); continue
        if k in state: out += msgs
        else: baselined.append(it["apt"])   # 처음 보는 단지: 지난 24개월 거래를 '새 거래'로 쏟아내지 않는다
        state[k] = keys
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(state, ensure_ascii=False))
    if baselined: print("처음 등록이라 기준만 저장했어요:", ", ".join(baselined))
    if out or not baselined: print("\n".join(out) or "새 거래 없음")
