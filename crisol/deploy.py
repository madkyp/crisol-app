"""Aplicar los mods al juego y quitarlos, de forma reversible.

- Se calcula el plan: ruta final → (mod, archivo de origen). Si dos mods traen el mismo archivo,
  gana el que va después en el orden.
- Antes de colocar un archivo que ya existe en el juego, el original se mueve a backups/.
- Todo lo colocado queda anotado en deploy/<juego>.json (tamaño, mtime, inodo y carpetas creadas).
- Quitar los mods borra exactamente lo anotado (si sigue siendo nuestro), devuelve los originales y
  borra las carpetas que se crearon y quedaron vacías.

Los archivos se colocan con reflink (copia instantánea en btrfs/xfs, no ocupa espacio y el juego no
puede tocar el staging); si no se puede, copia normal.
"""
from __future__ import annotations

import json
import errno
import fcntl
import logging
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import jsonio, paths
from .layouts import Layout
from .store import GameState
from .i18n import _
from .transaction import DeployError, Journal, checked, digest

log = logging.getLogger(__name__)
FICLONE = 0x40049409

Progress = Callable[[float, str], None]


@dataclass
class Conflict:
    target: str
    winner: str                 # uid
    losers: list[str]           # uids, en orden de carga
    internal: bool = False      # conflicto dentro de paquetes (.pak), no de archivos
    chosen: bool = False        # el ganador lo eligió el usuario (no el orden)


@dataclass
class Plan:
    files: dict[str, tuple[str, Path]] = field(default_factory=dict)     # destino → (uid, origen)
    generated: dict[str, bytes] = field(default_factory=dict)
    conflicts: list[Conflict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class Report:
    placed: int = 0
    backed_up: int = 0
    removed: int = 0
    restored: int = 0
    kept_changed: list[str] = field(default_factory=list)   # archivos que cambió otro (Steam, el juego)
    method: str = ""
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- utilidades de ruta

def ci_resolve(root: Path, rel: str) -> Path:
    """Ruta dentro de root respetando las mayúsculas de lo que ya existe (Wine no distingue)."""
    cur = root
    for part in rel.split("/"):
        nxt = cur / part
        if not nxt.exists() and cur.is_dir():
            low = part.lower()
            try:
                for e in list(os.scandir(cur)):
                    if e.name.lower() == low:
                        nxt = cur / e.name
                        break
            except OSError:
                pass
        cur = nxt
    return cur


def _safe_rel(rel: str) -> str:
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise DeployError(_('Ruta no permitida en un mod: {0}').format(rel))
    return "/".join(parts)


def _place(src: Path, dst: Path) -> str:
    """Coloca src en dst. Devuelve el método usado."""
    try:
        with open(src, "rb") as fs, open(dst, "wb") as fd:
            fcntl.ioctl(fd.fileno(), FICLONE, fs.fileno())
        shutil.copystat(src, dst)
        return "reflink"
    except OSError as e:
        dst.unlink(missing_ok=True)
        if e.errno not in (errno.EOPNOTSUPP, errno.EXDEV, errno.EINVAL, errno.ENOTTY):
            raise
    shutil.copy2(src, dst)
    return "copy"


def _stamp(p: Path) -> dict:
    st = p.stat()
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "ino": st.st_ino}


# ---------------------------------------------------------------- plan

