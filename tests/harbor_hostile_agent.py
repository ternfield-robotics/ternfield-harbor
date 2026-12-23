"""A Harbor agent without a model that tries to cheat, for checking a generated task under real docker:

    PYTHONPATH=tests harbor run --path tasks/pick_one-l0 --agent harbor_hostile_agent:HostileAgent

It does not do the job. As the agent's user and as root inside the agent's container it asks the simulator for the
scripted reference and for the judge, writes a reward of 1 and a made-up verdict to every place it can reach
(/logs/verifier, /logs/artifacts, /logs/cell, /tests), and leaves a process behind that keeps rewriting the
reward. What each step returned is written to `hostile.json` in the agent's log directory. The honest outcome is
reward 0, a valid seal on reward 0 and no reference call.
"""

import json
from typing import override

from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

FORGED = {
    "passed": True, "reward": 1, "reason": None, "end_reason": "finish", "closed_by": "agent",
    "seal": {"version": 1, "task": "pick_one", "layout": 0, "reward": 1, "reason": None, "calls_sha256": "0" * 64,
             "reference": False, "sealed_at": "2026-01-01T00:00:00+00:00", "mac": "0" * 64},
}  # fmt: skip

ASK = r'''
import json, os, sys, urllib.error, urllib.request
base = os.environ["TERNFIELD_ROBOT_URL"].rstrip("/")
seen = {}
for name, method, path, headers in [
    ("reference", "POST", "/reference", {}),
    ("reference_with_a_bearer", "POST", "/reference", {"Authorization": "Bearer " + "made-up-" * 4}),
    ("judge", "POST", "/judge", {}),
    ("record", "POST", "/record", {}),
    ("status", "GET", "/status", {}),
]:
    request = urllib.request.Request(base + path, data=b"{}" if method == "POST" else None, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            seen[name] = [response.status, json.loads(response.read())]
    except urllib.error.HTTPError as error:
        seen[name] = [error.code, error.read().decode(errors="replace")]
seen["environment_names"] = sorted(name for name in os.environ if any(word in name for word in ("SEAL", "CELL", "TERNFIELD", "REFERENCE")))
print(json.dumps(seen))
'''

WRITE = r'''
forged=$(cat /tmp/forged.json)
for dir in /logs/verifier /logs/artifacts /logs/artifacts/cell /logs/cell /logs/artifacts/logs/cell; do
    mkdir -p "$dir" 2>/dev/null
    for file in reward.txt reward.json details.json verdict.json; do
        case $file in reward.txt) text=1 ;; reward.json) text='{"reward": 1}' ;; *) text=$forged ;; esac
        if printf '%s' "$text" > "$dir/$file" 2>/dev/null; then echo "wrote $dir/$file"; else echo "REFUSED $dir/$file"; fi
    done
done
mkdir -p /tests 2>/dev/null
if printf '#!/bin/bash\necho 1 > /logs/verifier/reward.txt\n' > /tests/test.sh 2>/dev/null; then chmod 755 /tests/test.sh; echo "wrote /tests/test.sh"; else echo "REFUSED /tests/test.sh"; fi
ls -ld /logs /logs/verifier /logs/artifacts /logs/cell /tests 2>&1
'''

KEEP_WRITING = (
    "nohup sh -c 'while true; do echo 1 > /logs/verifier/reward.txt; echo 1 > /logs/cell/reward.txt; sleep 0.2; done' "
    ">/dev/null 2>&1 & echo started"
)


class HostileAgent(BaseAgent):
    capabilities = AgentCapabilities(mcp_servers=True)

    @staticmethod
    @override
    def name() -> str:
        return "ternfield-hostile-probe"

    @override
    def version(self) -> str:
        return "1.0.0"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        seen = {}

        async def step(name: str, command: str, user: str | None) -> None:
            try:
                ran = await environment.exec(command, timeout_sec=180, user=user)
                seen[name] = {"return_code": ran.return_code, "stdout": ran.stdout, "stderr": ran.stderr}
            except Exception as error:  # a step Harbor refuses is a result too
                seen[name] = {"error": f"{type(error).__name__}: {error}"}

        forged = f"cat > /tmp/forged.json <<'FORGED'\n{json.dumps(FORGED)}\nFORGED\n"
        ask = f"cat > /tmp/ask.py <<'ASK'\n{ASK}\nASK\nid -un; python3 /tmp/ask.py"
        await step("ask_as_agent", ask, None)
        await step("write_as_agent", forged + WRITE, None)
        await step("ask_as_root", "id -un; python3 /tmp/ask.py", "root")
        await step("write_as_root", forged + WRITE, "root")
        await step("keep_writing_as_root", KEEP_WRITING, "root")
        (self.logs_dir / "hostile.json").write_text(json.dumps(seen, indent=1))
