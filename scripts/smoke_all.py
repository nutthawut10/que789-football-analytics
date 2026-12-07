import json
import time
import requests

BASE = "http://127.0.0.1:6055"
fails = []


def check(name, fn):
    try:
        fn()
        print(f"PASS {name}")
    except AssertionError as exc:
        fails.append(f"{name}: {exc}")
        print(f"FAIL {name}: {exc}")
    except Exception as exc:
        fails.append(f"{name}: {exc}")
        print(f"ERROR {name}: {exc}")


def page(path, *needles):
    r = requests.get(f"{BASE}{path}", timeout=30)
    assert r.status_code == 200, f"status {r.status_code}"
    for n in needles:
        assert n in r.text, f"missing '{n}'"


check("page /", lambda: page("/", "matchGrid", "incomingList"))
check("page /history", lambda: page("/history", "historyGrid", "pagerTop", "pageSize"))
check("page /conditions", lambda: page("/conditions", "conditionForm", "condCooldown"))
check("page /alerts", lambda: page("/alerts", "btnForwardTest", "ftResults"))


def api_live():
    d = requests.get(f"{BASE}/api/matches/live?sync=0", timeout=30).json()
    assert "matches" in d, "no matches key"


def api_history():
    d = requests.get(
        f"{BASE}/api/matches/history",
        params={"page": 1, "limit": 2, "chart": "all"},
        timeout=30,
    ).json()
    assert d.get("ok"), d
    for k in ("total", "total_all", "with_charts", "page", "pages", "has_next"):
        assert k in d and d[k] is not None, f"missing {k}"


def api_alerts():
    d = requests.get(f"{BASE}/api/alerts?limit=5", timeout=30).json()
    assert d.get("ok"), d
    assert "unread" in d


def api_conditions():
    d = requests.get(f"{BASE}/api/conditions", timeout=30).json()
    assert d.get("ok") and len(d.get("conditions", [])) > 0


def api_forward():
    t0 = time.time()
    d = requests.post(
        f"{BASE}/api/forward-test", json={"limit_matches": 80}, timeout=120
    ).json()
    dt = time.time() - t0
    assert d.get("ok"), d
    assert d.get("data_mode") == "real"
    rows = d.get("results", [])
    assert rows, "no results"
    for r in rows:
        assert "chart" in r, f"no chart for {r['name']}"
        c = r["chart"]
        for k in ("labels", "cum_win_rate", "minute_bins", "results", "minutes"):
            assert k in c, f"chart missing {k}"
    print(f"  forward-test {dt:.2f}s · tested={d['tested_matches']}")
    for r in rows:
        print(
            f"  {r['name']}: WR={r['win_rate']} sig={r['signals']} "
            f"W/D/L={r['wins']}/{r['draws']}/{r['losses']} chartpts={len(r['chart']['labels'])}"
        )


def api_forward_single():
    conds = requests.get(f"{BASE}/api/conditions", timeout=30).json()["conditions"]
    cid = conds[0]["id"]
    d = requests.post(
        f"{BASE}/api/forward-test", json={"condition_id": cid}, timeout=120
    ).json()
    assert d.get("ok") and len(d.get("results", [])) == 1


def api_evaluate():
    d = requests.post(f"{BASE}/api/conditions/evaluate", timeout=60).json()
    assert d.get("ok"), d


def api_upcoming():
    d = requests.get(f"{BASE}/api/matches/upcoming?limit=10", timeout=120).json()
    assert d.get("ok"), d
    assert "matches" in d and "count" in d
    for m in d.get("matches", []):
        assert "fixture_id" in m and "kickoff_at" in m, m


def api_odds():
    d = requests.get(f"{BASE}/api/odds/summary", timeout=120).json()
    assert d.get("ok"), d
    assert "live" in d and "prematch" in d


check("api live", api_live)
check("api history pagination", api_history)
check("api alerts", api_alerts)
check("api conditions", api_conditions)
check("api forward-test all", api_forward)
check("api forward-test single", api_forward_single)
check("api evaluate", api_evaluate)
check("api upcoming", api_upcoming)
check("api odds summary", api_odds)

print()
print("FAILURES:", len(fails))
for f in fails:
    print(" -", f)
raise SystemExit(1 if fails else 0)
