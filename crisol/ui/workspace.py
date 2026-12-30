"""Navegación, búsqueda y preferencias de presentación."""

from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from .. import advisor, jsonio, paths
from ..i18n import _


def button(icon, hint, fn):
    btn = Gtk.Button(icon_name=icon, tooltip_text=hint, css_classes=["flat"], valign=Gtk.Align.CENTER)
    btn.connect("clicked", lambda b: fn())
    return btn


def link(icon, label, fn):
    btn = Gtk.Button(css_classes=["flat"], tooltip_text=label)
    content = Gtk.Box(spacing=10)
    content.append(Gtk.Image(icon_name=icon))
    content.append(
        Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24)
    )
    btn.set_child(content)
    btn.connect("clicked", lambda b: fn())
    return btn


def theme(win):
    sm = Adw.StyleManager.get_default()
    sm.set_color_scheme(
        [Adw.ColorScheme.FORCE_DARK, Adw.ColorScheme.FORCE_LIGHT, Adw.ColorScheme.DEFAULT][win.ctl.cfg.theme]
    )
    if sm.get_dark():
        win.remove_css_class("day")
    else:
        win.add_css_class("day")


def status(ctx):
    state = advisor.health(ctx)
    if state == "🔴":
        return "dialog-warning-symbolic", _("Revisar requisitos o conflictos"), "error"
    if state == "🟡":
        return "dialog-information-symbolic", _("Cambios o actualizaciones pendientes"), "warning"
    return "emblem-ok-symbolic", _("Sin avisos"), "success"


