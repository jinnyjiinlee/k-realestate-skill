"""전국 시군구 코드(실거래 API의 LAWD_CD 5자리) 목록을 행정안전부 법정동코드 API로 갱신.
usage: python3 build_sgg.py   → data/sgg.json"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import call_json, DATA_DIR, usage, write_atomic

URL = "https://apis.data.go.kr/1741000/StanReginCd/getStanReginCdList"
SIDO = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충청북도", "충청남도",
        "전북", "전라남도", "경상북도", "경상남도", "제주"]

def fetch_sido(name):
    rows, page = [], 1
    while True:
        j = call_json(URL, {"type": "json", "pageNo": page, "numOfRows": 1000, "locatadd_nm": name})
        part = j["StanReginCd"][1]["row"] if len(j.get("StanReginCd", [])) > 1 else []
        rows += part
        if len(part) < 1000: return rows
        page += 1

if sys.argv[1:]:
    usage("사용법: python3 build_sgg.py   → 지역 코드(data/sgg.json)를 법정동코드 API로 최신화해요(옵션 없음, 「법정동코드」 활용신청 필요)")

out = {}
for s in SIDO:
    for r in fetch_sido(s):
        if r["umd_cd"] == "000" and r["ri_cd"] == "00" and r["sgg_cd"] != "000":
            out[r["region_cd"][:5]] = r["locatadd_nm"]
# 세종은 시군구가 없어 시도 코드를 그대로 쓴다
out.setdefault("36110", "세종특별자치시")
# 다 쓴 뒤 한 번에 바꿔 끼운다(중간에 멈춰도 지역 코드 파일이 반쯤 비어 모든 스크립트가 지역을 못 찾는 일이 없게)
write_atomic(DATA_DIR / "sgg.json", json.dumps(dict(sorted(out.items())), ensure_ascii=False, indent=0))
print(len(out), "개 시군구 저장")
