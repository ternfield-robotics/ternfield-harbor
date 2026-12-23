"""One attempt of one job on one public layout, on the suite's own session.

Everything that touches the simulator is here and nowhere else. The session is the suite's `AgentSession`: it counts
the calls, enforces the limits, charges thinking time and judges, exactly as in a run of `ternfield.run`. This
module adds only what a server needs around it: a worker thread that owns the session (the renderer's GL context
belongs to one thread), the wall clock that turns idle time into `session.think`, the log, and the run directory
that `python -m ternfield.replay` reads.
"""

import base64
import io
import json
import queue
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from ternfield.agent import THINK_ENTRY, AgentSession
from ternfield.agent_spec import tool_specs
from ternfield.controllers import llm_agent
from ternfield.general import code as general_code
from ternfield.general import modes
from ternfield.perturb import Perturbation
from ternfield.record import RunRecorder, make_contract
from ternfield.seeds import PUBLIC_MASTER, episode_seed
from ternfield.tasks import TASKS

from . import seal

SPLIT = "public"
PUBLIC_LAYOUTS = range(5)
OBSERVATION_MODE = "state"  # the default of `ternfield.run`; a general family's tools and text do not depend on it
CONTROLLER = "cellserver"  # what the run's contract names as the controller
JUDGE_FINISH = "The attempt was closed by the verifier."
LOG_NAME = "calls.jsonl"
VERDICT_NAME = "verdict.json"
REWARD_NAME = "reward.txt"
RUN_DIR = "run"
BUDGET_FILE = "call_budget.json"  # in the run directory: the factor, which the suite's contract has no field for
CALL_BUDGET_FACTOR = 10  # tool calls of an attempt here per call of the job's own budget; see `call_budget`


# Two things the suite tells a model hold for its own harness only and are left out of what an agent is told here:
# the paragraph on how the harness cuts a model's history, and the line with the clock's setting.
HISTORY_RULE = "What you keep:"
SCALE_LINE = "Think time scale: "


def call_budget(task: str, factor: int) -> int:
    """The tool calls an attempt may make. The suite's budget is for a model that makes one call per reply; an
    agent with a shell runs scripts, and gets what the suite's code mode allows a program: ten robot calls per
    call of the job's budget. The suite reads `session.budget` wherever it counts, so one number is enough."""
    if factor < 1:
        raise ValueError("the call budget factor must be 1 or more")
    return TASKS[task].tool_budget * factor


class Refused(Exception):
    """A request the attempt does not carry out; `status` is the HTTP status it is answered with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def job_texts(
    task: str, layout: int, mode_name: str, think_time_scale: float = 1.0, budget_factor: int = CALL_BUDGET_FACTOR
) -> dict:
    """What an agent is given for this job, built by the suite's own functions without starting a simulator: the
    system text and tool specs of the mode, and the opening message with the instruction and the limits. The
    texts are the suite's word for word, except the two parts named above and the number of tool calls."""
    from types import SimpleNamespace

    from ternfield.tasks import sample_scene

    check(task, layout)
    mode = modes.named(mode_name)
    spec = TASKS[task]
    budget = call_budget(task, budget_factor)
    scene = sample_scene(task, episode_seed(PUBLIC_MASTER, SPLIT, layout), Perturbation().spawn_scale)
    opening = SimpleNamespace(
        scene=scene, budget=budget, time_limit_s=spec.time_limit_s, think_time_scale=think_time_scale
    )
    return {
        "task": task,
        "layout": layout,
        "mode": mode.name,
        "system_text": _without(llm_agent.system_prompt(OBSERVATION_MODE, None, task, mode), HISTORY_RULE, "\n\n"),
        "job_text": _without(llm_agent.opening_message(opening, None, None), SCALE_LINE, "\n"),
        "tools": tool_specs(task, mode),
        "limits": {
            "tool_calls": budget,
            "job_tool_calls": spec.tool_budget,
            "call_budget_factor": budget_factor,
            "time_limit_s": spec.time_limit_s,
            "think_time_scale": think_time_scale,
        },
        "task_version": spec.version,
    }


def _without(text: str, start: str, separator: str) -> str:
    """`text` without its one part that begins with `start`. The suite's text must have exactly one: if the suite
    changes its wording, this fails instead of publishing a rule that does not hold here."""
    parts = text.split(separator)
    kept = [part for part in parts if not part.startswith(start)]
    if len(kept) != len(parts) - 1:
        raise ValueError(f"the suite's text has {len(parts) - len(kept)} parts beginning {start!r}, expected one")
    return separator.join(kept)