class Shell:
    def __init__(self, win, content):
        self.win, self.cfg = win, win.ctl.cfg
        self.view = Adw.OverlaySplitView(
            content=content,
            min_sidebar_width=190,
            max_sidebar_width=220,
            sidebar_width_fraction=0.19,
            show_sidebar=self.cfg.sidebar,
        )
        tv = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False)
        header.set_title_widget(Gtk.Label(label="Crisol", css_classes=["title-2"]))
        header.pack_start(button("sidebar-show-symbolic", _("Ocultar panel"), self.toggle))
        tv.add_top_bar(header)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        tv.set_content(scroll)
        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            margin_start=10,
            margin_end=10,
            margin_top=12,
            margin_bottom=12,
        )
        scroll.set_child(body)
        for icon, title, action in [
            ("go-home-symbolic", _("Inicio"), lambda: self.filter("home")),
            ("view-grid-symbolic", _("Biblioteca"), lambda: self.filter("all")),
            ("starred-symbolic", _("Favoritos"), lambda: self.filter("stars")),
            ("folder-download-symbolic", _("Descargas"), lambda: win.taskbar.center(win)),
            ("view-refresh-symbolic", _("Actualizaciones"), lambda: self.filter("updates")),
            ("document-open-recent-symbolic", _("Actividad"), self.activity),
        ]:
            item=link(icon,title,action)
            if icon=="folder-download-symbolic":
                win.taskbar.counter=Gtk.Label(css_classes=["chip","accent"],visible=False)
                item.get_child().append(win.taskbar.counter)
            body.append(item)
        body.append(Gtk.Separator(margin_top=10, margin_bottom=8))
        body.append(
            Gtk.Label(
                label=_("Recientes"), xalign=0, margin_start=12, css_classes=["caption-heading", "dim-label"]
            )
        )
        self.recent = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, spacing=3)
        body.append(self.recent)
        body.append(link("preferences-system-symbolic", _("Preferencias"), win.show_prefs))
        body.append(link("avatar-default-symbolic", _("Cuenta Nexus"), win.show_prefs))
        self.view.set_sidebar(tv)
        self.view.set_enable_show_gesture(True)
        self.view.set_collapsed(self.cfg.window_width < 1120)
        if self.view.get_collapsed():
            self.view.set_show_sidebar(False)

        def resize():
            if not win.get_visible():
                return False
            narrow = 0 < win.get_width() < 1120
            if narrow != self.view.get_collapsed():
                self.view.set_collapsed(narrow)
                self.view.set_show_sidebar(False if narrow else self.cfg.sidebar)
            return True

        win.connect("map", lambda w: GLib.timeout_add(300, resize))
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key)
        win.add_controller(keys)
        theme(win)
        Adw.StyleManager.get_default().connect("notify::dark", lambda *a: theme(win))

    def toggle(self):
        self.view.set_show_sidebar(not self.view.get_show_sidebar())
        if not self.view.get_collapsed():
            self.cfg.sidebar = self.view.get_show_sidebar()
            self.cfg.save()

    def hide(self):
        if self.view.get_collapsed():
            self.view.set_show_sidebar(False)

    def filter(self, mode):
        self.hide()
        lib = self.win.library

        def go():
            self.win.nav.pop_to_page(lib)
            lib.search.set_text("")
            lib.source.set_selected(0)
            lib.mode = mode
            lib.populate()

        self.win.leave(go)

    def populate(self):
        while self.recent.get_first_child():
            self.recent.remove(self.recent.get_first_child())
        games = {g.key: g for g in self.win.ctl.games}
        for key in self.cfg.recent[:6]:
            if key in games:
                g = games[key]
                self.recent.append(
                    link("applications-games-symbolic", g.name, lambda game=g: self.win.open_game(game))
                )

    def activity(self):
        import time

        rows = []
        for game in self.win.ctl.games:
            for path in (paths.DATA_DIR / "history" / game.safe_key).glob("*.json"):
                if path.stem.isdigit():
                    event = jsonio.load(path, []) or ["—"]
                    rows.append((int(path.stem), game.name, event[0]))
        text = [
            time.strftime("%d/%m %H:%M", time.localtime(t / 1e9)) + "   " + name + " · " + action
            for t, name, action in sorted(rows, reverse=True)[:50]
        ]
        d = Adw.AlertDialog(heading=_("Actividad"))
        sc = Gtk.ScrolledWindow(min_content_height=300, min_content_width=340)
        sc.set_child(
            Gtk.Label(
                label="\n\n".join(text) or _("Sin operaciones"), wrap=True, xalign=0, valign=Gtk.Align.START
            )
        )
        d.set_extra_child(sc)
        d.add_response("close", _("Cerrar"))
        d.present(self.win)

    def shortcuts(self):
        items = [
            ("Ctrl + K", _("Juegos y mods · Ctrl+K").split(" · ")[0]),
            ("Ctrl + F", _("Filtrar instalados…")),
            ("Ctrl + I", _("Importar archivo…")),
            ("Ctrl + Enter", _("Aplicar cambios")),
            ("Ctrl + Z", _("Deshacer · Ctrl+Z").split(" · ")[0]),
            ("Ctrl + Y", _("Rehacer · Ctrl+Y").split(" · ")[0]),
            ("Ctrl + A", _("Seleccionar todo")),
            ("Ctrl + D", _("Descargas")),
            ("F5", _("Actualizar")),
            ("Esc", _("Volver")),
        ]
        d = Adw.AlertDialog(heading=_("Atajos de teclado"))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for key, title in items:
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Label(label=title, xalign=0, hexpand=True))
            row.append(Gtk.Label(label=key, css_classes=["heading"]))
            box.append(row)
        d.set_extra_child(box)
        d.add_response("ok", _("Cerrar"))
        d.present(self.win)

    def key(self, controller, key, code, mods):
        win = self.win
        if win.get_visible_dialog() or not win.get_sensitive():
            return False
        page = win.current_game_page()
        if key == Gdk.KEY_Escape:
            if self.view.get_collapsed() and self.view.get_show_sidebar():
                self.hide()
            elif page and page.list.get_selected_rows():
                page.list.unselect_all()
            elif page:
                win.leave(win.nav.pop)
            else:
                return False
            return True
        if key == Gdk.KEY_F5:
            if page:
                if page.stack.get_visible_child_name() == "search":
                    page.search(True)
                else:
                    page.check_updates()
            else:
                win.rescan()
            return True
        if not mods & Gdk.ModifierType.CONTROL_MASK or mods & Gdk.ModifierType.ALT_MASK:
            return False
        key = Gdk.keyval_to_lower(key)
        if key == Gdk.KEY_d:
            win.taskbar.center(win)
        elif key == Gdk.KEY_k:

            def focus():
                win.nav.pop_to_page(win.library)
                self.hide()
                win.library.search.set_text("")
                win.library.mode = "all"
                win.library.source.set_selected(0)
                win.library.populate()
                win.library.search.grab_focus()

            win.leave(focus)
        elif key == Gdk.KEY_f:
            if page:
                page.stack.set_visible_child_name("installed")
                page.filter_entry.grab_focus()
            else:
                win.library.search.grab_focus()
        elif not page:
            return False
        elif key == Gdk.KEY_i:
            page.import_file()
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and page.apply_btn.get_sensitive():
            page.apply()
        elif isinstance(win.get_focus(), Gtk.Editable) or isinstance(win.get_focus(), Gtk.TextView):
            return False
        elif key in (Gdk.KEY_y, Gdk.KEY_z):
            page.undo_edit(key == Gdk.KEY_y)
        elif key == Gdk.KEY_a and page.stack.get_visible_child_name() == "installed":
            page.list.select_all()
        else:
            return False
        return True


def welcome(win):
    cfg = win.ctl.cfg
    if cfg.welcomed:
        return
    cfg.welcomed = True
    cfg.save()
    games = win.ctl.games
    body = [_("{0} juegos detectados").format(len(games))]
    body.extend(f"{src} · {sum(g.source == src.lower() for g in games)}" for src in ("Steam", "Umbral"))
    body.append(_("Nexus conectado") if win.ctl.account else _("Puedes conectar Nexus desde Preferencias."))
    body.append(_("Descargas") + " · " + str(paths.DOWNLOADS_DIR))
    d = Adw.AlertDialog(heading=_("Bienvenido a Crisol"), body="\n".join(body))
    d.add_response("later", _("Ahora no"))
    d.add_response("settings", _("Configurar"))
    d.set_response_appearance("settings", Adw.ResponseAppearance.SUGGESTED)
    d.connect("response", lambda dialog, r: win.show_prefs() if r == "settings" else None)
    d.present(win)
