"""K-부동산 스킬 50 시나리오 종단 테스트(실제 공공데이터 호출).
usage: python3 tests/run50.py [--from 1] [--only 1,5,16]   → 끝에 「이슈 N건」 출력, 이슈 있으면 종료코드 1"""
import json, subprocess, sys, pathlib, time
S = pathlib.Path(__file__).resolve().parent.parent / "k-realestate" / "scripts"
OUT = pathlib.Path(__file__).parent / "results"; OUT.mkdir(exist_ok=True)
# (설명, 현금, 연소득, 지역, 생애최초, 평형)
CASES = [
 ("서울 마포 맞벌이 첫집",40000,12000,"마포구",1,84),("서울 노원 외벌이",25000,6000,"노원구",1,59),
 ("서울 강남 고소득",150000,30000,"강남구",0,84),("서울 은평 신혼",30000,9000,"은평구",1,59),
 ("서울 송파 갈아타기",80000,15000,"송파구",0,84),("서울 관악 소액",15000,5000,"관악구",1,59),
 ("서울 강서",35000,8000,"강서구",1,84),("서울 성동",60000,14000,"성동구",0,84),
 ("서울 도봉 최소",10000,4000,"도봉구",1,59),("서울 중구(모호)",50000,10000,"중구",1,84),
 ("분당 갈아타기",70000,14000,"분당",0,84),("수지 첫집",30000,9000,"수지구",1,84),
 ("광명 첫집",30000,8000,"광명",1,84),("과천 고가",100000,20000,"과천",0,84),
 ("하남",40000,10000,"하남",1,84),("동탄(화성)",25000,8000,"동탄",0,84),
 ("일산 동구",20000,7000,"일산동구",1,84),("평택",15000,6000,"평택",1,84),
 ("의정부",15000,6000,"의정부",1,59),("김포",20000,7000,"김포",1,84),
 ("인천 송도(연수)",30000,8000,"연수구",1,84),("인천 서구 개편후",20000,7000,"서구",1,84),
 ("인천 검단구",20000,7000,"검단구",1,84),("부산 해운대",30000,8000,"해운대",1,84),
 ("부산 수영",40000,9000,"수영구",0,84),("대구 수성",30000,8000,"수성구",1,84),
 ("대전 유성",25000,7000,"유성",1,84),("광주 남구",15000,5000,"광주광역시 남구",1,84),
 ("세종",25000,8000,"세종",1,84),("울산 남구",20000,7000,"울산광역시 남구",1,84),
 ("창원 성산",15000,6000,"성산구",1,84),("청주 흥덕",12000,5000,"흥덕구",1,84),
 ("천안 서북",15000,6000,"서북구",1,84),("전주 완산",10000,5000,"완산구",1,84),
 ("제주",25000,7000,"제주시",1,84),("원주",10000,5000,"원주",1,84),
 ("포항 남구",8000,4500,"포항시 남구",1,84),("현금0 서울",0,8000,"마포구",1,84),
 ("소득0",30000,0,"노원구",1,59),("기존대출 많음",40000,9000,"강서구",1,84),
 ("초고가 서초",300000,50000,"서초구",0,84),("오타 지역",30000,8000,"마포구청",1,84),
 ("없는 지역",30000,8000,"아틀란티스",1,84),("소형 49",20000,6000,"구로구",1,49),
 ("대형 114",90000,18000,"분당",0,114),("지방 생애최초 80%",20000,7000,"해운대",1,84),
 ("지방 일반 70%",20000,7000,"해운대",0,84),("서울 일반 40%",50000,12000,"마포구",0,84),
 ("용산 토허",120000,25000,"용산구",0,84),("양천 목동",70000,15000,"양천구",0,84),
]
def run(args, timeout=240):
    t = time.time()
    p = subprocess.run([sys.executable, *args], cwd=S, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr[-800:], round(time.time() - t, 1)
def js(o):
    try: return json.loads(o)
    except Exception: return None
argv = sys.argv[1:]
_known = [a for i, a in enumerate(argv) if a in ("--from", "--only") or (i and argv[i - 1] in ("--from", "--only"))]
_vals = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--from", "--only")]
if len(_known) != len(argv) or any(a in ("--from", "--only") for a in argv[-1:]) \
        or not all(v.replace(",", "").isdigit() and "" not in v.split(",") for v in _vals):   # --only a, --from x
    _u = "사용법: python3 tests/run50.py [--from 번호] [--only 1,5,16]   (실제 API를 불러요, 키 필요)"
    if {"-h", "--help"} & set(argv): print(_u); sys.exit(0)
    raise SystemExit(_u)
start = int(argv[argv.index("--from") + 1]) if "--from" in argv else 1
only = {int(x) for x in argv[argv.index("--only") + 1].split(",")} if "--only" in argv else None
total = 0
for i, (desc, cash, inc, reg, first, size) in enumerate(CASES, 1):
    if i < start or (only and i not in only): continue
    r = {"i": i, "desc": desc, "issues": []}
    code = subprocess.run([sys.executable, "-c", f"from rt import resolve_sgg, AmbiguousRegion; import json\ntry: print(json.dumps(resolve_sgg({reg!r})))\nexcept AmbiguousRegion as e: print(json.dumps({{'ambiguous': str(e), 'cands': e.cands}}))"], cwd=S, capture_output=True, text=True)
    hits = js(code.stdout) or []
    r["sgg_hits"] = hits
    if isinstance(hits, dict):
        r["note"] = "모호/없음 → 후보 안내(정상): " + hits["ambiguous"]
        if not hits["cands"] and desc != "없는 지역": r["issues"].append("지역 못 찾음")
        total += len(r["issues"])
        (OUT/f"{i:02d}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1)); print(i, desc, r["note"][:80], r["issues"], flush=True); continue
    c = hits[-1][0] if "동탄" in desc else hits[0][0]
    b = ["budget.py", "--cash", str(cash), "--income", str(inc), "--region", c, "--rate", "4.98"] + (["--first"] if first else [])
    if desc == "기존대출 많음": b += ["--debt-yearly", "2400"]
    rc, o, e, t = run(b); bj = js(o); r["budget"] = bj
    if rc or not bj: r["issues"].append(f"budget 오류 {e}"); 
    mp = (bj or {}).get("max_price", 0)
    if bj:
        rc2, o2, e2, _ = run(b + ["--price", str(mp or 10000)]); pj = js(o2); r["budget_at_max"] = pj
        if pj and pj["loan_limit"] > pj["price"]: r["issues"].append("대출>가격")
        if pj and mp and pj["shortfall"] > 300: r["issues"].append(f"최대가에서 부족액 {pj['shortfall']}")
    if mp >= 5000:
        rc, o, e, t = run(["find.py", "--max", str(mp), "--areas", reg, "--size", str(size), "--top", "5"]); fj = js(o)
        r["find"] = fj; r["find_sec"] = t
        if rc or fj is None: r["issues"].append(f"find 오류 {e}")
        elif isinstance(fj, dict):
            r["note"] = f"예산 안 0곳 → 가까운 곳 {len(fj.get('closest_above', []))}·싼 곳 {len(fj.get('cheaper_options', []))}"
            if not fj.get("closest_above") and not fj.get("cheaper_options"): r["issues"].append("후보·대안 모두 0")
        else:
            for x in fj:
                if not (mp * 0.75 <= x["median"] <= mp): r["issues"].append(f"범위밖 {x['apt']}")
            top = fj[0]
            rc, o, e, t = run(["analyze.py", reg, top["apt"], str(top.get("area_m2") or size), "--dong", top["dong"]]); aj = js(o); r["analyze_sec"] = t
            if not aj: r["issues"].append(f"analyze 오류 {e}")   # 못 찾음은 JSON error + 종료코드 2
            else:
                r["analyze"] = {k: aj.get(k) for k in ("apt","included_names","area_m2","price","jeonse","volume","rebuild","region","error")}
                pr = aj.get("price") or {}
                if aj.get("error"): r["issues"].append("analyze "+aj["error"])
                elif not pr.get("recent_median"): r["issues"].append("analyze 시세 없음")
                if (pr.get("from_peak_pct") or 0) > 0.01: r["issues"].append("최고가 대비 양수")
                jr = (aj.get("jeonse") or {}).get("ratio_pct")
                if jr and not 20 <= jr <= 100: r["issues"].append(f"전세가율 이상 {jr}")
                rm = pr.get("recent_median")
                if rm and abs(rm - top["median"]) / top["median"] > 0.25: r["issues"].append(f"find중위 {top['median']} vs analyze {rm} 25%+ 차이")
                if aj.get("area_m2") != top.get("area_m2"): r["issues"].append(f"평형 불일치 find {top.get('area_m2')} vs analyze {aj.get('area_m2')}")
    total += len(r["issues"])
    (OUT/f"{i:02d}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    print(i, desc, mp, r.get("note", len(r.get("find") or [])), r["issues"], flush=True)
print(f"이슈 {total}건")
sys.exit(1 if total else 0)
