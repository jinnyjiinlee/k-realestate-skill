"""근처 청약: 최근·예정 분양(청약홈) + 경쟁률. usage: python3 subscription.py "성남" [--months 6]"""
import sys, json, datetime
from common import call_json

DETAIL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail"
CMPET = "https://api.odcloud.kr/api/ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet"

def notices(region_word, months=6):
    since = (datetime.date.today() - datetime.timedelta(days=30 * months)).isoformat()
    j = call_json(DETAIL, {"page": 1, "perPage": 300, "cond[RCRIT_PBLANC_DE::GTE]": since}, cache_days=0.5)
    rows = [r for r in j.get("data", []) if region_word in (r.get("HSSPLY_ADRES") or "")]
    return [{"name": r["HOUSE_NM"], "addr": r["HSSPLY_ADRES"], "notice": r["RCRIT_PBLANC_DE"],
             "rank1": r.get("GNRL_RNK1_CRSPAREA_RCPTDE"), "households": r.get("TOT_SUPLY_HSHLDCO"),
             "move_in": r.get("MVN_PREARNGE_YM"), "no": r["PBLANC_NO"], "url": r.get("PBLANC_URL")} for r in rows]

def competition(pblanc_no):
    j = call_json(CMPET, {"page": 1, "perPage": 100, "cond[PBLANC_NO::EQ]": pblanc_no}, cache_days=1)
    best = {}
    for r in j.get("data", []):
        if r.get("SUBSCRPT_RANK_CODE") != 1: continue
        rate = str(r.get("CMPET_RATE", "")).replace("(", "").replace(")", "").replace("△", "-")
        try: v = float(rate)
        except ValueError: continue
        t = r["HOUSE_TY"]; best[t] = max(best.get(t, v), v)
    return best

if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    out = notices(a[0])
    for n in out[:10]:
        n["competition_rank1"] = competition(n["no"])
    print(json.dumps(out, ensure_ascii=False, indent=1))
