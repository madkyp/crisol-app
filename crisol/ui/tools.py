"""Centro de herramientas por juego."""

import difflib
import json
import time
from dataclasses import asdict

from gi.repository import Adw, Gtk

from .. import advisor, jsonio, manager, proton, saves, vault
from ..i18n import _
from ..providers.base import ModInfo
from ..transaction import digest
from .util import human_size, load_remote, run_async


def confirm(parent, title, body, accept):
    d = Adw.AlertDialog(heading=title, body=body)
    d.add_response("no", _("Cancelar"))
    d.add_response("yes", _("Continuar"))
    d.connect("response", lambda dialog, response: response == "yes" and accept())
    d.present(parent)


def favorite(page, info):
    path = advisor.file(page.ctx, "favorites")
    data = jsonio.load(path, {})
    key = str(info.mod_id)
    if key in data:
        del data[key]
    else:
        data[key] = asdict(info)
    jsonio.save(path, data)
    return key in data


def gallery(parent, pics):
    pics = [(n, url) for n, url in pics if url]
    if not pics:
        return
    window = Gtk.Window(transient_for=parent, modal=True)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    bar = Gtk.Box(spacing=10)
    title = Gtk.Label(hexpand=True)
    box.append(bar)
    holder = Gtk.Box(vexpand=True)
    box.append(holder)
    index = 0

    def show(step):
        nonlocal index
        index = (index + step) % len(pics)
        name, url = pics[index]
        title.set_label(f"{index + 1}/{len(pics)} · {name}")
        if holder.get_first_child():
            holder.remove(holder.get_first_child())
        pic = Gtk.Picture(hexpand=True, vexpand=True, content_fit=Gtk.ContentFit.CONTAIN)
        holder.append(pic)
        load_remote(pic, url, 1920)

    for symbol, cb in [("←", lambda: show(-1)), ("→", lambda: show(1)), ("×", window.close)]:
        btn = Gtk.Button(label=symbol)
        btn.connect("clicked", lambda b, f=cb: f())
        bar.append(btn)
    bar.prepend(title)
    window.set_child(box)
    window.connect("close-request", lambda w: False)
    keys = Gtk.EventControllerKey()
    keys.connect(
        "key-pressed",
        lambda c, key, *a: {65307: window.close, 65361: lambda: show(-1), 65363: lambda: show(1)}.get(
            key, lambda: None
        )(),
    )
    window.add_controller(keys)
    show(0)
    window.fullscreen()
    window.present()


def compare_conflict(ctx, c):
    layout = ctx.layout
    lines, first = [], None
    for pos, m in enumerate([m for m in ctx.state.enabled_ordered() if not m.overlays], 1):
        if m.uid not in [c.winner, *c.losers]:
            continue
        for src, dst in m.files:
            if layout.target(dst, pos).lower() != c.target.lower():
                continue
            path = ctx.state.staging(m.uid) / src
            lines.append(
                ("✓ " if m.uid == c.winner else "○ ") + m.name + " · " + human_size(path.stat().st_size)
            )
            lines.append("SHA-256 " + digest(path))
            if path.stat().st_size < 200000:
                try:
                    text = path.read_text()
                except UnicodeDecodeError:
                    continue
                if "\0" not in text:
                    if first:
                        lines.extend(
                            list(
                                difflib.unified_diff(first[1], text.splitlines(), first[0], m.name, lineterm="")
                            )[:500]
                        )
                    else:
                        first = (m.name, text.splitlines())
    return lines


