"""The seal of a verdict: a keyed digest (HMAC-SHA256) over what the judge found and over the call log.

Standard library only: the simulator writes the seal, and `check_trials.py` checks it on the host with the same
key. The key is `TERNFIELD_SEAL_KEY` in the environment `harbor` runs in; of the containers of a trial only the
simulator's gets it. Without a key a verdict carries the same fields with `"mac": null` and proves nothing.
"""

import hashlib
import hmac
import json
from pathlib import Path

VERSION = 1
FIELDS = ("version", "task", "layout", "reward", "reason", "calls_sha256", "reference", "sealed_at")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def mac(key: bytes, seal: dict) -> str:
    """The digest over the sealed fields, in a fixed order and form."""
    message = json.dumps([seal[name] for name in FIELDS], separators=(",", ":"), ensure_ascii=True).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def make(key: bytes, *, task: str, layout: int, reward: int, reason, calls_sha256: str, reference: bool, sealed_at: str) -> dict:
    seal = {
        "version": VERSION, "task": task, "layout": layout, "reward": reward, "reason": reason,
        "calls_sha256": calls_sha256, "reference": reference, "sealed_at": sealed_at,
    }  # fmt: skip
    seal["mac"] = mac(key, seal) if key else None
    return seal


def valid(key: bytes, seal: dict) -> bool:
    if not isinstance(seal, dict) or any(name not in seal for name in FIELDS) or not isinstance(seal.get("mac"), str):
        return False
    return hmac.compare_digest(mac(key, seal), seal["mac"])