def make_plan(state: GameState, layout: Layout, with_internal: bool = False) -> Plan:
    plan = Plan()
    owners: dict[str, list[str]] = {}
    sources: dict[tuple[str, str], Path] = {}
    mods = [m for m in state.enabled_ordered() if not m.overlays]   # los ajustes ya están dentro de otros mods
    for pos, m in enumerate(mods, start=1):
        stg = state.staging(m.uid)
        for src, dst in m.files:
            target = _safe_rel(layout.target(dst, pos))
            owners.setdefault(target.lower(), []).append(m.uid)
            plan.files[target.lower()] = (m.uid, stg / src)
            sources[(target.lower(), m.uid)] = stg / src
    # El ganador elegido a mano para un archivo manda sobre el orden (con ME3 el orden lo aplica ME3).
    chosen = {} if layout.external else {k: u for k, u in state.profile.overrides.items()
                                         if len(owners.get(k, ())) > 1 and u in owners[k]}
    for k, u in chosen.items():
        plan.files[k] = (u, sources[(k, u)])
    # Las claves en minúsculas evitan dos archivos «iguales para Wine»; se recupera la ruta real.
    real: dict[str, str] = {}
    for pos, m in enumerate(mods, start=1):
        for _u, dst in m.files:
            t = _safe_rel(layout.target(dst, pos))
            real[t.lower()] = t
    plan.files = {real[k]: v for k, v in plan.files.items()}
    for k, uids in owners.items():
        if len(uids) > 1:
            win = chosen.get(k, uids[-1])
            plan.conflicts.append(Conflict(real[k], win, [u for u in uids if u != win], chosen=k in chosen))
    folders = [f for m in mods for f in m.folders]
    plan.generated = layout.generated(folders, {f for m in state.mods.values() for f in m.folders})
    if with_internal and layout.supports_internal_conflicts:
        plan.conflicts += internal_conflicts(state, layout)
    plan.notes = layout.notes(list(plan.files))
    return plan


def internal_conflicts(state: GameState, layout: Layout) -> list[Conflict]:
    """Archivos repetidos dentro de los paquetes de distintos mods (p. ej. .pak de KCD2)."""
    owners: dict[str, list[str]] = {}
    for m in state.enabled_ordered():
        seen: set[str] = set()
        for src, _u in m.files:
            for entry in layout.internal_entries(state.staging(m.uid) / src):
                if entry not in seen:
                    seen.add(entry)
                    owners.setdefault(entry, []).append(m.uid)
    return [Conflict(e, u[-1], u[:-1], internal=True) for e, u in sorted(owners.items()) if len(u) > 1]


# ---------------------------------------------------------------- aplicar / quitar

