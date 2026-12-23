#!/bin/bash
# The oracle: the suite's scripted reference does the job inside the simulator's container. It reads where things
# are from the simulator, which no agent can. The simulator answers only if it was started with the reference
# switched on: TERNFIELD_ALLOW_REFERENCE=1 in the environment `harbor` runs in. Otherwise this script fails and the
# attempt is judged as it stands (reward 0).
set -euo pipefail
python3 - <<'PY'
import json, os, urllib.error, urllib.request

request = urllib.request.Request(os.environ["TERNFIELD_ROBOT_URL"].rstrip("/") + "/reference", data=b"{}", method="POST")
try:
    with urllib.request.urlopen(request, timeout=3000) as response:
        status = json.loads(response.read())
except urllib.error.HTTPError as error:
    raise SystemExit(f"the simulator refused the reference ({error.code}): {error.read().decode(errors='replace')}")
print(json.dumps(status))
if not status["done"]:
    raise SystemExit("the reference did not finish the job")
PY
