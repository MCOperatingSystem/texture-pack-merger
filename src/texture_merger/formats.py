# SPDX-License-Identifier: GPL-3.0-or-later
"""Minecraft versions, resource pack formats and pack.mcmeta."""

import json
import math
import os

INF = math.inf


def _data_file():
    here = os.path.dirname(os.path.realpath(__file__))
    for p in (os.path.join(os.environ.get("TEXTURE_MERGER_DATA", here), "formats.json"),  # the phone app
              "/usr/share/texture-pack-merger/formats.json",
              os.path.join(here, "..", "..", "data", "formats.json"),
              os.path.join(here, "..", "formats.json")):  # the Windows build
        p = os.path.normpath(p)  # (in the Windows and Mac builds this folder itself isn't there)
        if os.path.isfile(p):
            return p
    raise FileNotFoundError("formats.json")


def _load():
    with open(_data_file()) as f:
        return [(v, (f_[0], f_[1])) for v, f_ in json.load(f)["versions"]]


VERSIONS = _load()  # newest first: [("26.4", (104, 0)), ...]
NEWEST_FORMAT_MAJOR = VERSIONS[0][1][0]


def version_key(v):
    out = []
    for part in v.split("."):
        out.append(int(part) if part.isdigit() else 0)
    return out


def format_of(version):
    """Pack format (major, minor) for a Minecraft version like "1.21.11" (None if unknown)."""
    for v, f in VERSIONS:
        if v == version:
            return f
    # a version newer than the list (or a snapshot): use the closest known one
    known = [v for v, _ in VERSIONS]
    if not version:
        return None
    try:
        key = version_key(version)
    except ValueError:
        return None
    older = [v for v in known if version_key(v) <= key]
    if older:
        return format_of(max(older, key=version_key))
    return None


def versions_for_major(major):
    return [v for v, f in VERSIONS if f[0] == major]


def describe_range(lo, hi):
    """Human text for a format range: "1.20 - 1.21.11"."""
    if lo is None:
        return ""
    lo_m = lo[0]
    hi_m = hi[0] if hi is not None else lo_m
    vers = [v for v, f in VERSIONS if lo_m <= f[0] <= hi_m]
    if not vers:
        if lo_m > NEWEST_FORMAT_MAJOR:
            return "a newer Minecraft"
        return "an older Minecraft" if hi_m < 4 else "Minecraft"
    vers.sort(key=version_key)
    if hi_m > NEWEST_FORMAT_MAJOR:
        return f"{short(vers[0])} and newer"
    if vers[0] == vers[-1]:
        return short(vers[0])
    return f"{short(vers[0])} - {short(vers[-1])}"


def short(v):
    return v


# ---- reading pack.mcmeta ----

def _as_mm(x, upper):
    """A min_format/max_format value -> (major, minor). An upper bound given as just a
    major number takes every minor of that major."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return (int(x), INF if upper else 0)
    if isinstance(x, list) and x and all(isinstance(i, (int, float)) for i in x):
        if len(x) == 1:
            return (int(x[0]), INF if upper else 0)
        return (int(x[0]), int(x[1]))
    return None


def _old_range(x):
    """pack_format / supported_formats / overlay "formats" -> ((maj, 0), (maj, INF))."""
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return (int(x), 0), (int(x), INF)
    if isinstance(x, list) and len(x) == 2 and all(isinstance(i, (int, float)) for i in x):
        return (int(x[0]), 0), (int(x[1]), INF)
    if isinstance(x, dict) and "min_inclusive" in x and "max_inclusive" in x:
        try:
            return (int(x["min_inclusive"]), 0), (int(x["max_inclusive"]), INF)
        except (TypeError, ValueError):
            return None
    return None


def entry_range(d):
    """The format range a pack (its "pack" object) or an overlay entry says it supports."""
    if not isinstance(d, dict):
        return None
    if "min_format" in d and "max_format" in d:
        lo, hi = _as_mm(d["min_format"], False), _as_mm(d["max_format"], True)
        if lo and hi:
            return lo, hi
    for key in ("formats", "supported_formats"):
        if key in d:
            r = _old_range(d[key])
            if r:
                return r
    if "pack_format" in d:
        return _old_range(d["pack_format"])
    return None


def in_range(fmt, rng):
    if rng is None or fmt is None:
        return False
    return rng[0] <= (fmt[0], fmt[1]) <= rng[1]


def mcmeta_for(fmt, description):
    """pack.mcmeta for one target format (major, minor)."""
    major, minor = fmt
    pack = {"description": description}
    if major >= 65:
        # new style (1.21.9+): min_format/max_format, pack_format no longer needed
        pack["min_format"] = [major, 0]
        pack["max_format"] = [major, minor]
    else:
        pack["pack_format"] = major
    return json.dumps({"pack": pack}, indent=2, ensure_ascii=False) + "\n"


def text_of(component):
    """Plain text of a Minecraft text component (pack descriptions), without § codes."""
    if component is None:
        return ""
    if isinstance(component, str):
        out = component
    elif isinstance(component, list):
        out = "".join(text_of(c) for c in component)
    elif isinstance(component, dict):
        out = str(component.get("text", component.get("translate", "")))
        out += "".join(text_of(c) for c in component.get("extra", []) or [])
    else:
        out = str(component)
    return strip_codes(out)


def strip_codes(s):
    res, skip = [], False
    for ch in s:
        if skip:
            skip = False
            continue
        if ch == "§":
            skip = True
            continue
        res.append(ch)
    return "".join(res)
