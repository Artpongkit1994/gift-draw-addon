# -*- coding: utf-8 -*-
"""Gift Draw core: pure Python, no NVDA imports, so it can be unit tested."""

import json
import math
import random
import time
from pathlib import Path


def clean(text):
    return " ".join((text or "").split())


def split_name(entry):
    """'Real Name|say as' -> (display, spoken). Without '|' both are the same."""
    if "|" in entry:
        a, b = entry.split("|", 1)
        a, b = a.strip(), b.strip()
        if a and b:
            return a, b
        entry = a or b
    return entry, entry


class Draw:
    """names   = people still in the box
    winners = dicts: name, say, entry, number, time"""

    def __init__(self, path=None, rng=None, name="", on_change=None):
        self.path = Path(path) if path else None
        self.rng = rng or random.SystemRandom()
        self.name = name
        self.on_change = on_change
        self.names = []
        self.winners = []
        if self.path and self.path.exists():
            self.load()

    def to_dict(self):
        return {"name": self.name, "names": self.names, "winners": self.winners}

    def from_dict(self, d):
        self.name = str(d.get("name", self.name))
        self.names = [str(x) for x in d.get("names", [])]
        self.winners = [w for w in d.get("winners", []) if isinstance(w, dict) and "entry" in w]

    # ---- persistence ---------------------------------------------------
    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.names = [str(x) for x in d.get("names", [])]
        self.winners = [w for w in d.get("winners", []) if isinstance(w, dict) and "entry" in w]

    def save(self):
        if self.on_change:
            self.on_change()
            return
        if not self.path:
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"names": self.names, "winners": self.winners},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # ---- names ---------------------------------------------------------
    def add_name(self, text):
        """Returns (status, entry). status: ok | empty | duplicate"""
        e = clean(text)
        if not e:
            return "empty", ""
        if e in self.names or e in [w["entry"] for w in self.winners]:
            return "duplicate", e
        self.names.append(e)
        self.save()
        return "ok", e

    def remove_name(self, index):
        if 0 <= index < len(self.names):
            e = self.names.pop(index)
            self.save()
            return e
        return None

    def return_winner(self, index):
        """Put a winner back into the box (e.g. not present)."""
        if 0 <= index < len(self.winners):
            w = self.winners.pop(index)
            self.names.append(w["entry"])
            for i, x in enumerate(self.winners, 1):
                x["number"] = i
            self.save()
            return w
        return None

    def reset_winners(self):
        for w in self.winners:
            self.names.append(w["entry"])
        self.winners = []
        self.save()

    # ---- drawing -------------------------------------------------------
    def pick(self):
        """Choose a winner at random from the box without changing anything."""
        if not self.names:
            return None
        return self.rng.choice(self.names)

    def confirm(self, entry):
        """Move the picked person from the box to the winners list."""
        self.names.remove(entry)
        disp, say = split_name(entry)
        w = {"name": disp, "say": say, "entry": entry,
             "number": len(self.winners) + 1, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.winners.append(w)
        self.save()
        return w

    def draw(self):
        e = self.pick()
        return self.confirm(e) if e is not None else None

    # ---- texts ---------------------------------------------------------
    @staticmethod
    def label(entry):
        return split_name(entry)[0]

    def announce_text(self, w):
        return "ผู้โชคดีคนที่ %d คือ %s" % (w["number"], w["say"])


def slow_schedule(total, first=0.4, last=3.0):
    """Gaps in seconds between names while the wheel slows down.
    They grow smoothly from `first` toward `last` and add up to exactly `total`.
    The final gap ends exactly at `total` (that is when the winner is announced)."""
    total = float(total)
    if total <= first * 2:
        return [total]
    last = min(last, total / 2.0)
    ratio_target = last / first
    if ratio_target <= 1.0:
        return [total]
    r = 1.0 + (ratio_target - 1.0) * first / total
    n = max(2, int(round(math.log(ratio_target) / math.log(r))))
    gaps = [first * (r ** k) for k in range(n)]
    scale = total / sum(gaps)
    return [g * scale for g in gaps]


class Book:
    """Several independent draws (for example prizes and gifts) saved in one file.
    Each draw keeps its own names and winners, so you can switch back and forth."""

    DEFAULT_NAME = "ชุดที่ 1"

    def __init__(self, path=None, rng=None):
        self.path = Path(path) if path else None
        self.rng = rng
        self.sets = []
        self.cur = 0
        if self.path and self.path.exists():
            self.load()
        if not self.sets:
            self.sets = [self._make(self.DEFAULT_NAME)]
            self.cur = 0

    def _make(self, name):
        return Draw(None, self.rng, name=name, on_change=self.save)

    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        if isinstance(d.get("sets"), list):
            for item in d["sets"]:
                if isinstance(item, dict):
                    x = self._make(str(item.get("name", "")) or "ชุดที่ %d" % (len(self.sets) + 1))
                    x.from_dict(item)
                    self.sets.append(x)
            self.cur = int(d.get("current", 0) or 0)
        elif "names" in d:      # file from the first version: one list only
            x = self._make(self.DEFAULT_NAME)
            x.from_dict(d)
            x.name = self.DEFAULT_NAME
            self.sets.append(x)
        if self.cur < 0 or self.cur >= len(self.sets):
            self.cur = 0

    def save(self):
        if not self.path:
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"current": self.cur, "sets": [x.to_dict() for x in self.sets]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def current(self):
        return self.sets[self.cur]

    def titles(self):
        return [x.name for x in self.sets]

    def select(self, i):
        if 0 <= i < len(self.sets):
            self.cur = i
            self.save()
        return self.current

    def _taken(self, name, skip=-1):
        low = name.lower()
        return any(i != skip and x.name.lower() == low for i, x in enumerate(self.sets))

    def add_set(self, name):
        n = clean(name)
        if not n:
            return "empty"
        if self._taken(n):
            return "duplicate"
        self.sets.append(self._make(n))
        self.cur = len(self.sets) - 1
        self.save()
        return "ok"

    def rename_set(self, i, name):
        n = clean(name)
        if not n:
            return "empty"
        if self._taken(n, skip=i):
            return "duplicate"
        self.sets[i].name = n
        self.save()
        return "ok"

    def delete_set(self, i):
        if len(self.sets) <= 1:
            return "last"
        self.sets.pop(i)
        if self.cur >= len(self.sets):
            self.cur = len(self.sets) - 1
        elif i < self.cur:
            self.cur -= 1
        self.save()
        return "ok"


# ---- wheel geometry (pure maths, shared by the drawing code and the tests) ----
# theta = how far the wheel has turned clockwise, in degrees. Sector 0 starts at the
# top (the pointer) and sectors run clockwise. The pointer is fixed at the top.

def sector_index(theta, n):
    """Which sector is under the pointer."""
    if n <= 0:
        return 0
    phi = (-theta) % 360.0
    return int(phi / (360.0 / n)) % n


def landing_plan(theta0, idx, n, omega, total, jitter=0.0):
    """Plan an ease-out stop that lands the pointer on sector `idx`.
    Starts at speed `omega` (deg/s) and takes `total` seconds.
    Returns (D, k): angle(u) = theta0 + D * (1 - (1 - u) ** k), u = elapsed / total,
    so the starting speed is D * k / total = omega and the end speed is 0."""
    s = 360.0 / n
    target_phi = (idx + 0.5 + jitter) * s
    theta_final = (-target_phi) % 360.0
    base = (theta_final - theta0) % 360.0
    want = omega * total / 3.0
    m = max(1, int(round((want - base) / 360.0)))
    D = base + 360.0 * m
    k = omega * total / D
    return D, k


def wheel_angle(theta0, D, k, u):
    u = min(1.0, max(0.0, u))
    return theta0 + D * (1.0 - (1.0 - u) ** k)
