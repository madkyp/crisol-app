"""Ventana principal: biblioteca → detalle del juego, barra de tareas y avisos."""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from .. import jsonio, APP_NAME, manager, notify, advisor, paths
from ..controller import Controller
from ..games import Game
from ..layouts import NotNeeded
from ..providers.base import ProviderError
from ..providers.nexus import parse_nxm
from . import workspace, tools
from .util import local_texture, placeholder, run_async
from ..i18n import _

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- tareas en curso

class Task:
    def __init__(self, bar: "TaskBar", title: str, cancellable: bool = False):
        self.bar = bar
        self.cancel = threading.Event()
        self.cancel.paused = threading.Event()
        self.transfer = False
        self.row = Gtk.Box(spacing=12)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        top = Gtk.Box(spacing=8)
        self.title = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.title.add_css_class("heading")
        self.msg = Gtk.Label(xalign=1, max_width_chars=42,ellipsize=Pango.EllipsizeMode.END, css_classes=["dim-label", "caption"])
        top.append(self.title)
        top.append(self.msg)
        self.progress = Gtk.ProgressBar()
        col.append(top)
        col.append(self.progress)
        self.row.append(col)
        if cancellable:
            b = Gtk.Button(icon_name="process-stop-symbolic", tooltip_text=_('Cancelar'), valign=Gtk.Align.CENTER,
                           css_classes=["flat", "circular"])
            b.connect("clicked", lambda *_u: (self.cancel.set(), self.bar.pump()))
            self.row.append(b)
        self._pulse = GLib.timeout_add(120, self._do_pulse)
        self._known = False

    def _do_pulse(self):
        if not self._known:
            self.progress.pulse()
        return True

    def update(self, frac: float, msg: str = "") -> None:
        """Seguro desde cualquier hilo."""
        def set_():
            self._known = True
            self.progress.set_fraction(max(0.0, min(1.0, frac)))
            if msg:
                self.msg.set_label(msg)
            return False
        GLib.idle_add(set_)

    def done(self) -> None:
        GLib.source_remove(self._pulse)
        self.bar.remove(self)


