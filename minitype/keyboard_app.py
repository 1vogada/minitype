"""Learn as you type, for a magnetic (Hall-effect) keyboard: the MAX68HE.

The keyboard's own app runs a small local web server. While its "learn as
you type" is on, it watches how deep you press each key - in minitype or
anywhere else - and keeps moving each key's actuation point to your real
presses, by itself. minitype only switches it on and off and reads how far
it has got; it never applies anything and never asks to.

One endpoint, POST SERVER + PATH with a JSON body:
    {"action": "status" | "on" | "off"}   (optional "percent" 30..95, "floorMm" 0.1..2)
    {"action": "accept", "key", "group"?} | {"action": "dismiss", "key"}   (a suggestion)
    {"action": "events", "events": [{"t", "expected", "typed"}, ...]}   (a test's keystrokes,
        at most MAX_EVENTS a call; see keystrokes.py - the app matches them to key depth)
and a JSON answer:
    {"on", "percent", "floorMm", "minPresses", "tunedKeys", "learningKeys",
     "lastApply", "lastError", "keys": [...]}
(the events answer may add "patterns": what the app made of the mistakes)
or, when something's wrong, a non-2xx status with {"error": "message"}.
The app not running at all is normal: most people don't have the keyboard.
Standard library only, a short timeout, and nothing here ever raises.
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

SERVER = "http://localhost:6869"      # the keyboard app's server (settings: keyboard server)
PATH = "/api/learn/typing"
TIMEOUT = 1.0                         # seconds: it's on this machine, or it isn't running
ACTIONS = ("status", "on", "off")
PERCENT = (30, 95)                    # the range the server takes
FLOOR_MM = (0.1, 2.0)
NOT_RUNNING = "app not running"
MAX_EVENTS = 2000                     # keystrokes per events call
MAX_BYTES = 60000                     # JSON per events call: under the app's 64 KB body limit
EVENTS_TIMEOUT = 10.0                 # seconds for one events call: the app matches each keystroke to key depth
FLUSH = 2.5                           # seconds quitting waits for the last sends


class Answer:
    """What the keyboard app said: `state` its reply (a dict), or `error`
    why there isn't one (NOT_RUNNING when nothing answered)."""

    def __init__(self, state=None, error=None):
        self.state = state
        self.error = error

    @property
    def ok(self):
        return self.state is not None

    @property
    def on(self):
        return bool(self.ok and self.state.get("on"))

    def line(self):
        """The short status: "keyboard learn: on · 42 keys tuned",
        "keyboard learn: off", "keyboard learn: app not running"."""
        if not self.ok:
            return f"keyboard learn: {self.error or NOT_RUNNING}"
        s = self.state
        if not s.get("on"):
            return "keyboard learn: off"
        parts = ["on"]
        tuned, learning = _count(s.get("tunedKeys")), _count(s.get("learningKeys"))
        parts.append(f"{tuned} key{'' if tuned == 1 else 's'} tuned")
        if learning:
            parts.append(f"{learning} learning")
        if isinstance(s.get("lastError"), str) and s["lastError"]:
            parts.append(_short(s["lastError"]))
        return "keyboard learn: " + " · ".join(parts)


def _count(v):
    return v if type(v) is int and v >= 0 else 0


def _short(text, n=40):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def server_url(server):
    """The server to ask: `server` if it's an http(s) address, else SERVER."""
    if isinstance(server, str):
        server = server.strip().rstrip("/")
        if server.startswith(("http://", "https://")) and len(server) > len("http://"):
            return server
    return SERVER


def body(action, percent=None, floor_mm=None):
    """The request body, or None if the action isn't one the server takes.
    A percent or floor outside the server's range is left out."""
    if action not in ACTIONS:
        return None
    out = {"action": action}
    if type(percent) is int and PERCENT[0] <= percent <= PERCENT[1]:
        out["percent"] = percent
    if isinstance(floor_mm, (int, float)) and not isinstance(floor_mm, bool) \
            and FLOOR_MM[0] <= floor_mm <= FLOOR_MM[1]:
        out["floorMm"] = floor_mm
    return out


def call(action, server=SERVER, percent=None, floor_mm=None, timeout=TIMEOUT):
    """Ask the keyboard app; always an Answer, never an exception."""
    data = body(action, percent, floor_mm)
    if data is None:
        return Answer(error=f"unknown action {action!r}")
    answer = _post(data, server, timeout)
    if answer.ok:
        send_waiting(server)               # it answers: what was saved while it was down goes now
    return answer


def _url(server):
    """server_url, with localhost as 127.0.0.1: on Windows "localhost" tries IPv6
    (::1) first, and the app only listens on IPv4, so every call lost ~2 s."""
    return re.sub(r"^(https?://)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", server_url(server))