def check(task: str, layout: int) -> None:
    from ternfield import families

    family = families.of_task(task) if task in TASKS else None
    if family is None or not family.general:
        raise ValueError(f"{task!r} is not a job on the general robot interface")
    if layout not in PUBLIC_LAYOUTS:
        raise ValueError(f"layout must be one of the public layouts {PUBLIC_LAYOUTS.start} to {PUBLIC_LAYOUTS[-1]}")


def _wire(result: dict, raw: bool = False) -> dict:
    """A tool result as JSON: each image as base64 PNG; with `raw` also as base64 RGB bytes with their shape."""
    if "images" not in result:
        return result
    wired = {**result, "images": {name: base64.b64encode(png).decode() for name, png in result["images"].items()}}
    if raw:
        wired["images_rgb"] = {}
        for name, png in result["images"].items():
            image = Image.open(io.BytesIO(png)).convert("RGB")
            pixels = base64.b64encode(image.tobytes()).decode()
            wired["images_rgb"][name] = {"shape": [image.height, image.width, 3], "data": pixels}
    return wired


class Attempt:
    """The attempt and its clock. Every public method hands its work to the one thread that owns the session and
    waits for it, so calls are carried out one after the other in the order they arrived."""

    def __init__(
        self, task: str, layout: int, mode: str, think_time_scale: float, log_dir: str | Path,
        budget_factor: int = CALL_BUDGET_FACTOR, allow_reference: bool = False, seal_key: bytes = b"",
    ):  # fmt: skip
        check(task, layout)
        self.allow_reference, self._seal_key = allow_reference, seal_key
        self._reference_ran = False
        self.task, self.layout, self.mode = task, layout, modes.named(mode)
        self.think_time_scale = think_time_scale
        self.budget_factor = budget_factor
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.texts = job_texts(task, layout, mode, think_time_scale, budget_factor)
        self._jobs: queue.Queue = queue.Queue()
        self._idle_since: float | None = None  # wall time from which the agent is taken to be thinking
        self._logged = 0  # entries of session.calls already in the log
        self._verdict: dict | None = None
        self._started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._started = time.monotonic()
        self._log = open(self.log_dir / LOG_NAME, "a")
        self.session: AgentSession | None = None
        ready = queue.Queue()
        threading.Thread(target=self._work, args=(ready,), daemon=True, name="cell").start()
        error = ready.get()
        if error is not None:
            raise error

    # -- the worker --------------------------------------------------------------

    def _work(self, ready: queue.Queue) -> None:
        try:
            seed = episode_seed(PUBLIC_MASTER, SPLIT, self.layout)
            self.session = AgentSession(
                self.task, seed, OBSERVATION_MODE, Perturbation(), self.think_time_scale, self.mode
            )
            self.session.budget = call_budget(self.task, self.budget_factor)
        except Exception as error:
            ready.put(error)
            return
        ready.put(None)
        while True:
            work, answer = self._jobs.get()
            try:
                answer.put((work(), None))
            except Exception as error:
                answer.put((None, error))

    def _do(self, work):
        answer = queue.Queue()
        self._jobs.put((work, answer))
        result, error = answer.get()
        if error is not None:
            raise error
        return result

    # -- what an agent may do ------------------------------------------------------

    def touch(self, now: float) -> None:
        """The agent has shown up: from `now` on, time without a call is thinking time."""
        self._do(lambda: self._touch(now))

    def _touch(self, now: float) -> None:
        if self._idle_since is None:
            self._idle_since = now

    def status(self) -> dict:
        return self._do(self._status)

    def _status(self) -> dict:
        session = self.session
        return {
            "done": session.done,
            "end_reason": session.end_reason,
            "calls_used": session.tool_calls,
            "calls_allowed": session.budget,
            "judged": self._verdict is not None,
        }

    def call(self, calls: list[tuple[str, object]], received: float, source: str, raw: bool = False) -> list[dict]:
        """Carry out the tool calls of one request, in order, as the suite carries out the tool calls of one
        reply: the wall time since the last request ended is charged first as thinking time, and no time is
        charged between the calls."""
        return self._do(lambda: self._call(calls, received, source, raw))

    def _call(self, calls, received: float, source: str, raw: bool) -> list[dict]:
        session = self.session
        self._touch(received)
        idle = max(0.0, received - self._idle_since)
        session.think(idle)  # does nothing once the attempt is over
        started = time.monotonic()
        results = []
        for name, args in calls:
            results.append(_wire(session.call(name, args), raw))
            self._flush(source, started)
            started = time.monotonic()
        self._idle_since = time.monotonic()
        return results

    # -- what an agent may not do: the reference (off unless switched on), the judge (local callers only) ----

    def reference(self) -> dict:
        return self._do(self._reference)

    def _reference(self) -> dict:
        session = self.session
        if not self.allow_reference:
            raise Refused(403, "the reference is switched off; it is on only when the simulator was started for an oracle run")
        if session.done or session.tool_calls:
            raise Refused(409, "the reference runs on an untouched attempt only")
        self._reference_ran = True
        started = time.monotonic()
        try:
            session.family.controllers["reference"](session, 0.0)
        except ValueError as error:  # the suite's reference has no solution for this job in this mode
            raise Refused(501, str(error)) from None
        finally:
            self._flush("reference", started)
            self._idle_since = time.monotonic()
        return self._status()

    def judge(self) -> dict:
        return self._do(self._judge)

    def _judge(self) -> dict:
        if self._verdict is not None:
            return self._verdict
        session = self.session
        closed_by = "agent"
        if not session.done:
            # The suite has no way to end an attempt from outside. `finish` is the call that ends one, takes no
            # cell time, lets the judge wait its settle time, and replays.
            closed_by = "judge"
            started = time.monotonic()
            session.call("finish", {"message": JUDGE_FINISH})
            self._flush("judge", started)
        result = session.result()
        session.close()
        episode = self._episode(result)
        self._write_run(episode)
        self._verdict = {
            "passed": bool(result["success"]),
            "reward": int(bool(result["success"])),
            "reason": result["diagnosis"],
            "failure_category": result["failure_category"],
            "end_reason": result["end_reason"],
            "closed_by": closed_by,
            "metrics": episode["metrics"],
            **{key: episode[key] for key in ("tool_calls", "invalid_calls", "sim_time", "think_time_s", "robot_time_s")},
            "trajectory_sha256": result["trajectory_sha256"],
            "calls_allowed": session.budget,
        }
        # Nothing is logged after the verdict (the session is closed), so the log's digest in the seal is final.
        self._log.flush()
        self._verdict["seal"] = seal.make(
            self._seal_key, task=self.task, layout=self.layout, reward=self._verdict["reward"],
            reason=self._verdict["reason"], calls_sha256=seal.file_sha256(self.log_dir / LOG_NAME),
            reference=self._reference_ran, sealed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )  # fmt: skip
        (self.log_dir / VERDICT_NAME).write_text(json.dumps(self._verdict, indent=1))
        (self.log_dir / REWARD_NAME).write_text(str(self._verdict["reward"]))
        return self._verdict

    # -- records -------------------------------------------------------------------

    def _flush(self, source: str, started: float) -> None:
        """Append to the log what the session has recorded since the last flush: think entries and tool calls,
        each in the suite's own trajectory form under `entry`."""
        session = self.session
        now = time.monotonic()
        for entry in session.calls[self._logged :]:
            line = {
                "seq": self._logged,
                "source": "clock" if entry["tool"] == THINK_ENTRY else source,
                "wall_s": round(now - self._started, 3),
                "cell_time_s": round(session.sim.time, 3),
                "entry": entry,
            }
            if entry["tool"] != THINK_ENTRY:
                line["took_wall_s"] = round(now - started, 3)
            self._log.write(json.dumps(_plain(line)) + "\n")
            self._logged += 1
        self._log.flush()

    def _episode(self, result: dict) -> dict:
        """The episode record as `ternfield.run` writes it for a run on the general interface."""
        session = self.session
        episode = {
            "slot": self.layout,
            "started_at": self._started_at,
            **result,
            "wall_seconds": round(time.monotonic() - self._started, 3),
            "policy_type": self.mode.name,
        }
        waited = result["think_time_s"]
        if self.mode.code:
            episode.update(general_code.totals(session.calls))
            waited += episode["code_compute_time_s"]
        episode["robot_time_s"] = round(result["sim_time"] - waited * self.think_time_scale, 3)
        return _plain(episode)

    def _write_run(self, episode: dict) -> None:
        contract = make_contract(
            self.task, "agent", OBSERVATION_MODE, CONTROLLER, Perturbation(), SPLIT, PUBLIC_MASTER, 1,
            think_time_scale=self.think_time_scale, slots=[self.layout], policy_type=self.mode.name,
        )  # fmt: skip
        RunRecorder(self.log_dir / RUN_DIR, contract).add(episode, self.session.calls)
        (self.log_dir / RUN_DIR / BUDGET_FILE).write_text(json.dumps({"call_budget_factor": self.budget_factor}))


def _plain(value):
    """numpy numbers and arrays as plain JSON values."""
    import numpy as np

    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return value
