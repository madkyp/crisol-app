"""Acciones sobre los mods visibles y el perfil seleccionado."""

from gi.repository import Adw, Gtk, Pango

from .. import advisor, edits, jsonio, manager, vault
from ..i18n import _
from . import tools, workspace


class Editor:
    def init_editor(self, tv):
        self.edits = edits.Edits(self.ctx.state)
        self.settings_path = advisor.file(self.ctx, "organize")
        self.labels = jsonio.load(self.settings_path, {})
        self.pending = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        bar = Gtk.Box(spacing=8, css_classes=["apply-bar"], margin_start=12, margin_end=12, margin_bottom=8)
        self.summary = Gtk.Label(
            xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, css_classes=["heading"]
        )
        bar.append(self.summary)
        self.back = workspace.button("edit-undo-symbolic", _("Deshacer · Ctrl+Z"), lambda: self.undo_edit())
        self.forward = workspace.button(
            "edit-redo-symbolic", _("Rehacer · Ctrl+Y"), lambda: self.undo_edit(True)
        )
        bar.append(self.back)
        bar.append(self.forward)
        preview = Gtk.Button(label=_("Ver cambios"), css_classes=["flat"])
        preview.connect("clicked", lambda b: self.review(False, preview_only=True))
        bar.append(preview)
        apply = Gtk.Button(label=_("Aplicar cambios"), css_classes=["suggested-action", "pill"])
        apply.connect("clicked", lambda b: self.apply())
        bar.append(apply)
        self.pending.set_child(bar)
        tv.add_bottom_bar(self.pending)

    def update_pending(self):
        self.edits.sync()
        st = self.ctx.state
        dirty = st.dirty_deploy and bool(st.mods or self.ctx.is_applied())
        self.pending.set_reveal_child(dirty)
        plus, minus, moved = self.edits.counts()
        title = _("Cambios pendientes")
        if plus or minus:
            title += f"  ·  +{plus}  −{minus}"
        if moved:
            title += "  ·  " + _("Orden")
        self.summary.set_label(title)
        self.summary.set_tooltip_text(title)
        self.undo_btn.set_sensitive(bool(self.edits.undo))
        self.redo_btn.set_sensitive(bool(self.edits.redo))
        self.back.set_sensitive(bool(self.edits.undo))
        self.forward.set_sensitive(bool(self.edits.redo))
        self.set_can_pop(not dirty)

    def undo_edit(self, forward=False):
        self.edits.step(forward)
        self.changed()

    def init_bulk(self, box):
        self.bulk = Adw.WrapBox(child_spacing=6, line_spacing=4)
        self.amount = Gtk.Label(hexpand=True, xalign=0, css_classes=["heading"])
        self.bulk.append(self.amount)
        for label, fn in [
            (_("Activar"), lambda: self.toggle_many(True)),
            (_("Desactivar"), lambda: self.toggle_many(False)),
            (_("Categoría"), self.categorize),
            (_("Desinstalar"), self.remove_many),
        ]:
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda btn, f=fn: f())
            self.bulk.append(b)
        self.bulk.append(
            workspace.button("window-close-symbolic", _("Cancelar"), lambda: self.list.unselect_all())
        )
        self.bulk.set_visible(False)
        box.append(self.bulk)

    def selected_ids(self):
        return [r.mod.uid for r in self.list.get_selected_rows() if self._row_visible(r)]

    def selection(self, *args):
        count = len(self.selected_ids())
        self.amount.set_label(_("{0} seleccionados").format(count))
        self.bulk.set_visible(count > 0)

    def toggle_many(self, on):
        ids = self.selected_ids()

        def edit():
            for uid in ids:
                self.ctx.state.set_enabled(uid, on)

        self.edits.change(edit)
        self.list.unselect_all()
        self.changed()

    def remove_many(self):
        ids = self.selected_ids()
        st = self.ctx.state

        def start():
            task = self.win.taskbar.add(_("Papelera"))
            self.set_sensitive(False)

            def work():
                with manager.deployment_lock(self.ctx):
                    manager.ensure_closed(self.ctx)
                    vault.capture(st, _("Papelera"))
                    for uid in ids:
                        st.remove(uid)
                    st.save()

            def finish(error):
                self.set_sensitive(True)
                task.done()
                self.changed()
                if error:
                    self.win.error(_("Papelera"), error)
                else:
                    self.win.toast(_("Copia guardada en Versiones"))

            from .util import run_async

            run_async(work, finish, finish)

        tools.confirm(
            self.win,
            _("Desinstalar"),
            _("Se guardará una copia completa. Se conservarán las descargas.")
            + "\n\n"
            + ", ".join(st.mods[u].name for u in ids),
            start,
        )

    def tag(self, uid, key):
        return self.labels.get(uid, {}).get(key, "")

    def annotate(self, ids, key, value):
        for uid in ids:
            self.labels.setdefault(uid, {})[key] = value
        jsonio.save(self.settings_path, self.labels)
        self._fill_list(self._plan.conflicts if self._plan else None)

    def categorize(self, uid=None, separator=False):
        ids = [uid] if uid else self.selected_ids()
        if not ids:
            return
        key = "separator" if separator else "category"
        title = _("Separador") if separator else _("Categoría")
        d = Adw.AlertDialog(heading=title)
        entry = Gtk.Entry(
            text=self.tag(ids[0], key),
            placeholder_text=_("Vacío para quitar"),
            max_length=50,
            activates_default=True,
        )
        d.set_extra_child(entry)
        d.add_response("cancel", _("Cancelar"))
        d.add_response("save", _("Guardar"))
        d.set_default_response("save")

        def respond(dialog, response):
            if response == "save":
                self.annotate(ids, key, entry.get_text().strip())

        d.connect("response", respond)
        d.present(self.win)

    def view_options(self, bar):
        cfg = self.ctl.cfg
        compact = Gtk.ToggleButton(
            icon_name="view-list-symbolic", active=cfg.compact, tooltip_text=_("Vista compacta")
        )

        def toggle(b):
            cfg.compact = b.get_active()
            cfg.save()
            self._fill_list(self._plan.conflicts if self._plan else None)

        compact.connect("toggled", toggle)
        bar.append(compact)
        self.grouped = Gtk.ToggleButton(
            icon_name="folder-symbolic", tooltip_text=_("Agrupar por categoría sin cambiar el orden de carga")
        )
        self.grouped.connect("toggled", lambda b: self._fill_list(self._plan.conflicts if self._plan else None))
        bar.append(self.grouped)
        bar.append(
            workspace.button("edit-select-all-symbolic", _("Seleccionar todo"), lambda: self.list.select_all())
        )

    def show_tools(self, name):
        dialog = tools.Tools(self)
        dialog.stack.set_visible_child_name(name)
        dialog.present(self.win)
