"""Wall clocks for the fetch stage (quality push item 2; the 12-08 hang).

On 12-08 the 05:00 run read Gmail at 05:24 and its fetch stage ended at 18:12 with a broken pipe: an IMAP read on a
dead connection with no timeout (the 120 s socket timeout came the next day), and the error then failed the whole run,
so no edition. The same morning one podcast feed took 14 minutes to send its body, a few bytes at a time, past a
20-second read timeout (that timeout is per read, not per request). Three clocks close those gaps:

  budget      the whole fetch stage (fetch.budget_minutes, 20). Sources not started when it is spent are skipped,
              logged as such (`SKIP ... fetch budget spent`), and the run goes on to analysis and writing. A skipped
              source is not a failing one: it is listed in the stage's `budget.skipped`, not in `per_source`.
  per source  each web source in fetch.py gets fetch.source_seconds (180) of wall clock, bodies included: a body
              still arriving at the deadline is abandoned (`Bounded`, `wall_get`).
  backstop    the other fetchers (Gmail, Bluesky, Slack, X) run under `call`: if one is still busy GRACE seconds past
              the budget the run stops waiting for it. Gmail also gets `on_deadline`, which cuts its IMAP socket at
              the deadline, so a read blocked on a dead connection returns at once.

Every deadline is on the wall clock (time.time), re-read in short polls: on 12-08 the Mac slept for about five of
those thirteen hours, and a monotonic clock does not count sleep."""
from __future__ import annotations

import threading
import time

GRACE = 30.0                # how long `call` waits past the budget before it abandons a fetcher


class WallClockTimeout(TimeoutError):
    """A request or fetcher ran past its wall clock ("timeout" in the text: Sources page category "timeout")."""


class Budget:
    def __init__(self, seconds: float, clock=time.time):
        self.clock = clock
        self.seconds = float(seconds)
        self.deadline = clock() + self.seconds

    def left(self) -> float:
        return self.deadline - self.clock()

    def spent(self) -> bool:
        return self.left() <= 0

    def overrun(self, grace: float = GRACE) -> bool:
        """Past the budget by more than `grace`: whoever is still fetching has been abandoned by `call`."""
        return self.left() < -grace

    def until(self, seconds: float) -> float:
        """A deadline `seconds` from now, never past the budget's own."""
        return min(self.deadline, self.clock() + float(seconds))


def from_cfg(cfg: dict, clock=time.time) -> Budget:
    return Budget(float((cfg.get("fetch") or {}).get("budget_minutes", 20)) * 60, clock)


def source_seconds(fetch_cfg: dict) -> float:
    """fetch.source_seconds (given the fetch section): one web source's wall clock, every request included."""
    return float((fetch_cfg or {}).get("source_seconds", 180))


def wall_get(client, url, deadline: float, clock=time.time, **kw):
    """client.get(url) with a wall clock: the body is streamed and abandoned at `deadline` (WallClockTimeout).
    Returns an ordinary httpx.Response with the body read (decoded once, as client.get would)."""
    import httpx
    if clock() >= deadline:
        raise WallClockTimeout("wall-clock timeout before the request started")
    with client.stream("GET", url, **kw) as r:
        chunks, n = [], 0
        try:
            for c in r.iter_raw():
                chunks.append(c)
                n += len(c)
                if clock() >= deadline:
                    raise WallClockTimeout(f"wall-clock timeout: the body was still arriving ({n} bytes so far)")
        except httpx.StreamConsumed:                 # an in-memory response (a mock transport): already all here
            r.read()
            return r
        return httpx.Response(r.status_code, headers=r.headers, content=b"".join(chunks), request=r.request)


class Bounded:
    """An httpx client whose get() stops at one wall-clock deadline (a source's). Everything else passes through."""

    def __init__(self, client, deadline: float, clock=time.time):
        self._client, self.deadline, self._clock = client, deadline, clock

    def get(self, url, **kw):
        return wall_get(self._client, url, self.deadline, self._clock, **kw)

    def __getattr__(self, name):
        return getattr(self._client, name)


def call(fn, budget: Budget, poll: float = 1.0, grace: float = GRACE, name: str = "fetch-call"):
    """Run fn() under the budget. -> ("ok", result) | ("error", "Type: message") | ("skipped", why).
    Skipped when the budget is already spent, or when fn is still running `grace` seconds after it was (fn's thread
    is then left behind, a daemon; the fetchers that keep state check Budget.overrun before saving it)."""
    if budget.spent():
        return "skipped", "fetch budget spent"
    box: dict = {}

    def work():
        try:
            box["result"] = fn()
        except BaseException as e:  # noqa: BLE001 - reported to the caller, never raised in the thread
            box["error"] = e

    t = threading.Thread(target=work, daemon=True, name=name)
    t.start()
    while t.is_alive() and not budget.overrun(grace):
        t.join(poll)
    if t.is_alive():
        return "skipped", f"still running {grace:.0f} s past the fetch budget: abandoned"
    if "error" in box:
        e = box["error"]
        return "error", f"{type(e).__name__}: {e}"[:300]
    return "ok", box.get("result")


def on_deadline(budget: Budget, action, poll: float = 2.0) -> threading.Event:
    """Call action() once when the budget is spent (from a daemon thread). Set the returned Event to stand it down."""
    stop = threading.Event()

    def watch():
        while not stop.wait(poll):
            if budget.spent():
                try:
                    action()
                except Exception:  # noqa: BLE001
                    pass
                return

    threading.Thread(target=watch, daemon=True, name="fetch-deadline").start()
    return stop