class TaskBar(Gtk.Revealer):
    def __init__(self):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["taskbar"])
        self.set_child(self.box)
        self.tasks: list[Task] = []
        self.pending = []
        self.active = None
        self.history = paths.STATE_DIR/"downloads.json"
        self.paused=False

    def record(self, name, status):
        entries=jsonio.load(self.history,[])
        entries.insert(0,[time.strftime("%d/%m %H:%M"),name,status])
        try:
            jsonio.save(self.history,entries[:50])
        except OSError:
            log.warning("historial de descargas")

    def pause_all(self):
        self.paused=not self.paused
        for t in self.tasks:
            if t.transfer:
                if self.paused:
                    t.cancel.paused.set()
                else:
                    t.cancel.paused.clear()
        self.pump()

    def enqueue(self, task, work, done, fail):
        task.transfer = True
        if self.paused:
            task.cancel.paused.set()
        self.pending.append((task, work, done, fail))
        self.pump()

    def pump(self):
        if self.active:
            return
        for item in list(self.pending):
            task, work, done, fail = item
            if task.cancel.is_set():
                self.pending.remove(item)
                fail(manager.DownloadError(_("Cancelar")))
                return self.pump()
            if task.cancel.paused.is_set():
                continue
            self.active = task
            self.pending.remove(item)
            def finish(cb, value):
                self.active = None
                try:
                    cb(value)
                finally:
                    self.pump()
            run_async(work, lambda v, cb=done: finish(cb, v), lambda e, cb=fail: finish(cb, e))
            break

    def center(self, win):
        d = Adw.Dialog(title=_("Descargas"), content_width=620, content_height=440)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        scroll = Gtk.ScrolledWindow()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16,
                      margin_top=16, margin_bottom=16)
        scroll.set_child(box)
        tv.set_content(scroll)
        d.set_child(tv)

        def refresh():
            while box.get_first_child():
                box.remove(box.get_first_child())
            tasks = ([self.active] if self.active else []) + [i[0] for i in self.pending]
            tasks += [t for t in self.tasks if t not in tasks]
            def row(title, actions):
                line = Gtk.Box(spacing=6)
                line.append(Gtk.Label(label=title, xalign=0, wrap=True, hexpand=True))
                for label, fn in actions:
                    names = {_("Reanudar"):"media-playback-start-symbolic", _("Pausar"):"media-playback-pause-symbolic",
                             "↑":"go-up-symbolic", "×":"process-stop-symbolic"}
                    btn = Gtk.Button(icon_name=names[label],tooltip_text={"↑":_("Priorizar"),"×":_("Cancelar")}.get(label,label))
                    btn.connect("clicked", lambda b, f=fn: (f(), self.pump(), refresh()))
                    line.append(btn)
                box.append(line)
            if any(t.transfer for t in tasks) or self.paused:
                toggle=Gtk.Button(label=_("Reanudar todo") if self.paused else _("Pausar todo"),halign=Gtk.Align.END)
                toggle.connect("clicked",lambda b:(self.pause_all(),refresh()))
                box.append(toggle)
            if not tasks:
                row(_("Sin descargas activas"), [])
            for t in tasks:
                actions = []
                if t.transfer:
                    event = t.cancel.paused
                    actions.append((_("Reanudar") if event.is_set() else _("Pausar"),
                                    event.clear if event.is_set() else event.set))
                    if t != self.active:
                        def first(task=t):
                            self.pending.sort(key=lambda i: i[0] != task)
                        actions.append(("↑", first))
                    actions.append(("×", t.cancel.set))
                row(t.title.get_text(), actions)
                if t is self.active:
                    box.append(Gtk.ProgressBar(fraction=t.progress.get_fraction(), show_text=True))
                if t.msg.get_text():
                    box.append(Gtk.Label(label=t.msg.get_text(),xalign=0,wrap=True,css_classes=["caption","dim-label"]))
            q = win._queue
            if q:
                for i in range(q["index"] + 1, len(q["items"])):
                    def move(index=i):
                        if win._queue is q and index > q["index"]:
                            q["items"].insert(q["index"]+1, q["items"].pop(index))
                    row(q["items"][i].name, [("↑", move)])
            entries=jsonio.load(self.history,[])
            if entries:
                box.append(Gtk.Label(label=_("Historial"),xalign=0,css_classes=["title-3"],margin_top=14))
                for stamp,name,status in entries:
                    row(stamp + "   " + name + " · " + status,[])
            return True
        refresh()
        timer = GLib.timeout_add(2000, refresh)
        d.connect("closed", lambda obj: GLib.source_remove(timer))
        d.present(win)

    def add(self, title: str, cancellable: bool = False) -> Task:
        t = Task(self, title, cancellable)
        self.tasks.append(t)
        self.update_count()
        self.box.append(t.row)
        t.row.set_visible(len(self.tasks)<=2)
        self.set_reveal_child(True)
        return t

    def update_count(self):
        if hasattr(self,"counter"):
            self.counter.set_label(str(len(self.tasks)))
            self.counter.set_visible(bool(self.tasks))

    def remove(self, t: Task) -> None:
        if t in self.tasks:
            self.tasks.remove(t)
            self.box.remove(t.row)
        self.update_count()
        for task in self.tasks[:2]:
            task.row.set_visible(True)
        self.set_reveal_child(bool(self.tasks))


# ---------------------------------------------------------------- tarjeta de juego

class GameCard(Gtk.Box):
    WIDTH, HEIGHT = 190, 285

    def __init__(self, ctl: Controller, game: Game):
        compact = ctl.cfg.cover_size == 3
        self.WIDTH = [146, 184, 222, 42][ctl.cfg.cover_size]
        self.HEIGHT = self.WIDTH*3//2
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL if compact else Gtk.Orientation.VERTICAL,
                         css_classes=["game-card"], hexpand=compact, halign=Gtk.Align.FILL if compact else Gtk.Align.START,
                         width_request=self.WIDTH)
        self.game = game
        frame = Gtk.Stack(width_request=self.WIDTH, height_request=self.HEIGHT, css_classes=["cover"],
                          overflow=Gtk.Overflow.HIDDEN, transition_type=Gtk.StackTransitionType.CROSSFADE,
                          transition_duration=180)
        frame.add_named(Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=24,height_request=24),"loading")
        self.append(frame)
        def load():
            if not self.get_parent():
                return False
            tex = (local_texture(game.cover, self.WIDTH, self.HEIGHT, smart=True)
                   or local_texture(game.hero, self.WIDTH, self.HEIGHT, smart=True))
            frame.add_named(Gtk.Picture(paintable=tex, content_fit=Gtk.ContentFit.COVER) if tex else placeholder(size=32),"image")
            frame.set_visible_child_name("image")
            return False
        GLib.idle_add(load, priority=GLib.PRIORITY_LOW)
        st = manager.context(game).state
        n = len(st.mods)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12, margin_end=12,
                       margin_top=10, margin_bottom=12)
        name = Gtk.Label(label=game.name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1, hexpand=True,
                         css_classes=["card-name"], tooltip_text=game.name)
        name.set_wrap(True)
        name.set_lines(2)
        top = Gtk.Box(spacing=3)
        top.append(name)
        def favorite(btn):
            if game.key in ctl.cfg.favorites:
                ctl.cfg.favorites.remove(game.key)
            else:
                ctl.cfg.favorites.append(game.key)
            ctl.cfg.save()
            btn.set_icon_name("starred-symbolic" if game.key in ctl.cfg.favorites else "non-starred-symbolic")
            self.get_root().refresh_library()
        star = Gtk.Button(icon_name="starred-symbolic" if game.key in ctl.cfg.favorites else "non-starred-symbolic",
                          tooltip_text=_("Favoritos"), css_classes=["flat","circular"])
        star.connect("clicked",favorite)
        top.append(star)
        info.append(top)
        meta = Gtk.Box(spacing=5)
        icon, hint, style = workspace.status(manager.context(game))
        meta.append(Gtk.Image(icon_name=icon, tooltip_text=hint, css_classes=[style]))
        text = ("Steam" if game.source=="steam" else "Umbral") + (f" · {len(st.profile.enabled)}/{n}" if n else "")
        if compact:
            text += "   ·   " + hint
        meta.append(Gtk.Label(label=text, xalign=0, css_classes=["caption"], ellipsize=Pango.EllipsizeMode.END,
                              max_width_chars=1, hexpand=True))
        info.append(meta)
        info.set_hexpand(True)
        info.set_size_request(-1 if compact else self.WIDTH-24,-1)
        self.append(info)


