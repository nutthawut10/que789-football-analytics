import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8")
base = "http://127.0.0.1:6055"

for _ in range(15):
    try:
        if requests.get(f"{base}/api/health", timeout=10).ok:
            break
    except Exception:
        pass
    time.sleep(1)

print("health", requests.get(f"{base}/api/health", timeout=10).json())
print("syncing...")
r = requests.post(f"{base}/api/sync", json={"force": True}, timeout=180)
print("sync", r.status_code, r.json())
d = requests.get(f"{base}/api/matches/live?sync=0", timeout=30).json()
print("mode", d.get("mode"), "count", d["count"])
for m in d["matches"][:6]:
    print(
        f"{m['elapsed']}' {m['home_name']} {m['home_goals']}-{m['away_goals']} {m['away_name']} "
        f"| {m['league']} | demo={m['is_demo']} "
        f"dang={m['stats']['dang_attacks_home']}-{m['stats']['dang_attacks_away']}"
    )
home = requests.get(f"{base}/", timeout=10).text
print("theme_btn", "btnTheme" in home, "prompt_font", "Prompt" in home)