def _post(data, server, timeout):
    req = urllib.request.Request(
        _url(server) + PATH, data=json.dumps(data).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            reply = _json(r.read())
    except urllib.error.HTTPError as e:
        try:
            reply = _json(e.read())
        except Exception:
            reply = None
        why = reply.get("error") if isinstance(reply, dict) else None
        return Answer(error=_short(why) if isinstance(why, str) and why else f"error {e.code}")
    except (urllib.error.URLError, OSError, ValueError):
        return Answer(error=NOT_RUNNING)       # refused, timed out, no such host
    except Exception:
        return Answer(error=NOT_RUNNING)
    if not isinstance(reply, dict) or not isinstance(reply.get("on"), bool):
        return Answer(error="odd answer from the app")
    return Answer(state=reply)


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        return None


def status(server=SERVER):
    return call("status", server)


def switch(on, server=SERVER):
    """Learning on or off."""
    return call("on" if on else "off", server)


def events_body(events):
    return {"action": "events", "events": list(events)}


def batches(events, n=None, max_bytes=None):
    """The events in calls of at most n (MAX_EVENTS) and at most max_bytes (MAX_BYTES)
    of JSON each: the app drops the connection on a body over 64 KB, which looked like
    "not running" and kept the queue forever. One event bigger than that goes alone."""
    n = n or MAX_EVENTS
    max_bytes = max_bytes or MAX_BYTES
    out, part, size = [], [], len(json.dumps(events_body([])))
    for e in events:
        add = len(json.dumps(e)) + 2
        if part and (len(part) >= n or size + add > max_bytes):
            out.append(part)
            part, size = [], len(json.dumps(events_body([])))
        part.append(e)
        size += add
    if part:
        out.append(part)
    return out


def send_events(events, server=SERVER, timeout=TIMEOUT):
    """Every event, MAX_EVENTS a call; the last call's Answer (None when
    there was nothing to send). Stops at the first call that fails."""
    answer = None
    for part in batches(events):
        answer = _post(events_body(part), server, timeout)
        if not answer.ok:
            break
    return answer


# Keystrokes the app couldn't take (not running): kept in QUEUE_FILE next to the save and sent first the next time
# it answers, so typing while it's down isn't lost. Without the app there was no depth stream either, so the app
# counts those mistakes but can't tie them to how a key moved. At most MAX_QUEUED events (the oldest go).
QUEUE_FILE = "keyboard_queue.json"
MAX_QUEUED = 20000
_qlock = threading.Lock()


def _queue_path():
    from . import storage                     # storage imports nothing from here
    return storage.path(QUEUE_FILE)


def queued():
    """The events waiting for the app (a list, [] when none or unreadable)."""
    try:
        with open(_queue_path(), encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write_queue(events):
    p = _queue_path()
    try:
        if not events:
            if os.path.exists(p):
                os.remove(p)
            return
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(events[-MAX_QUEUED:], f)
        os.replace(tmp, p)
    except OSError:
        pass                                   # a read-only folder: nothing kept, nothing breaks


def send_queued(events, server=SERVER, timeout=EVENTS_TIMEOUT):
    """The waiting events first, then these; whatever the app can't take because it
    isn't running is kept for next time. The last Answer (None: nothing sent)."""
    with _qlock:
        waiting = queued()
        allev = waiting + list(events)
        answer, sent = None, 0
        for part in batches(allev):
            answer = _post(events_body(part), server, timeout)
            if not answer.ok:
                break
            sent += len(part)
        if answer is not None and not answer.ok and answer.error == NOT_RUNNING:
            _write_queue(allev[sent:])        # down: keep the rest
        elif sent or waiting:
            _write_queue([])                  # taken (or refused for a reason: not kept forever)
        return answer


_sending = []              # the threads still sending, for flush()
_lock = threading.Lock()


def post_events(events, server=SERVER, done=None):
    """send_events in a daemon thread, so nothing waits on it; `done(answer)`
    is called from that thread with the last Answer. Returns the thread
    (None when there's nothing to send)."""
    events = list(events)
    if not events:
        return None
    return _background(lambda: send_queued(events, server), done, "keyboard-events")


def send_waiting(server=SERVER):
    """The saved keystrokes (queued) in the background, MAX_EVENTS a call, now that
    the app answers. The thread, or None when nothing waits or a send is already going
    (that one sends the waiting ones first anyway)."""
    with _lock:
        if any(t.is_alive() and t.name in ("keyboard-events", "keyboard-waiting") for t in _sending):
            return None
    if not os.path.exists(_queue_path()):
        return None
    return _background(lambda: send_queued([], server), None, "keyboard-waiting")


def suggestion_body(key, accept, group=None, fix=None):
    """The answer to one of the app's suggestions: accept (a bounce guard
    group 1 or 2 for "doubles", or fix "rt": its rapid-trigger release
    instead; none for "slips" and "repeats") or dismiss."""
    if not isinstance(key, str) or not key:
        return None
    if not accept:
        return {"action": "dismiss", "key": key}
    out = {"action": "accept", "key": key}
    if fix == "rt":
        out["fix"] = "rt"
    elif group in (1, 2):
        out["group"] = group
    return out


def answer_suggestion(key, accept, group=None, server=SERVER, done=None, fix=None):
    """suggestion_body sent in a daemon thread (the reply is the status,
    to `done`); None when the key isn't one."""
    data = suggestion_body(key, accept, group, fix)
    if data is None:
        return None
    return _background(lambda: _post(data, server, TIMEOUT), done, "keyboard-answer")


def _background(work, done, name):
    def run():
        try:
            answer = work()
            if done is not None and answer is not None:
                done(answer)
        except Exception:
            pass                               # never let it reach the screen
        finally:
            with _lock:
                if t in _sending:
                    _sending.remove(t)

    t = threading.Thread(target=run, daemon=True, name=name)
    with _lock:
        _sending.append(t)
    t.start()
    return t


def flush(timeout=FLUSH):
    """Wait (up to `timeout` seconds in all) for the sends still going: on quit."""
    end = time.monotonic() + timeout
    with _lock:
        going = list(_sending)
    for t in going:
        t.join(max(0.0, end - time.monotonic()))
