"""Diagnóstico local y cambios optativos con copia del prefijo de Steam."""
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import loaders, manager, paths
from .i18n import _
from .layouts import _PROXY_DLLS


def proxies(ctx):
    return sorted({Path(name).stem.lower() for name in ctx.plan().files
                   if Path(name).name.lower() in _PROXY_DLLS})


def options(game):
    for root in paths.STEAM_ROOTS:
        for vdf in root.glob("userdata/*/config/localconfig.vdf"):
            text = vdf.read_text(errors="replace")
            match = re.search(r'"' + re.escape(game.source_id) + r'"\s*\{([^{}]*)', text)
            if match:
                opt = re.search(r'"LaunchOptions"\s+"((?:\\.|[^"\\])*)"', match[1], re.IGNORECASE)
                if opt:
                    yield opt[1]


def report(ctx):
    game = ctx.game
    lines = [str(game.prefix or _("Sin prefijo detectado"))]
    if game.prefix:
        p = game.prefix
        for f in [p.parent / "version", p.parent / "config_info", p / "version"]:
            if f.is_file():
                lines.append(f.name + " · " + " / ".join(f.read_text(errors="replace").splitlines()[:3]))
        sys = p / "drive_c/windows/system32"
        for lib in ["vcruntime140.dll", "msvcp140.dll", "mscoree.dll", "d3dcompiler_47.dll"]:
            lines.append(("✓ " if (sys/lib).is_file() else "? ") + lib)
        lines.append(_("La presencia de una DLL no confirma la versión del runtime."))
        overrides = proxies(ctx)
        for reg in ["user.reg", "system.reg"]:
            path = p / reg
            if path.exists():
                lines += [s for s in path.read_text(errors="replace").splitlines()
                          if any(s.lower().startswith(f'"{dll}"=') for dll in overrides)][:15]
    for name in ["BepInEx", "MelonLoader", "reframework", "UE4SS", "ue4ss/UE4SS.dll"]:
        found = (game.install_dir/name).exists() or any(game.install_dir.glob("*/Binaries/Win64/" + name))
        lines.append(("✓ " if found else "· ") + name)
    lines.append(("✓ " if loaders.me3_tool() else "· ") + "Mod Engine 3")
    if game.source == "steam":
        lines.extend("Steam · " + s for s in options(game))
    dlls = proxies(ctx)
    if dlls:
        lines.append(loaders.dll_override_hint(dlls, game.key))
    lines += ctx.plan().notes
    for m in ctx.state.enabled_ordered():
        for r in m.requirements:
            if re.search(r"\.net|visual c|vcredist|linux|proton|wine", str(r), re.IGNORECASE):
                lines.append(m.name + " · " + r.get("name", "") + " " + r.get("notes", ""))
    return lines


def backup_path(ctx):
    p = ctx.game.prefix
    if not p or not p.is_dir() or p.is_symlink() or p.name != "pfx" or p.parent.name != ctx.game.source_id:
        raise ValueError(_("No se reconoce el prefijo de Steam."))
    return p.with_name("crisol-before-" + str(time.time_ns()))


def change(ctx, verb):
    manager.ensure_closed(ctx)
    game = ctx.game
    if game.source != "steam" or not game.source_id.isdigit():
        raise ValueError(game.key)
    prefix = game.prefix
    backup = backup_path(ctx)
    if verb == "undo":
        copies = sorted(prefix.parent.glob("crisol-before-*"))
        if not copies or copies[-1].is_symlink() or not (copies[-1]/"drive_c").is_dir():
            raise ValueError(_("No hay copia del prefijo."))
        prefix.rename(backup)
        try:
            copies[-1].rename(prefix)
        except Exception:
            backup.rename(prefix)
            raise
        return str(backup)
    cmd = ["protontricks", game.source_id]
    if verb in ("vcrun2022", "dotnet48", "d3dcompiler_47"):
        commands = [cmd + [verb]]
    elif verb == "dll":
        commands = [["protontricks", "-c", shlex.join(["wine", "reg", "add", r"HKCU\Software\Wine\DllOverrides",
                           "/v", dll, "/d", "native,builtin", "/f"]), game.source_id] for dll in proxies(ctx)]
    else:
        raise ValueError(verb)
    if not commands or not shutil.which("protontricks"):
        raise ValueError(_("Comprueba protontricks y las DLL del perfil."))
    tmp = backup.with_name("." + backup.name)
    try:
        shutil.copytree(prefix, tmp, symlinks=True)
        tmp.rename(backup)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for args in commands:
        subprocess.run(args, check=True)
    return str(backup)
