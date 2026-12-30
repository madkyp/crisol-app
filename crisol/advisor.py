"""Requisitos, conflictos declarados y pruebas con perfil temporal."""
import re
from pathlib import Path

from . import jsonio, paths
from .i18n import _
from .providers.base import CollectionMod


def file(ctx, name):
    return paths.DATA_DIR / "assistant" / ctx.game.safe_key / (name + ".json")


def rules(ctx):
    return jsonio.load(file(ctx, "rules"), [])


def issues(ctx, mods=None):
    mods = ctx.state.enabled_ordered() if mods is None else mods
    active = {m.uid: m.name for m in mods}
    warnings = [" ↔ ".join(active[u] for u in pair) for pair in rules(ctx) if set(pair) <= active.keys()]
    bepin = any("bepinex" in m.name.lower() for m in mods)
    melon = any("melonloader" in m.name.lower() for m in mods)
    if bepin and melon:
        warnings.append(_("Revisa si BepInEx y MelonLoader pueden coexistir."))
    for m in mods:
        for req in m.requirements:
            if re.search(r"incompatible|conflicts? with|do not use with", req.get("notes", ""), re.IGNORECASE):
                warnings.append(m.name + " · " + req["notes"])
    return warnings


def graph(st):
    ids = {m.mod_id: m.uid for m in st.ordered() if m.mod_id and m.provider == "nexus"}
    return {m.uid: [ids[r["mod_id"]] for r in m.requirements
                    if not r.get("external") and r.get("mod_id") in ids] for m in st.ordered()}


def tree(ctx):
    st = ctx.state
    edges = graph(st)
    lines = []
    def visit(uid, prefix, seen):
        m = st.mods[uid]
        lines.append(prefix + ("● " if st.is_enabled(uid) else "○ ") + m.name + (" ↻" if uid in seen else ""))
        if uid in seen or len(lines) > 2000:
            return
        for other in edges[uid]:
            visit(other, prefix + "    └ ", seen | {uid})
        for r in m.requirements:
            if r.get("external") or not any(st.mods[u].mod_id == r.get("mod_id") for u in edges[uid]):
                lines.append(prefix + "    └ ? " + r.get("name", "") + " " + r.get("notes", ""))
    for m in st.enabled_ordered():
        visit(m.uid, "", set())
    return lines


def resolve(ctx, nexus):
    from .manager import missing_requirements
    domain = ctx.state.nexus_domain
    seen, items, enable, manual = set(), [], [], []
    def visit(req):
        mid = req.get("mod_id")
        if not mid or req.get("external") or req.get("foreign") or req.get("notes"):
            manual.append(" · ".join(filter(None, [req.get("name"), req.get("notes"), req.get("url")])))
            return
        if mid in seen:
            return
        seen.add(mid)
        if len(seen) > 60:
            raise ValueError(_("Demasiados requisitos. Revisa el árbol."))
        installed = ctx.state.find("nexus", mid)
        info = installed or nexus.mod(domain, mid)
        for child in info.requirements:
            visit(child)
        if installed:
            if not ctx.state.is_enabled(installed.uid):
                enable.append(installed.uid)
            return
        choices = [f for f in nexus.files(domain, mid) if f.category == "MAIN"]
        if len(choices) != 1:
            manual.append(info.name + " · " + nexus.file_page(domain, mid))
            return
        f = choices[0]
        items.append(CollectionMod(mid, f.file_id, info.name, f.name, f.version, f.size, False))
    for reqs in missing_requirements(ctx).values():
        for r in reqs:
            visit(r)
    return items, enable, manual


def trial(ctx, action):
    from .manager import ensure_closed
    ensure_closed(ctx)
    st = ctx.state
    path = file(ctx, "trial")
    data = jsonio.load(path, {})
    if action == "begin":
        if data or len(st.profile.enabled) < 2:
            raise ValueError(_("Activa al menos dos mods y termina cualquier prueba anterior."))
        name = "Crisol · " + st.new_uid()
        data = dict(original=st.active, name=name, pool=list(st.profile.enabled), count=0)
        st.add_profile(name, st.active)
        st.switch(name)
    elif not data or data["original"] not in st.profiles or data["name"] not in st.profiles:
        raise ValueError(_("El perfil de prueba ha cambiado."))
    elif action == "end":
        st.switch(data["original"])
        st.delete_profile(data["name"])
        st.save()
        path.unlink()
        return
    else:
        if st.active != data["name"] or set(st.profile.enabled) != set(data["test"]) or st.dirty_deploy:
            raise ValueError(_("Aplica el grupo de prueba antes de indicar el resultado."))
        data["pool"] = [u for u in data["pool"] if (u in data["test"]) == (action == "fail")]
        data["count"] += 1
    pool = data["pool"]
    edges = graph(st)
    def closure(group):
        group = set(group)
        while True:
            more = {v for u in group for v in edges[u]} - group
            if not more:
                return group
            group.update(more)
    group = closure(pool[:max(1, len(pool)//2)])
    if set(pool) <= group and len(pool) > 1:
        group = min((closure([u]) for u in pool), key=len)
    data["done"] = len(pool) <= 1 or set(pool) <= group
    data["test"] = [u for u in st.profile.order if u in group]
    st.profile.enabled = data["test"]
    st.dirty_deploy = True
    jsonio.save(path, data)
    st.save()


def health(ctx):
    from .manager import missing_requirements
    if ctx.deployer.journal.path.exists() or issues(ctx) or missing_requirements(ctx):
        return "🔴"
    if ctx.state.dirty_deploy or ctx.game_updated() or any(m.update_available for m in ctx.state.mods.values()):
        return "🟡"
    return "🟢"


def log_report(ctx):
    g = ctx.game
    logs = [g.install_dir / p for p in ("BepInEx/LogOutput.log", "MelonLoader/Latest.log",
            "re2_framework_log.txt", "UE4SS.log", "Player.log")]
    logs += [Path.home() / f"steam-{g.source_id}.log"]
    logs += list(g.install_dir.glob("*/Binaries/Win64/ue4ss/UE4SS.log"))
    logs += list(g.install_dir.glob("*/Saved/Logs/*.log"))
    if g.prefix:
        user = g.prefix / "drive_c/users/steamuser/AppData"
        logs += list(user.glob("LocalLow/*/*/Player.log")) + list(user.glob("Local/*/Saved/Logs/*.log"))
    clues = []
    owners = {Path(dst).name.lower(): m.name for m in ctx.state.enabled_ordered()
              for src, dst in m.files if dst.lower().endswith((".dll", ".asi", ".pak"))}
    for path in logs[:40]:
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 512000))
            lines = stream.read().decode(errors="replace").splitlines()
        hits = [line[:400] for line in lines if re.search(r"exception|fatal|crash|failed|err:|error|missing", line, re.IGNORECASE)]
        if hits:
            clues.append(str(path))
            for line in hits[-10:]:
                names = {owners[s] for s in re.findall(r"[\w.-]+\.(?:dll|asi|pak)", line.lower()) if s in owners}
                clues.append((" / ".join(sorted(names)) + " → " if names else "") + line)
    return clues or [_("Sin errores reconocibles en los registros disponibles.")]
