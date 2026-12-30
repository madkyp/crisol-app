"""Versiones locales deduplicadas. Nunca escribe en la carpeta del juego."""
import json
import os
import shutil
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from . import jsonio, paths
from .i18n import _
from .store import ModRecord, Profile
from .transaction import checked, digest


def root(st):
    return paths.DATA_DIR / "versions" / st.safe_key


def summary(st):
    return {"version_file": getattr(st, "_snapshot", ""), "profile": st.active, "mods": [[m.uid, m.name, m.version] for m in st.enabled_ordered()]}


def capture(st, reason, only=None):
    records = [st.mods[only]] if only else st.ordered()
    folder = root(st)
    blobs = folder / "objects"
    blobs.mkdir(parents=True, exist_ok=True)
    data = {"reason": reason, "time": time.time(), "single": only,
            "profile": st.active, "profiles": {k: asdict(v) for k, v in st.profiles.items()},
            "layout": st.layout, "opts": st.me3_opts, "mods": {}, "files": {}}
    for mod in records:
        src = st.staging(mod.uid)
        if not src.is_dir():
            raise FileNotFoundError(src)
        data["mods"][mod.uid] = asdict(mod)
        files = data["files"][mod.uid] = {}
        for file in src.rglob("*"):
            if file.is_symlink():
                raise ValueError(str(file))
            if not file.is_file():
                continue
            key = digest(file)
            dst = blobs / key
            if not dst.exists() or digest(dst) != key:
                with tempfile.TemporaryDirectory(dir=blobs) as tmp:
                    temp = Path(tmp) / "copy"
                    shutil.copyfile(file, temp)
                    if digest(temp) != key:
                        raise IOError(str(file))
                    os.replace(temp, dst)
            files[str(file.relative_to(src))] = [key, file.stat().st_mode & 0o777]
    path = folder / f"{time.time_ns()}.json"
    jsonio.save(path, data)
    return path


def compare(st, data):
    lines = []
    for uid, mod in data["mods"].items():
        now = st.mods.get(uid)
        lines.append(f'{mod["name"]}   {now.version if now else "—"} → {mod["version"] or "✓"}')
    if not data["single"]:
        lines += ["− " + m.name for m in st.ordered() if m.uid not in data["mods"]]
        lines += [st.active + " → " + data["profile"]]
        for uid in data["profiles"][data["profile"]]["order"]:
            lines.append(("● " if uid in data["profiles"][data["profile"]]["enabled"] else "○ ")
                         + data["mods"][uid]["name"])
    return lines


def restore(ctx, path):
    from .manager import ensure_closed
    ensure_closed(ctx)
    st = ctx.state
    data = json.loads(path.read_text())
    single = data["single"]
    if single and (data["mods"][single]["overlays"] or data["layout"] != st.layout):
        raise ValueError(_("Restaura una instantánea completa para recuperar este ajuste."))
    if st.mods:
        capture(st, _("Antes de restaurar"))
    base = paths.STAGING_DIR / st.safe_key
    base.parent.mkdir(parents=True, exist_ok=True)
    target = checked(base, single) if single else base
    with tempfile.TemporaryDirectory(dir=base.parent) as tmp:
        new = Path(tmp) / "new"
        new.mkdir()
        for uid, files in data["files"].items():
            if Path(uid).name != uid or uid in ("", ".", ".."):
                raise ValueError(uid)
            out = new if single else checked(new, uid)
            out.mkdir(exist_ok=True)
            for rel, (key, mode) in files.items():
                src = checked(root(st) / "objects", key)
                dest = checked(out, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
                if digest(dest) != key:
                    raise IOError(rel)
                dest.chmod(mode & 0o777)
        from copy import deepcopy
        candidate = deepcopy(st)
        mods = {u: ModRecord(**m) for u, m in data["mods"].items()}
        for m in mods.values():
            if m.archive and (not Path(m.archive).exists() or not Path(m.archive).is_relative_to(paths.DOWNLOADS_DIR)):
                m.archive = ""
        if single:
            candidate.add(mods[single], enable=False)
        else:
            candidate.mods = mods
            candidate.profiles = {k: Profile(**v) for k, v in data["profiles"].items()}
            candidate.active = data["profile"]
            candidate.me3_opts = data["opts"]
            candidate.layout = data["layout"]
            candidate._repair()
        candidate.dirty_deploy = True
        target.parent.mkdir(parents=True, exist_ok=True)
        old = target.with_name(target.name + ".previous-" + str(time.time_ns()))
        if target.exists():
            target.rename(old)
        try:
            new.rename(target)
            candidate.save()
        except Exception:
            if target.exists():
                target.rename(new)
            if old.exists():
                old.rename(target)
            raise
        st.__dict__.update(candidate.__dict__)
        shutil.rmtree(old, ignore_errors=True)


def discard(st, path):
    path.unlink()
    used = set()
    for item in root(st).glob("*.json"):
        for files in json.loads(item.read_text())["files"].values():
            used.update(v[0] for v in files.values())
    for obj in (root(st) / "objects").iterdir():
        if obj.is_file() and obj.name not in used:
            obj.unlink()


def save_link(game):
    man = jsonio.load(paths.DEPLOY_DIR / (game.safe_key + ".json"), {})
    if man.get("applied"):
        return man["applied"]
    if (paths.ME3_DIR / (game.safe_key + ".me3")).exists():
        return jsonio.load(paths.DATA_DIR / "versions" / game.safe_key / "me3.info", {})
    return {"profile": man.get("profile", ""), "mods": []}
