# SPDX-License-Identifier: GPL-3.0-or-later
"""The phone app's side of Texture Pack Merger: the computer version's packs.py, merge.py and
modrinth.py do the work."""

import json
import os
import re
import shutil
import threading
import time

import phone

os.environ["TEXTURE_MERGER_DATA"] = os.path.join(phone.data, "app")
os.environ["XDG_DATA_HOME"] = phone.files
os.environ["XDG_CACHE_HOME"] = phone.cache

from texture_merger import finder, formats, merge, modrinth, packs  # noqa: E402

SESSION = os.path.join(phone.files, "session.json")
OWN = os.path.join(phone.files, "packs")
project = merge.Project()
_hits = {}
_lock = threading.RLock()
_cancel = threading.Event()


def _save():
    with open(SESSION + ".new", "w") as f:
        json.dump({**project.to_json(), "packs": list(dict.fromkeys(p.path.split("!/")[0] for p in project.packs)),
                   "order": [p.id for p in project.packs]}, f)
    os.replace(SESSION + ".new", SESSION)


def start():
    with _lock:
        if not project.packs and os.path.isfile(SESSION):
            try:
                with open(SESSION) as f:
                    was = json.load(f)
                project.set_version(was["version"])
                got = {}
                for path in was["packs"]:
                    try:
                        got.update({p.id: p for p in packs.open_packs(path)})
                    except packs.NotAPack:
                        pass
                project.packs = [got[i] for i in was["order"] if i in got]
                project.choices, project.icon_from = was["choices"], was["icon_from"]
            except (OSError, ValueError, KeyError):
                pass
        _vanilla()
        return state()


def _vanilla():
    """Minecraft's own textures, when they were downloaded for (about) this version."""
    v, jar = finder.best_jar(project.version, finder.client_jars())
    if project.vanilla is None or project.vanilla.path != jar:
        try:
            project.vanilla = packs.VanillaPack(jar, v) if jar else None
        except (packs.NotAPack, OSError):
            project.vanilla = None


def state():
    with _lock:
        texs = project.textures()
        return {"packs": [{"id": p.id, "name": p.name, "about": p.description, "made_for": p.made_for, "icon": bool(p.icon),
                           "fits": p.fits(project.fmt), "textures": sum(t in project.eff(p) for t in texs)} for p in project.packs],
                "version": project.version, "versions": [v for v, _ in formats.VERSIONS],
                "default": project.vanilla.version if project.vanilla else None,
                "textures": len(texs), "clash": sum(project.differs(t) for t in texs), "picked": sum(project.is_picked(t) for t in texs)}


def _changed():
    project.changed()
    _save()
    return state()


# ---- packs ----------------------------------------------------------------------------------

def add(files):
    """Files the person picked: copies in the cache, kept with the app's own."""
    wrong, new = [], 0
    for f in files:
        folder = os.path.join(OWN, str(time.time_ns()))
        os.makedirs(folder)
        path = os.path.join(folder, f["name"] if f["name"].lower().endswith((".zip", ".jar")) else f["name"] + ".zip")
        shutil.move(f["path"], path)
        try:
            new += _add(packs.open_packs(path))
        except packs.NotAPack as e:
            wrong.append(str(e))
            shutil.rmtree(folder)
    if wrong and not new:
        raise phone.Problem(wrong[0])
    return _changed()


def _add(found):
    with _lock:
        have = {p.id for p in project.packs}
        found = [p for p in found if p.id not in have]
        project.packs[:0] = found
        return len(found)


def move(id, to):
    with _lock:
        p = project.pack(id)
        project.packs.remove(p)
        project.packs.insert(to, p)
        return _changed()


def remove(id):
    with _lock:
        p = project.pack(id)
        project.packs.remove(p)
        p.close()
        path = p.path.split("!/")[0]
        if path.startswith(phone.files) and not any(q.path.split("!/")[0] == path for q in project.packs):
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        return _changed()


def version(v):
    with _lock:
        project.set_version(v)
        _vanilla()
        return _changed()


