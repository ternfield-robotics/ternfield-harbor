"""End the attempt and have the verdict written. Run inside the simulator's container after the agent has stopped:

    python -m cellserver.close

It asks the server in this container for the verdict (POST /judge, which answers local callers only). The server
writes verdict.json, reward.txt and the run directory next to the call log in $CELL_LOG_DIR. Exit code 0 means
the verdict is written, whatever it says.
"""

import json
import os
import sys
import urllib.request


def main() -> int:
    url = f"http://127.0.0.1:{os.environ.get('CELL_PORT', '8000')}/judge"
    request = urllib.request.Request(url, data=b"{}", method="POST")
    with urllib.request.urlopen(request, timeout=float(os.environ.get("CELL_CLOSE_TIMEOUT_S", "280"))) as response:
        verdict = json.loads(response.read())
    sealed = "sealed" if verdict["seal"]["mac"] else "not sealed"
    print(f"passed: {verdict['passed']}  reason: {verdict['reason']}  ended by: {verdict['end_reason']}  {sealed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