# ---------------------------------------------------------------- biblioteca

class LibraryPage(Adw.NavigationPage):
    def __init__(self, win: "MainWindow"):
        super().__init__(title=APP_NAME, tag="library")
        self.win = win
        self.ctl = win.ctl
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        self.shown = []
        self.add_css_class("crisol-page")
        self.mode = "home"
        hb.pack_end(workspace.button("folder-download-symbolic",_("Descargas"),lambda:win.taskbar.center(win)))
        hb.pack_start(workspace.button("sidebar-show-symbolic", _("Navegación"), lambda: win.shell.toggle()))
        self.search = Gtk.SearchEntry(placeholder_text=_("Juegos y mods · Ctrl+K"), width_chars=28)
        self.search.connect("search-changed", lambda *_u: self.refilter())
        hb.set_title_widget(self.search)
        menu = Gio.Menu()
        menu.append(_("Atajos de teclado"),"win.shortcuts")
        menu.append(_('Preferencias'), "win.prefs")
        menu.append(_('Volver a buscar juegos'), "win.rescan")
        menu.append(_('Acerca de {0}').format(APP_NAME), "win.about")
        hb.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text=_('Menú')))
        tv.add_top_bar(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=32, margin_end=32,
                       margin_top=20, margin_bottom=24)
        head = Gtk.Box(spacing=12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.heading = Gtk.Label(label=_("Biblioteca"), xalign=0, css_classes=["library-title"])
        titles.append(self.heading)
        self.sub = Gtk.Label(label=_('Buscando juegos…'), xalign=0, css_classes=["library-sub"])
        titles.append(self.sub)
        head.append(titles)
        self.source = Gtk.DropDown.new_from_strings([_('Todos'), "Steam", "Umbral"])
        self.source.set_valign(Gtk.Align.CENTER)
        self.source.connect("notify::selected", lambda *_u: self.refilter())
        head.append(self.source)
        self.show_all = Gtk.ToggleButton(label=_('Mostrar todos'), valign=Gtk.Align.CENTER,
                                         active=self.ctl.cfg.show_all_games,
                                         tooltip_text=_('Mostrar también los juegos que no tienen mods en Nexus Mods'))
        self.show_all.connect("toggled", self._toggle_all)
        head.append(self.show_all)
        body.append(head)
        self.overview = Adw.WrapBox(child_spacing=6,line_spacing=6)
        self.counts = []
        for mode in ("all","updates","issues","stars"):
            btn = Gtk.ToggleButton(css_classes=["flat"])
            btn.connect("clicked",lambda b,m=mode: self.win.shell.filter(m))
            self.overview.append(btn)
            self.counts.append(btn)
        self.overview.append(Gtk.Box(hexpand=True))
        self.sorter = Gtk.DropDown.new_from_strings([_("Nombre"),_("Recientes"),_("Actividad"),_("Mods"),_("Actualizaciones")])
        self.scale = Gtk.DropDown.new_from_strings([_("Pequeñas"),_("Medianas"),_("Grandes"),_("Lista")])
        for widget, attr, tip in [(self.sorter,"library_sort",_("Ordenar")), (self.scale,"cover_size",_("Portadas"))]:
            widget.set_selected(getattr(self.ctl.cfg,attr))
            widget.set_tooltip_text(tip)
            widget.connect("notify::selected",lambda w,p,a=attr: self.option(a,w.get_selected()))
            self.overview.append(widget)
        body.append(self.overview)
        self.no_results = Gtk.Label(label=_("Sin resultados. Revisa los filtros."),visible=False,margin_top=24)
        body.append(self.no_results)

        self.mod_favorites=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        body.append(self.mod_favorites)
        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False, column_spacing=18,
                                row_spacing=18, valign=Gtk.Align.START, max_children_per_line=12,
                                css_classes=["game-grid"], activate_on_single_click=True)
        self.grid.set_filter_func(self._filter)
        self.grid.connect("child-activated", lambda _g, child: self.win.open_game(child.get_child().game))
        self.search.connect("activate",self.open_match)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        self.stack.add_named(Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                         width_request=48, height_request=48), "loading")
        self.stack.add_named(self.grid, "grid")
        self.empty = Adw.StatusPage(icon_name="applications-games-symbolic", title=_('No hay juegos compatibles'),
                                    description=_('No se ha encontrado ningún juego de Steam o Umbral con mods en Nexus Mods. Pulsa «Mostrar todos» para verlos igualmente.'))
        self.stack.add_named(self.empty, "empty")
        body.append(self.stack)
        scroll = Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        tv.set_content(scroll)
        self.set_child(tv)

    def _toggle_all(self, btn):
        self.ctl.cfg.show_all_games = btn.get_active()
        self.ctl.cfg.save()
        self.populate()

    def open_match(self, entry):
        matches=[g for g in self.shown if self.matches(g)]
        if matches:
            g=matches[0]
            self.win.open_game(g)
            page=self.win.current_game_page(g)
            if page and entry.get_text().casefold() not in g.name.casefold():
                page.stack.set_visible_child_name("installed")
                page.filter_entry.set_text(entry.get_text())
                page.filter_entry.grab_focus()

    def option(self, key, value):
        setattr(self.ctl.cfg,key,value)
        self.ctl.cfg.save()
        self.populate()

    def refilter(self):
        self.grid.invalidate_filter()
        child=self.mod_favorites.get_first_child()
        while child:
            child.set_visible(self.search.get_text().casefold() in child.get_tooltip_text().casefold())
            child=child.get_next_sibling()
        self.no_results.set_visible(bool(self.shown) and not any(self.matches(g) for g in self.shown) and not self.mod_favorites.get_visible())

    def _filter(self, child):
        return self.matches(child.get_child().game)

    def matches(self,g):
        src = self.source.get_selected()
        if src == 1 and g.source != "steam" or src == 2 and g.source != "umbral":
            return False
        q = self.search.get_text().strip().casefold()
        return not q or q in g.name.casefold() or any(q in m.name.casefold() for m in manager.context(g).state.mods.values())

    def populate(self):
        self.grid.remove_all()
        cfg = self.ctl.cfg
        games = self.ctl.games
        stats = {}
        for g in games:
            ctx = manager.context(g)
            stats[g.key] = (len(ctx.state.mods),sum(m.update_available for m in ctx.state.mods.values()),
                            advisor.health(ctx)=="🔴", max((int(p.stem) for p in (paths.DATA_DIR/"history"/g.safe_key).glob("*.json")
                                                          if p.stem.isdigit()),default=0))
        visible = [g for g in games if cfg.show_all_games or self.ctl.compatible(g) or stats[g.key][0] or g.key in cfg.favorites]
        groups = [visible, [g for g in visible if stats[g.key][1]], [g for g in visible if stats[g.key][2]],
                  [g for g in visible if g.key in cfg.favorites]]
        modes = ["all","updates","issues","stars"]
        titles = [_("Biblioteca"), _("Actualizaciones"), _("Avisos"), _("Favoritos")]
        for btn, group, mode, title in zip(self.counts,groups,modes,titles,strict=True):
            btn.set_label(f"{title}  {len(group)}")
            btn.set_active(mode==self.mode)
        home = self.mode=="home"
        index = 0 if home else modes.index(self.mode)
        self.heading.set_label(_("Inicio") if home else titles[index])
        def key(g):
            n,updates,issues,stamp = stats[g.key]
            recent = cfg.recent.index(g.key) if g.key in cfg.recent else 999
            sort = [0,recent,-stamp,-n,-updates][cfg.library_sort]
            return (g.key not in cfg.favorites if home else False, recent if home and not cfg.library_sort else sort,g.name.casefold())
        self.shown = sorted(groups[index],key=key)
        while self.mod_favorites.get_first_child():
            self.mod_favorites.remove(self.mod_favorites.get_first_child())
        if self.mode=="stars":
            for g in games:
                data = jsonio.load(advisor.file(manager.context(g),"favorites"),{})
                for info in data.values():
                    def show(game=g,record=info):
                        from ..providers.base import ModInfo
                        self.win.open_game(game)
                        page=self.win.current_game_page(game)
                        if page:
                            page.open_mod(ModInfo(**record))
                    item=workspace.link("starred-symbolic",g.name+" · "+info["name"],show)
                    self.mod_favorites.append(item)
        self.mod_favorites.set_visible(bool(self.mod_favorites.get_first_child()))
        self.grid.set_max_children_per_line(1 if cfg.cover_size==3 else 12)
        self.grid.set_min_children_per_line(1)
        self.grid.set_row_spacing(6 if cfg.cover_size==3 else 16)
        for g in self.shown:
            self.grid.append(GameCard(self.ctl,g))
        stats_text=_("1 juego detectado") if len(games)==1 else _("{0} juegos detectados").format(len(games))
        self.sub.set_label(stats_text+"  ·  "+_("{0} mods").format(sum(v[0] for v in stats.values())))
        self.stack.set_visible_child_name("grid" if self.shown else "empty")
        self.stack.set_visible(bool(self.shown) or not self.mod_favorites.get_visible())
        self.empty.set_title(_("Sin resultados. Revisa los filtros.") if games else _("No hay juegos compatibles"))
        self.empty.set_description(_("Marca una estrella para guardar un juego.") if index==3 else "")
        self.refilter()
        self.win.shell.populate()

    def loading(self) -> None:
        self.stack.set_visible(True)
        self.stack.set_visible_child_name("loading")