class Tools(Adw.Dialog):
    def __init__(self, page):
        super().__init__(title=_("Herramientas"), content_width=800, content_height=690)
        self.page, self.ctx, self.st = page, page.ctx, page.ctx.state
        tv = Adw.ToolbarView()
        header = Adw.HeaderBar()
        tv.add_top_bar(header)
        self.stack = Adw.ViewStack()
        header.set_title_widget(Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.NARROW))
        tv.set_content(self.stack)
        self.set_child(tv)
        self.pending = False
        for key, title, icon, fill in [
            ("mods", _("Mods"), "view-list-symbolic", self.mods),
            ("versions", _("Versiones"), "document-open-recent-symbolic", self.versions),
            ("trial", _("Diagnóstico"), "system-search-symbolic", self.trials),
            ("saves", _("Partidas"), "document-save-symbolic", self.save_profiles),
            ("linux", "Proton", "applications-system-symbolic", self.linux),
            ("stars", _("Favoritos"), "starred-symbolic", self.stars),
        ]:
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            box = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=12,
                margin_start=20,
                margin_end=20,
                margin_top=16,
                margin_bottom=20,
            )
            scroll.set_child(box)
            self.stack.add_titled_with_icon(scroll, key, title, icon)
            fill(box)

    def label(self, box, text, heading=False):
        box.append(
            Gtk.Label(
                label=text, xalign=0, wrap=True, selectable=True, css_classes=["title-3"] if heading else []
            )
        )

    def row(self, box, title, buttons):
        row = Gtk.Box(spacing=6)
        row.append(Gtk.Label(label=title, xalign=0, wrap=True, hexpand=True))
        for text, fn in buttons:
            b = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
            b.connect("clicked", lambda btn, cb=fn: cb())
            row.append(b)
        box.append(row)

    def work(self, fn, done=None):
        if self.pending:
            return
        self.pending = True
        self.set_can_close(False)
        self.stack.set_sensitive(False)
        task = self.page.win.taskbar.add(_("Herramientas"))

        def finish():
            self.pending = False
            self.set_can_close(True)
            self.stack.set_sensitive(True)
            task.done()

        def run():
            with manager.deployment_lock(self.ctx):
                return fn()

        def success(res):
            finish()
            if done:
                done(res)
            else:
                key = self.stack.get_visible_child_name()
                self.close()
                self.page.changed()
                new = Tools(self.page)
                new.stack.set_visible_child_name(key)
                new.present(self.page.win)

        def fail(exc):
            finish()
            self.page.win.error(_("Herramientas"), exc)

        run_async(run, success, fail)

    def report(self, title, fn):
        self.work(fn, lambda lines: self.page.report_dialog(title, lines))

    def mods(self, box):
        self.label(box, _("Dependencias"), True)
        self.row(
            box,
            _("● Activo   ○ Desactivado   ? Pendiente"),
            [
                (
                    _("Resolver"),
                    lambda: self.work(lambda: advisor.resolve(self.ctx, self.page.ctl.nexus), self.resolve),
                )
            ],
        )
        self.label(box, "\n".join(advisor.tree(self.ctx)) or "—")
        self.label(box, _("Incompatibilidades"), True)
        for msg in advisor.issues(self.ctx):
            self.label(box, "⚠ " + msg)
        mods = self.st.ordered()
        if len(mods) > 1:
            selectors = [Gtk.DropDown.new_from_strings([m.name for m in mods]) for i in range(2)]
            selectors[1].set_selected(1)
            for sel in selectors:
                box.append(sel)

            def add():
                pair = sorted(mods[s.get_selected()].uid for s in selectors)
                if pair[0] != pair[1] and pair not in advisor.rules(self.ctx):
                    self.work(
                        lambda: jsonio.save(advisor.file(self.ctx, "rules"), advisor.rules(self.ctx) + [pair])
                    )

            self.row(box, _("Pares que no deben activarse juntos"), [(_("Añadir"), add)])
        for pair in advisor.rules(self.ctx):
            names = [self.st.mods[u].name if u in self.st.mods else u for u in pair]
            self.row(
                box,
                " ↔ ".join(names),
                [
                    (
                        _("Quitar"),
                        lambda p=pair: self.work(
                            lambda: jsonio.save(
                                advisor.file(self.ctx, "rules"), [v for v in advisor.rules(self.ctx) if v != p]
                            )
                        ),
                    )
                ],
            )
        self.label(box, _("Almacenamiento"), True)
        for m in mods:
            self.label(box, f"{m.name} · {human_size(m.staged_size)} + {human_size(manager.archive_size(m))}")
        self.row(
            box,
            self.ctx.game.name,
            [(_("Calcular espacio"), lambda: self.report(_("Almacenamiento"), self.sizes))],
        )

    def sizes(self):
        staged, downloads = manager.disk_usage(self.ctx)
        return [
            f"{k} · {human_size(v)}"
            for k, v in [
                (_("Mods"), staged),
                (_("Descargas"), downloads),
                (_("Versiones"), manager.dir_size(vault.root(self.st))),
                (_("Partidas"), manager.dir_size(saves._dir(self.ctx.game))),
                (_("Originales"), manager.dir_size(self.ctx.deployer.backup_root)),
            ]
        ]

    def resolve(self, result):
        items, enable, manual = result
        lines = ["+ " + i.name for i in items] + ["✓ " + self.st.mods[u].name for u in enable]
        lines += ["? " + text for text in manual]

        def accept():
            for uid in enable:
                self.st.set_enabled(uid, True)
            self.close()
            self.page.changed()
            if items:
                self.page.win.install_collection(self.ctx.game, self.st.nexus_domain, _("Dependencias"), items)

        confirm(
            self, _("Instalar y activar requisitos"), "\n".join(lines) or _("Sin requisitos pendientes"), accept
        )

    def versions(self, box):
        self.row(
            box,
            _("Máquina del tiempo"),
            [(_("Guardar"), lambda: self.work(lambda: vault.capture(self.st, _("Manual"))))],
        )
        self.label(
            box, _("Las versiones conservan los archivos extraídos. Después de restaurar, pulsa Aplicar mods.")
        )
        previous = None
        for path in sorted(vault.root(self.st).glob("*.json"), reverse=True):
            data = jsonio.load(path, {})
            if not data:
                continue
            day = time.strftime("%d/%m/%Y", time.localtime(data["time"]))
            if day != previous:
                self.label(box, day, True)
                previous = day
            title = time.strftime("%H:%M", time.localtime(data["time"])) + " · " + data["reason"]
            if data["single"]:
                m = data["mods"][data["single"]]
                title += " · " + m["name"] + " " + m["version"]
            else:
                title += " · " + data["profile"]
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["timeline"])
            box.append(card)
            info = Gtk.Box(spacing=6)
            info.append(Gtk.Image(icon_name="document-open-recent-symbolic"))
            info.append(Gtk.Label(label=title, xalign=0, hexpand=True, wrap=True, css_classes=["heading"]))
            stable = Gtk.ToggleButton(label=_("Estable"), active=bool(data.get("stable")))

            def mark(btn, p=path):
                active = btn.get_active()

                def change():
                    obj = json.loads(p.read_text())
                    obj["stable"] = active
                    jsonio.save(p, obj)

                self.work(change, lambda result: None)

            stable.connect("toggled", mark)
            info.append(stable)
            card.append(info)
            size = sum(mod.get("staged_size", 0) for mod in data["mods"].values())
            self.row(
                card,
                _("{0} mods").format(len(data["mods"])) + " · " + human_size(size),
                [
                    (
                        _("Comparar"),
                        lambda p=path: self.page.report_dialog(
                            _("Versiones"), vault.compare(self.st, json.loads(p.read_text()))
                        ),
                    ),
                    (
                        _("Restaurar"),
                        lambda p=path, t=title: confirm(
                            self, _("Restaurar"), t, lambda: self.work(lambda: vault.restore(self.ctx, p))
                        ),
                    ),
                    (
                        _("Borrar"),
                        lambda p=path, t=title: confirm(
                            self,
                            _("Borrar definitivamente"),
                            t,
                            lambda: self.work(lambda: vault.discard(self.st, p)),
                        ),
                    ),
                ],
            )

    def save_profiles(self, box):
        def manage():
            from .game_page import GameSettingsDialog

            self.close()
            dialog = GameSettingsDialog(self.page)
            dialog.set_visible_page(dialog.save_page)
            dialog.present(self.page.win)

        self.row(box, _("Partidas y perfiles"), [(_("Copias de seguridad"), manage)])
        for save in saves.backups(self.ctx.game):
            link = save.get("configuration", {})
            profile = link.get("profile")
            if profile:
                actions = [
                    (
                        _("Comparar"),
                        lambda d=link: self.page.report_dialog(
                            _("Partidas"),
                            [
                                f"{name} · {v} → " + (self.st.mods[u].version if u in self.st.mods else "—")
                                for u, name, v in d["mods"]
                            ],
                        ),
                    )
                ]
                filename = link.get("version_file", "")
                if filename.endswith(".json") and filename[:-5].isdigit():
                    snap = vault.root(self.st) / filename
                    if snap.is_file():
                        actions.append(
                            (
                                _("Restaurar"),
                                lambda p=snap: confirm(
                                    self,
                                    _("Restaurar"),
                                    _("Solo se recuperarán los mods y perfiles. La partida no se modificará."),
                                    lambda: self.work(lambda: vault.restore(self.ctx, p)),
                                ),
                            )
                        )
                self.row(box, save["id"] + " · " + profile, actions)

    def trials(self, box):
        self.row(box, _("Diagnóstico"), [(_("Analizar"), lambda: (self.close(), self.page.review(True)))])
        self.row(
            box,
            _("Registros de errores"),
            [(_("Analizar"), lambda: self.report(_("Posibles causas"), lambda: advisor.log_report(self.ctx)))],
        )
        self.label(box, _("Aislar un mod problemático"), True)
        self.label(
            box,
            _(
                "Prueba un grupo cada vez. Aplica los cambios, abre el juego y ciérralo antes de responder. "
                "Usa una partida de prueba. Se supone un único fallo reproducible."
            ),
        )

        def step(action):
            self.work(lambda: advisor.trial(self.ctx, action))

        data = jsonio.load(advisor.file(self.ctx, "trial"), {})
        if not data:
            self.row(box, self.st.active, [(_("Empezar"), lambda: step("begin"))])
        else:
            self.label(box, _("Pruebas realizadas: {0}").format(data["count"]))
            self.label(
                box,
                _("Candidatos")
                + " · "
                + ", ".join(self.st.mods[u].name for u in data["pool"] if u in self.st.mods),
            )
            if not data["done"]:
                self.row(
                    box,
                    _("Resultado"),
                    [(_("Falla"), lambda: step("fail")), (_("Funciona"), lambda: step("ok"))],
                )
            self.row(box, data["original"], [(_("Volver al perfil original"), lambda: step("end"))])
            self.label(box, _("Vuelve a aplicar los mods después de cambiar de perfil."))

    def linux(self, box):
        self.row(
            box,
            "Steam · Wine · Proton",
            [(_("Analizar"), lambda: self.report("Proton", lambda: proton.report(self.ctx)))],
        )
        if self.ctx.game.source != "steam" or not self.ctx.game.prefix:
            return
        self.label(
            box,
            _("Instala solo los componentes que pida el mod. Cierra el juego y cualquier proceso del prefijo."),
        )
        for verb, name in [
            ("dll", _("Priorizar DLL del perfil")),
            ("dotnet48", ".NET Framework 4.8"),
            ("vcrun2022", "Visual C++ 2022"),
            ("d3dcompiler_47", "D3DCompiler 47"),
            ("undo", _("Restaurar el prefijo anterior")),
        ]:

            def change(v=verb, title=name):
                msg = (
                    _("Se sustituirá todo el prefijo, incluidas partidas y ajustes. Se conservará el actual.")
                    if v == "undo"
                    else _(
                        "Se copiará el prefijo completo y se ejecutará protontricks. Puede descargar componentes."
                    )
                )
                confirm(
                    self,
                    title,
                    msg,
                    lambda: self.work(
                        lambda: proton.change(self.ctx, v),
                        lambda path: self.page.report_dialog("Proton", [path]),
                    ),
                )

            self.row(box, name, [(_("Continuar"), change)])

    def stars(self, box):
        data = jsonio.load(advisor.file(self.ctx, "favorites"), {})
        mods = [ModInfo(**v) for v in data.values()]
        pics = [(m.name, m.picture or m.thumbnail) for m in mods] + [
            (m.name, m.thumbnail) for m in self.st.ordered()
        ]
        self.row(box, _("Galería"), [(_("Pantalla completa"), lambda: gallery(self.page.win, pics))])
        self.label(box, _("Marca la estrella en la ficha de Nexus para guardar un mod."))
        for m in mods:
            self.row(box, m.name, [(_("Abrir"), lambda info=m: (self.close(), self.page.open_mod(info)))])