def modrinth_search(text, offset, any_version=False):
    try:
        hits, total = modrinth.search(text, None if any_version else project.version, "relevance" if text.strip() else "downloads", offset)
    except modrinth.ModrinthError as e:
        raise phone.Problem(str(e)) from e
    _hits.update({h["project_id"]: h for h in hits})
    return {"total": total, "next": offset + modrinth.PAGE,
            "hits": [{"id": h["project_id"], "title": h["title"], "author": h.get("author", ""), "about": h.get("description", ""),
                      "downloads": h.get("downloads", 0), "icon": h.get("icon_url") or None} for h in hits]}


def modrinth_get(id):
    h = _hits[id]
    try:
        path, exact, _ = modrinth.download(h, project.version, lambda a, b: phone.emit("getting", {"id": id, "part": a / b if b else None}))
        found = packs.open_packs(path)
    except (modrinth.ModrinthError, packs.NotAPack) as e:
        raise phone.Problem(str(e)) from e
    for p in found:
        p.name = h["title"] if len(found) == 1 else p.name
    _add(found)
    return {**_changed(), "exact": exact}


# ---- textures -------------------------------------------------------------------------------

def textures(category="", text="", clash=False):
    words = text.lower().replace("_", " ").split()
    with _lock:
        out = []
        for t in project.textures():
            if category and merge.category(t) != category or clash and not project.differs(t):
                continue
            hay = t.lower().replace("_", " ")
            if all(w in hay for w in words):
                w = project.winner(t)
                out.append([t, merge.nice_name(t), project.packs.index(w) if w else -1, project.is_picked(t), len(project.candidates(t))])
        have = {merge.category(t) for t in project.textures()}
        return {"list": out, "categories": [c for c in merge.CATEGORIES if c in have]}


def one(tex):
    with _lock:
        w = project.winner(tex)
        return {"now": w.id if w else merge.DEFAULT, "picked": project.is_picked(tex), "packs": [{"id": p.id, "name": p.name} for p in project.candidates(tex)],
                "default": bool(project.vanilla and tex in project.vanilla.effective(None))}


def pick(texs, id):
    """id: a pack, "default", or None for "the top pack that has it"."""
    with _lock:
        n = len(texs)
        if id is None:
            project.unpick(texs)
        else:
            n = project.pick_many(texs, id)
        _save()
        return n


def get_default():
    try:
        finder.download_client_jar(project.version, lambda a, b: phone.emit("getting", {"id": "default", "part": a / b if b else None}))
    except ValueError as e:
        raise phone.Problem(str(e)) from e
    except OSError as e:
        raise phone.Problem("Couldn't reach Mojang. Check your internet connection.") from e
    with _lock:
        _vanilla()
    return state()


def serve(path, query):
    with _lock:
        p = project.vanilla if query.get("pack") == merge.DEFAULT else project.pack(query["pack"]) if "pack" in query else project.winner(query["t"])
        if path == "icon":
            return ("image/png", p.icon) if p and p.icon else None
        if p is None:       # (Minecraft's own is used)
            p = project.vanilla
        key = p and p.effective(project.fmt).get(query["t"])
        return ("image/png", p.read_key(key)) if key else None


# ---- making it ------------------------------------------------------------------------------

def make(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", name).strip(" .") or "My pack"
    if not project.packs:
        raise phone.Problem("Add a pack first.")
    out = os.path.join(phone.cache, name + ".zip")
    _cancel.clear()

    def tell(a, b):
        phone.busy(f"Making {name}", a / b)
        phone.emit("making", a / b)
    try:
        tell(0, 1)
        done = project.write(out, name, tell, _cancel.is_set)
        size = os.path.getsize(out)
        saved = phone.save(out, name + ".zip", "application/zip")
    except InterruptedError:
        return None
    except OSError as e:
        raise phone.Problem("There isn't enough free space on the phone." if e.errno == 28 else f"Couldn't save the pack: {e.strerror or e}.") from e
    finally:
        phone.busy(None)
    return {"saved": saved, "size": size, "files": done["files"], "packs": [p.name for p in done["packs"]]}


def stop():
    _cancel.set()