# ---------------------------------------------------------------- ventana

class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, ctl: Controller, open_game: str | None = None):
        super().__init__(application=app, title=APP_NAME, default_width=ctl.cfg.window_width,
                         default_height=ctl.cfg.window_height)
        self.add_css_class("crisol")
        self.ctl = ctl
        self.toasts = Adw.ToastOverlay()
        self.nav = Adw.NavigationView(vexpand=True)
        self.library = LibraryPage(self)
        self.nav.add(self.library)
        self.taskbar = TaskBar()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.nav)
        box.append(self.taskbar)
        self.shell = workspace.Shell(self, box)
        self.toasts.set_child(self.shell.view)
        self.set_content(self.toasts)
        self._pending_nxm: list[str] = []
        self._waiting: dict[tuple[str, int, int], Task] = {}
        self._queue: dict | None = None   # colección en instalación: {game, domain, name, items, index}
        self._scanned = False
        self._open_game = open_game
        for name, cb in (("shortcuts",self.shell.shortcuts), ("prefs", self.show_prefs), ("rescan", lambda: self.rescan()), ("about", self.show_about)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, cb=cb: cb())
            self.add_action(a)
        self.connect("close-request", self._on_close)
        self.rescan()
        run_async(self.ctl.validate_account, lambda _r: self._account_checked())
        from .. import selfupdate
        run_async(selfupdate.latest, self._new_version)

    def _on_close(self, *_u):
        page = self.current_game_page()
        if page and page.pending.get_reveal_child() and not getattr(self,"_confirmed",False):
            def proceed():
                self._confirmed=True
                self.close()
            self.leave(proceed)
            return True
        w, h = self.get_default_size()
        self.ctl.cfg.window_width, self.ctl.cfg.window_height = w, h
        self.ctl.cfg.save()
        if any(t for t in self.taskbar.tasks):
            log.warning("cerrando con tareas en curso")
        return False

    def toast(self, text: str, timeout: int = 4) -> None:
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text), timeout=timeout))

    def error(self, title: str, err: Exception | str) -> None:
        d = Adw.AlertDialog(heading=title, body=str(err))
        d.add_response("ok", _('Aceptar'))
        d.present(self)

    def rescan(self) -> None:
        self.library.loading()

        def done(_games):
            if self.ctl.recovery_messages:
                self.error(_("Recuperación"), "\n".join(self.ctl.recovery_messages))
            self._scanned = True
            if not self._open_game and not self._pending_nxm and not self.get_visible_dialog() and not self.current_game_page():
                workspace.welcome(self)
            self.library.populate()
            self._notify_game_updates()
            self._auto_check_updates()
            g = next((g for g in self.ctl.games if g.key == self._open_game), None)
            if g:
                self._open_game = None
                self.open_game(g)
            for u in self._pending_nxm:
                self.handle_nxm(u)
            self._pending_nxm.clear()
        run_async(self.ctl.scan, done, lambda e: self.error(_('No se pudieron leer los juegos'), e))

    def _new_version(self, info: dict | None) -> None:
        """Hay una versión nueva de Crisol en GitHub: aviso con «Instalar»."""
        if not info:
            return
        toast = Adw.Toast(title=GLib.markup_escape_text(_("Hay una versión nueva de Crisol: {0}").format(info["version"])),
                          timeout=0, button_label=_("Instalar") if info.get("asset") else _("Ver"))
        toast.connect("button-clicked", lambda *_a: self._install_version(info))
        self.toasts.add_toast(toast)

    def _install_version(self, info: dict) -> None:
        import subprocess
        from .. import selfupdate
        if not info.get("asset"):
            Gtk.UriLauncher.new(info["url"]).launch(self, None, None)
            return
        task = self.taskbar.add(_("Descargando Crisol {0}").format(info["version"]))

        def work():
            path = selfupdate.download(info["asset"])
            # pkexec pide la contraseña con la ventana de polkit; pacman instala el paquete.
            r = subprocess.run(["pkexec", "pacman", "-U", "--noconfirm", path], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout).strip()[-600:] or _("pacman no pudo instalar el paquete"))
            return path

        def done(_path):
            task.done()
            self.error(_("Crisol {0} instalado").format(info["version"]),
                       _("Cierra y vuelve a abrir Crisol para usar la versión nueva."))

        def fail(e):
            task.done()
            self.error(_("No se pudo instalar la versión nueva"), e)
        run_async(work, done, fail)

    def _notify_game_updates(self) -> None:
        """Juegos que Steam ha actualizado desde que se aplicaron los mods (un aviso por versión del juego)."""
        for g in self.ctl.games:
            ctx = manager.context(g)
            if ctx.state.mods and ctx.game_updated():
                notify.send(_("{0} se ha actualizado").format(g.name),
                            _("Comprueba que los mods siguen funcionando; si no, busca sus versiones nuevas."),
                            key=f"build-{g.key}", game_key=g.key, once=(f"build:{g.key}", str(g.build)))

    def _auto_check_updates(self) -> None:
        """Al arrancar, como mucho cada 12 h por juego: ¿hay versiones nuevas de los mods instalados?"""
        import time
        stale = [g for g in self.ctl.games if manager.context(g).state.mods
                 and time.time() - manager.context(g).state.updates_checked > 12 * 3600]
        if not stale:
            return

        def work():
            total = 0
            for g in stale:
                try:
                    n = manager.check_updates(manager.context(g), self.ctl.nexus)
                except Exception as e:  # noqa: BLE001 — sin red no pasa nada, se reintenta otro día
                    log.info("no se pudieron comprobar actualizaciones de %s: %s", g.name, e)
                    continue
                total += n
                if n:
                    from ..app import notify_updates
                    notify_updates(g.key, g.name, [m.name for m in manager.context(g).state.mods.values()
                                                   if m.update_available])
            return total

        def done(total):
            self.refresh_library()
            page = self.current_game_page()
            if page:
                page.refresh_installed()
            if total:
                self.toast(_('Hay {0} mods con actualización').format(total), 6)
        run_async(work, done)

    def _account_checked(self) -> None:
        if self.ctl.account_error:
            self.toast(self.ctl.account_error, 8)
        page = self.nav.get_visible_page()
        if hasattr(page, "account_changed"):
            page.account_changed()

    def open_game(self, game: Game) -> None:
        from .game_page import GamePage
        def show():
            self.shell.hide()
            cfg=self.ctl.cfg
            cfg.recent = ([game.key]+[k for k in cfg.recent if k!=game.key])[:100]
            cfg.save()
            self.shell.populate()
            self.nav.replace([self.library,GamePage(self,game)])
        if not self.current_game_page(game):
            self.leave(show)

    def leave(self, fn):
        page=self.current_game_page()
        if page and page.pending.get_reveal_child():
            tools.confirm(self, _("Cambios pendientes"), _("El perfil está guardado. Los cambios seguirán pendientes de aplicar al juego."),fn)
        else:
            fn()

    def current_game_page(self, game: Game | None = None):
        from .game_page import GamePage
        page = self.nav.get_visible_page()
        if isinstance(page, GamePage) and (game is None or page.game.key == game.key):
            return page
        return None

    def refresh_library(self) -> None:
        self.library.populate()

    # ---------- enlaces nxm:// ----------
    def handle_nxm(self, uri: str) -> None:
        if not self._scanned:
            self._pending_nxm.append(uri)
            return
        try:
            link = parse_nxm(uri)
        except ProviderError as e:
            self.error(_('Enlace no válido'), e)
            return
        games = self.ctl.games_for_domain(link.domain)
        if not games:
            self.error(_('Juego no encontrado'),
                       _('El enlace es de «{0}», pero no hay ningún juego de Steam o Umbral instalado enlazado con ese juego de Nexus Mods.').format(link.domain))
            return
        if not self.ctl.nexus.api_key:
            self.error(_('Falta la API key de Nexus Mods'),
                       _('Para descargar hace falta tu API key personal. Ponla en Preferencias → Nexus Mods y vuelve a pulsar «Mod Manager Download» en la web.'))
            return
        game = games[0]
        if len(games) > 1:
            page = self.current_game_page()
            if page and page.game in games:
                game = page.game
        self.install_nxm(game, link)

    def wait_for_nxm(self, game: Game, domain: str, mod_id: int, file_id: int, name: str) -> None:
        """Aviso mientras el usuario completa la descarga en la web (sin Premium)."""
        key = (domain, mod_id, file_id)
        if key in self._waiting:
            return
        task = self.taskbar.add(_('Esperando a la web: pulsa «Slow download» para «{0}»').format(name), cancellable=True)
        task.msg.set_label(_('el navegador pasará el enlace a Crisol'))
        self._waiting[key] = task

        def check():
            if task.cancel.is_set():
                self._waiting.pop(key, None)
                task.done()
                if self._queue and self._queue_key() == key:
                    self.toast(_('Instalación de la colección «{0}» detenida').format(self._queue['name']))
                    self._queue = None
                return False
            return key in self._waiting
        GLib.timeout_add(500, check)

    def install_nxm(self, game: Game, link) -> None:
        waiting = self._waiting.pop((link.domain, link.mod_id, link.file_id), None)
        if waiting:
            waiting.done()
        ctx = manager.context(game)
        task = self.taskbar.add(_('Descargando mod {0} para {1}').format(link.mod_id, game.name), cancellable=True)

        def work():
            with manager.game_lock(game):
                return manager.install_from_nxm(ctx, self.ctl.nexus, link, task.update, task.cancel,
                                                chooser=chooser)

        in_queue = bool(self._queue) and self._queue_key() == (link.domain, link.mod_id, link.file_id)
        chooser = self._chooser(game, self._queue["items"][self._queue["index"]] if in_queue else None)

        def done(rec):
            task.done()
            self.taskbar.record(game.name+" · "+rec.name,_("Instalado"))
            if not self.ctl.cfg.keep_archives:
                manager.delete_archive(ctx, rec.uid)
            if not in_queue:
                self.toast(_('«{0}» instalado. Pulsa «Aplicar» para llevarlo al juego.').format(rec.name), 6)
                notify.send(_("Mod instalado"), _("{0}: «{1}»").format(game.name, rec.name),
                            key=f"install-{game.key}", game_key=game.key)
            page = self.current_game_page(game)
            if page:
                page.refresh_installed()
            self.refresh_library()
            if in_queue:
                self._queue_next(advance=True)

        def fail(e):
            task.done()
            self.taskbar.record(task.title.get_text(),_("Cancelada") if task.cancel.is_set() else _("Error"))
            if in_queue:
                if task.cancel.is_set():
                    self.toast(_('Instalación de la colección «{0}» detenida').format(self._queue['name']))
                    self._queue = None
                    return
                # Un mod que falla no para la colección: se anota y se sigue con el siguiente.
                it = self._queue["items"][self._queue["index"]]
                self._queue["failed"].append((it.name, str(e), isinstance(e, NotNeeded)))
                self._queue_next(advance=True)
                return
            if isinstance(e, NotNeeded):
                self.error(_("No hace falta instalarlo"), e)
                return
            if isinstance(e, manager.InstallCancelled):
                self.toast(_('Instalación cancelada'))
            elif task.cancel.is_set():
                self.toast(_('Descarga cancelada. Vuelve a pulsar «Slow download» y continuará donde se quedó.'), 6)
            else:
                self.error(_('No se pudo instalar el mod'), e)
        self.taskbar.enqueue(task, work, done, fail)

    # ---------- colecciones: instalar varios mods en orden ----------
    def install_collection(self, game: Game, domain: str, name: str, items: list, on_done=None) -> None:
        """items: CollectionMod en el orden de la colección (los que se quieren instalar). on_done(fallidos)
        se llama al terminar (no si se detiene)."""
        if self._queue:
            self.error(_('Ya hay una colección instalándose'), _('Espera a que termine «{0}».').format(self._queue['name']))
            return
        if not self.ctl.nexus.api_key:
            self.error(_('Falta la API key de Nexus Mods'), _('Ponla en Preferencias → Nexus Mods.'))
            return
        self._queue = {"game": game, "domain": domain, "name": name, "items": items, "index": 0, "failed": [],
                       "on_done": on_done}
        if not items:
            self._queue_next(advance=False)
            return
        self._queue_next(advance=False)

    def _queue_key(self):
        q = self._queue
        it = q["items"][q["index"]]
        return (q["domain"], it.mod_id, it.file_id)

    def _queue_next(self, advance: bool) -> None:
        from ..providers.nexus import Nexus, NxmLink
        q = self._queue
        if not q:
            return
        if advance:
            q["index"] += 1
        if q["index"] >= len(q["items"]):
            self._queue = None
            done_n = len(q["items"]) - len(q["failed"])
            notify.send(_("«{0}» terminada").format(q["name"]),
                        _("{0}: {1} de {2} instalados").format(q["game"].name, done_n, len(q["items"])),
                        key=f"queue-{q['game'].key}", game_key=q["game"].key)
            if q["on_done"]:
                q["on_done"](q["failed"])
                return
            ok = len(q["items"]) - len(q["failed"])
            if q["failed"]:
                lines = "\n".join(("• " + n + (_(" — no hace falta") if skip else "") + ": " + msg)
                                  for n, msg, skip in q["failed"])
                self.error(_("«{0}»: {1} de {2} mods instalados").format(q["name"], ok, len(q["items"])),
                           lines + "\n\n" + _("Pulsa «Aplicar» para llevar al juego los instalados."))
            else:
                self.toast(_('«{0}»: {1} mods instalados. Pulsa «Aplicar» para llevarlos al juego.').format(q['name'], ok), 8)
            self._queue = None
            return
        it = q["items"][q["index"]]
        n, total = q["index"] + 1, len(q["items"])
        if it.kind == "bundle":
            self._install_bundled(q, it)
        elif it.kind == "loader":
            self._install_loader(q, it)
        elif self.ctl.is_premium:
            self.install_nxm(q["game"], NxmLink(q["domain"], it.mod_id, it.file_id, None, None))
        else:
            Gtk.UriLauncher.new(Nexus.file_page(q["domain"], it.mod_id, it.file_id) + "&nmm=1").launch(self, None, None)
            self.wait_for_nxm(q["game"], q["domain"], it.mod_id, it.file_id, f"{it.name} ({n}/{total})")

    def _chooser(self, game: Game, item):
        """Con las opciones FOMOD del autor de la colección se instala sin preguntar; si no, el asistente."""
        from .fomod_dialog import make_chooser
        saved = getattr(item, "fomod_choice", None)
        if saved:
            from .. import fomod
            return lambda _module, _root, _prev: fomod.choice_from_json(saved)
        opts = getattr(item, "fomod_options", None)
        if opts:
            from .. import fomod
            return lambda module, _root, _prev: fomod.choice_from_collection(module, opts, game.install_dir)
        return make_chooser(self, game.install_dir)

    def _install_loader(self, q: dict, it) -> None:
        """Un cargador de GitHub (BepInEx, UE4SS…) de una lista importada."""
        from .. import loaders
        game = q["game"]
        ctx = manager.context(game)
        task = self.taskbar.add(_('Instalando {0}').format(it.name))

        def work():
            if loaders.SPECS[it.loader].dest != "tool":
                manager.ensure_closed(ctx)
            with manager.game_lock(game):
                return loaders.install(ctx, it.loader, task.update)
        self._run_queued(q, it, task, work)

    def _run_queued(self, q: dict, it, task, work) -> None:
        game = q["game"]

        def done(_rec):
            task.done()
            page = self.current_game_page(game)
            if page:
                page.refresh_installed()
            self._queue_next(advance=True)

        def fail(e):
            task.done()
            if self._queue is q:
                q["failed"].append((it.name, str(e), isinstance(e, NotNeeded)))
                self._queue_next(advance=True)
        run_async(work, done, fail)

    def _install_bundled(self, q: dict, it) -> None:
        """Lo incluido en la colección no se descarga: sale del propio archivo de la colección."""
        game = q["game"]
        ctx = manager.context(game)
        task = self.taskbar.add(_('Instalando {0}').format(it.name))
        chooser = self._chooser(game, it)

        def work():
            with manager.game_lock(game):
                return manager.install_bundled(ctx, Path(it.collection_archive), it.bundled, it.name, it.version,
                                               task.update, chooser)
        self._run_queued(q, it, task, work)

    # ---------- diálogos ----------
    def show_prefs(self) -> None:
        from .prefs import PrefsDialog
        PrefsDialog(self).present(self)

    def show_about(self) -> None:
        from .. import VERSION
        d = Adw.AboutDialog(application_name=APP_NAME, version=VERSION, developer_name="madky",
                            application_icon="dev.madky.Crisol", license_type=Gtk.License.MIT_X11,
                            comments=_('Gestor de mods para juegos de Steam y Umbral, con Nexus Mods como fuente.'))
        d.present(self)
