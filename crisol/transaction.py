"""Instantáneas locales y diario de recuperación por juego. Requiere game_lock."""
import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import jsonio, paths
from .i18n import _


class DeployError(Exception):
    pass


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def clone(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def checked(root, rel):
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise DeployError(_("Ruta no permitida en un mod: {0}").format(rel))
    for part in p.parts:
        root = root / part
        if root.is_symlink():
            raise DeployError(_("Enlace simbólico: {0}").format(root))
    return root


class Journal:
    def __init__(self, deployer):
        self.d = deployer
        self.path = deployer.manifest_path.with_suffix(".pending")
        self.history = paths.DATA_DIR / "history" / self.path.stem

    def roots(self, token):
        if uuid.UUID(token).hex != token:
            raise DeployError(token)
        name = ".crisol-" + token
        return [(self.d.root, self.d.root / name),
                (self.d.backup_root, paths.BACKUPS_DIR / name)]

    def cleanup(self, data):
        for _root, temp in self.roots(data["id"]):
            shutil.rmtree(temp, ignore_errors=True)

    def recover(self):
        if not self.path.exists():
            return False
        data = json.loads(self.path.read_text())
        if data["root"] != str(self.d.root) or not self.d.root.is_dir():
            raise DeployError(data["root"])
        if data["phase"] == "active":
            for (root, temp), entries in zip(self.roots(data["id"]), data["entries"], strict=True):
                for rel, existed in entries.items():
                    dst = checked(root, rel)
                    if existed:
                        src = checked(temp, rel)
                        if dst.exists() and dst.samefile(src):
                            continue
                        staging = temp / (".restore-" + uuid.uuid4().hex)
                        clone(src, staging)
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(staging, dst)
                        # En discos sin enlaces duros la copia recuperada tiene otro inodo.
                        info = (data["old"] or {}).get("files", {}).get(rel)
                        if root == self.d.root and info and data.get("owned", {}).get(rel):
                            info["ino"] = dst.stat().st_ino
                    else:
                        dst.unlink(missing_ok=True)
            for rel in sorted(data["dirs"], key=len, reverse=True):
                try:
                    checked(self.d.root, rel).rmdir()
                except OSError:
                    pass
            if data["old"] is None:
                self.d.manifest_path.unlink(missing_ok=True)
            else:
                jsonio.save(self.d.manifest_path, data["old"])
        self.path.unlink()
        self.cleanup(data)
        return True

    def record(self, lines):
        try:
            jsonio.save(self.history / f"{time.time_ns()}.json", lines)
            for old in sorted(self.history.glob("*.json"))[:-50]:
                old.unlink()
        except OSError:
            logging.exception("historial")

    def read(self):
        rows = []
        for p in sorted(self.history.glob("*.json"), reverse=True):
            rows.append(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(p.stem)/1e9)))
            rows.extend(json.loads(p.read_text()))
            rows.append("")
        return "\n".join(rows) or _("Sin operaciones")

    @contextmanager
    def transaction(self, targets, lines):
        d = self.d
        if self.path.exists():
            raise DeployError(_("Recuperación pendiente"))
        old = d.manifest() if d.manifest_path.exists() else None
        data = dict(id=uuid.uuid4().hex, root=str(d.root), old=old,
                    entries=[], dirs=[], phase="preparing")
        dirs = set()
        for root, _temp in self.roots(data["id"]):
            entries = {}
            for rel in targets:
                p = checked(root, rel)
                if p.exists() and not p.is_file():
                    raise DeployError(str(p))
                entries[rel] = p.exists()
                if root == d.root:
                    parent = p.parent
                    while parent != root and not parent.exists():
                        dirs.add(str(parent.relative_to(root)))
                        parent = parent.parent
            data["entries"].append(entries)
        data["dirs"] = sorted(dirs)
        data["owned"] = {rel: (d.root / rel).is_file() and (d.root / rel).stat().st_ino == info["ino"]
                         for rel, info in (old or {}).get("files", {}).items()}
        jsonio.save(self.path, data)
        try:
            for (root, temp), entries in zip(self.roots(data["id"]), data["entries"], strict=True):
                for rel, existed in entries.items():
                    if existed:
                        clone(root / rel, temp / rel)
            data["phase"] = "active"
            jsonio.save(self.path, data)
            yield
            self.path.unlink()
        except Exception:
            self.recover()
            self.record([_("Operación revertida"), *lines])
            raise
        self.cleanup(data)
        self.record(lines)