class Deployer:
    def __init__(self, game_dir: Path, safe_key: str):
        self.root = game_dir
        self.manifest_path = paths.DEPLOY_DIR / f"{safe_key}.json"
        self.backup_root = paths.BACKUPS_DIR / safe_key

        self.journal = Journal(self)

    def manifest(self) -> dict:
        try:
            return json.loads(self.manifest_path.read_text())
        except FileNotFoundError:
            return {"files": {}, "dirs": []}

    def is_deployed(self) -> bool:
        return bool(self.manifest().get("files"))

    def inspect(self, plan=None, deep=False):
        man = self.manifest()
        old = man["files"]
        if not self.root.is_dir() or man.get("game_dir", str(self.root)) != str(self.root):
            raise DeployError(str(self.root))
        lines, errors = [], []
        sizes = {}
        def reserve(root, size):
            dev = root.stat().st_dev
            sizes.setdefault(dev, [root, 0])[1] += size

        reserve(paths.DATA_DIR, 1024 * 1024)
        targets = set(old)
        changed = set()
        for rel, info in old.items():
            dst = checked(self.root, rel)
            bk = checked(self.backup_root, rel)
            if info.get("backup"):
                if not bk.is_file() or (info.get("original") and digest(bk) != info["original"]):
                    errors.append(_("Respaldo ausente o dañado: {0}").format(bk))
                elif bk.stat().st_dev != self.root.stat().st_dev:
                    reserve(self.root, bk.stat().st_size)
            if not dst.exists():
                lines.append(_("Ausente: {0}").format(rel))
            elif not self.ours(dst, info):
                changed.add(rel)
                lines.append(_("Cambio externo: {0}").format(rel))
            if deep and not info.get("sha256"):
                lines.append(_("Sin huella previa: {0}").format(rel))
        incoming = set()
        if plan is not None:
            for name in [*plan.files, *plan.generated]:
                dst = ci_resolve(self.root, name)
                rel = str(dst.relative_to(self.root))
                checked(self.root, rel)
                if rel in incoming or dst.is_dir():
                    errors.append(_("Destino incompatible: {0}").format(rel))
                bk = checked(self.backup_root, rel)
                if bk.exists() and not old.get(rel, {}).get("backup"):
                    errors.append(_('Ya hay una copia de seguridad de {0}; no se sobrescribe. Revisa backups/ antes de seguir.').format(rel))
                incoming.add(rel)
                targets.add(rel)
                lines.append((_("Sustituir") if dst.exists() else _("Añadir")) + " · " + rel)
                if name in plan.files:
                    src = plan.files[name][1]
                    if not src.is_file():
                        errors.append(_("Ausente: {0}").format(src))
                        continue
                    reserve(self.root, src.stat().st_size)
                else:
                    reserve(self.root, len(plan.generated[name]))
                if dst.is_file() and dst.stat().st_dev != paths.DATA_DIR.stat().st_dev:
                    reserve(paths.DATA_DIR, dst.stat().st_size)
            lines.extend(_("Conflicto: {0}").format(c.target) for c in plan.conflicts)
        for rel in sorted(set(old) - incoming):
            dst = self.root / rel
            if rel not in changed:
                lines.append((_("Restaurar") if old[rel]["backup"] else _("Quitar")) + " · " + rel)
        for root, size in sizes.values():
            free = shutil.disk_usage(root).free
            msg = _("{0}: {1:.1f} MiB previstos, {2:.1f} MiB libres").format(root, size/2**20, free/2**20)
            lines.insert(0, msg)
            if free < size:
                errors.append(msg)
        return targets, lines, errors

    @staticmethod
    def ours(dst, info):
        return (dst.is_file() and not dst.is_symlink()
                and all(info[k] == v for k, v in _stamp(dst).items())
                and (not info.get("sha256") or digest(dst) == info["sha256"]))

    def deploy(self, state: GameState, layout: Layout, progress: Progress | None = None) -> Report:
        plan = make_plan(state, layout)
        targets, lines, errors = self.inspect(plan)
        if errors:
            raise DeployError("\n".join(errors))
        with self.journal.transaction(targets, [_("Aplicar mods"), state.active,
                                                 *(m.name for m in state.enabled_ordered()), *lines]):
            return self._deploy(state, plan, progress)

    def purge(self, progress=None):
        targets, lines, errors = self.inspect()
        if errors:
            raise DeployError("\n".join(errors))
        with self.journal.transaction(targets, [_("Restaurar"), *lines]):
            return self._purge(progress)

    def _deploy(self, state, plan, progress):
        resolved = {name: ci_resolve(self.root, name) for name in [*plan.files, *plan.generated]}
        report = self._purge(progress, replacing=True)
        from .vault import summary
        man = {"applied": summary(state), "game_dir": str(self.root), "profile": state.active, "time": time.time(), "files": {}, "dirs": []}
        methods: set[str] = set()
        items: list[tuple[str, str, Path | bytes]] = [(t, u, s) for t, (u, s) in plan.files.items()]
        items += [(t, "", data) for t, data in plan.generated.items()]
        for i, (target, uid, src) in enumerate(items):
            if progress and i % 25 == 0:
                progress(i / max(1, len(items)), target)
            dst = resolved[target]
            rel = dst.relative_to(self.root).as_posix()
            self._mkdirs(dst.parent, man)
            backup = False
            if dst.exists() or dst.is_symlink():
                if dst.is_dir():
                    raise DeployError(_('Un mod quiere poner un archivo donde el juego tiene una carpeta: {0}').format(rel))
                bk = self.backup_root / rel
                if bk.exists():
                    raise DeployError(_('Ya hay una copia de seguridad de {0}; no se sobrescribe. Revisa backups/ antes de seguir.').format(rel))
                bk.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(dst, bk)
                backup = True
                report.backed_up += 1
            if isinstance(src, bytes):
                dst.write_bytes(src)
                method = "generated"
            else:
                method = _place(src, dst)
                methods.add(method)
            man["files"][rel] = {"uid": uid, "backup": backup, "sha256": digest(dst),
                                 "original": digest(bk) if backup else None, **_stamp(dst)}
            report.placed += 1
        jsonio.save(self.manifest_path, man)
        report.method = ", ".join(sorted(methods))
        report.notes = plan.notes
        state.dirty_deploy = False
        state.save()
        if progress:
            progress(1.0, "")
        log.info("desplegados %d archivos en %s (%s)", report.placed, self.root, report.method)
        return report

    def _mkdirs(self, d: Path, man: dict) -> None:
        missing = []
        while not d.exists():
            missing.append(d)
            d = d.parent
        for m in reversed(missing):
            m.mkdir()
            man["dirs"].append(m.relative_to(self.root).as_posix())

    def _purge(self, progress: Progress | None = None, replacing=False) -> Report:
        """Deja el juego como estaba antes de Crisol."""
        report = Report()
        man = self.manifest()
        files: dict[str, dict] = man.get("files") or {}
        for i, (rel, info) in enumerate(sorted(files.items(), reverse=True)):
            if progress and i % 25 == 0:
                progress(i / max(1, len(files)), rel)
            dst = self.root / rel
            bk = self.backup_root / rel
            if info.get("backup") and not bk.is_file():
                raise DeployError(_("Respaldo ausente o dañado: {0}").format(bk))
            if self.ours(dst, info):
                dst.unlink()
                report.removed += 1
            elif dst.exists():
                # Lo ha cambiado otro (p. ej. «Verificar archivos» de Steam): se respeta y el
                # respaldo, ya inútil, se aparta en vez de borrarse.
                report.kept_changed.append(rel)
                if info.get("backup") and bk.exists():
                    old = bk.with_name(bk.name + f".crisol-old-{time.time_ns()}")
                    bk.rename(old)
                continue
            if info.get("backup") and bk.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(bk, dst)
                report.restored += 1
        for rel in sorted(man.get("dirs") or [], key=lambda r: r.count("/"), reverse=True):
            try:
                (self.root / rel).rmdir()
            except OSError:
                pass  # no está vacía (el juego ha guardado algo) o ya no existe
        # Limpia carpetas vacías de backups/ (incluida la del juego).
        if self.backup_root.exists():
            dirs = [d for d in self.backup_root.rglob("*") if d.is_dir()] + [self.backup_root]
            for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
                try:
                    d.rmdir()
                except OSError:
                    pass
        if not replacing:
            self.manifest_path.unlink(missing_ok=True)
        if report.kept_changed:
            log.warning("archivos cambiados por otro programa, se dejan: %s", report.kept_changed)
        return report


# ---------------------------------------------------------------- verificación

def fingerprint(root: Path, ignore: Callable[[str], bool] | None = None) -> dict[str, tuple]:
    """Huella de una carpeta: ruta → (tamaño, mtime, inodo) y carpetas → ("dir",)."""
    out: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        for d in dirnames:
            r = d if rel_dir == "." else f"{rel_dir}/{d}"
            if not (ignore and ignore(r)):
                out[r] = ("dir",)
        for f in filenames:
            r = f if rel_dir == "." else f"{rel_dir}/{f}"
            if ignore and ignore(r):
                continue
            st = os.lstat(Path(dirpath, f))
            out[r] = (st.st_size, st.st_mtime_ns, st.st_ino)
    return out


def diff(before: dict[str, tuple], after: dict[str, tuple]) -> dict[str, list[str]]:
    return {
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
    }
