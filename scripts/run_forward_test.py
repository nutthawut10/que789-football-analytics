import json
import requests

BASE = "http://127.0.0.1:6055"

print("preparing REAL samples...")
r = requests.post(
    f"{BASE}/api/forward-test/prepare",
    json={},
    timeout=180,
)
print(r.status_code, json.dumps(r.json(), indent=2, ensure_ascii=False))

print("running forward test...")
r = requests.post(
    f"{BASE}/api/forward-test",
    json={"limit_matches": 80},
    timeout=180,
)
d = r.json()
print(
    "mode", d.get("data_mode"),
    "tested", d.get("tested_matches"),
    "note", d.get("note"),
)
for x in d.get("results", []):
    print(
        f"{x['name']}: WR={x.get('win_rate')} noLose={x.get('no_lose_rate')} "
        f"sig={x.get('signals')} W/D/L={x.get('wins')}/{x.get('draws')}/{x.get('losses')} "
        f"sample={x.get('sample_matches')}"
    )
