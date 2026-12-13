"""관심 단지 감시: 지난 확인 이후 새 거래 중 신고가·급매(최근 시세보다 5% 이상 싼 중개거래)를 알려준다.
관심 목록: ~/.config/k-realestate/watch.json  [{"area":"마포구","apt":"마포래미안푸르지오","size":84}]
usage: python3 watch.py            → 새 소식만 출력(없으면 '새 거래 없음')
       python3 watch.py add 마포구 마포래미안푸르지오 84"""
import json, sys, pathlib
from rt import collect, match_complex, _num, locate_complex
from analyze import is_direct

CFG = pathlib.Path.home() / ".config" / "k-realestate" / "watch.json"
STATE = pathlib.Path.home() / ".cache" / "k-realestate" / "watch_state.json"
CHEAP = 0.95

def key(r): return f'{r["aptNm"]}|{r["dealYear"]}{int(r["dealMonth"]):02d}{int(r["dealDay"]):02d}|{r["floor"]}|{r["dealAmount"]}'

def check(item, seen):
    code, _ = locate_complex(item["area"], item["apt"])
    rows = [r for r in collect("trade", code, 24) if str(r.get("cdealType", "")).strip() != "O"]
    names = [n for n, c in match_complex(rows, item["apt"]) if c] or [item["apt"]]
    mine = [r for r in rows if str(r["aptNm"]).strip() in names and abs(_num(r["excluUseAr"]) - item["size"]) <= 3]
    old = [r for r in mine if key(r) in seen]
    new = [r for r in mine if key(r) not in seen]
    peak = max((_num(r["dealAmount"]) for r in old if not is_direct(r)), default=0)
    recent = sorted((_num(r["dealAmount"]) for r in old if not is_direct(r)))[-5:]
    ref = recent[len(recent) // 2] if recent else 0
    msgs = []
    for r in new:
        p, when = _num(r["dealAmount"]), f'{r["dealYear"]}.{int(r["dealMonth"])}.{int(r["dealDay"])}'
        tag = "직거래" if is_direct(r) else "신고가" if peak and p > peak else "급매" if ref and p < ref * CHEAP else "거래"
        msgs.append(f'[{tag}] {r["aptNm"]} {round(_num(r["excluUseAr"]))}㎡ {r["floor"]}층 {p/10000:.2f}억 ({when})')
    return msgs, [key(r) for r in mine]

if __name__ == "__main__":
    items = json.loads(CFG.read_text()) if CFG.exists() else []
    if sys.argv[1:2] == ["add"]:
        items.append({"area": sys.argv[2], "apt": sys.argv[3], "size": float(sys.argv[4])})
        CFG.parent.mkdir(parents=True, exist_ok=True); CFG.write_text(json.dumps(items, ensure_ascii=False, indent=1))
        print("관심 단지 추가:", sys.argv[3]); sys.exit()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    first_run = not state
    out = []
    for it in items:
        k = f'{it["area"]}|{it["apt"]}|{it["size"]}'
        msgs, keys = check(it, set(state.get(k, [])))
        state[k] = keys
        if not first_run: out += msgs
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(state, ensure_ascii=False))
    print("처음 등록이라 기준만 저장했어요" if first_run else ("\n".join(out) or "새 거래 없음"))
