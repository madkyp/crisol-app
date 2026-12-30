"""Historial de edición en memoria por perfil. Nunca restaura archivos."""

from copy import deepcopy


class Edits:
    def __init__(self, st):
        self.st = st
        self.reset()

    def reset(self):
        self.name = self.st.active
        self.base = deepcopy(self.st.profile)
        self.initial_dirty = self.dirty = self.st.dirty_deploy
        self.undo = []
        self.redo = []
        self.last = deepcopy(self.base)

    def sync(self):
        if (
            self.name != self.st.active
            or self.last != self.st.profile
            or self.dirty != self.st.dirty_deploy
            or set(self.base.order) != set(self.st.mods)
        ):
            self.reset()

    def change(self, fn):
        self.sync()
        before = deepcopy(self.st.profile)
        dirty = self.st.dirty_deploy
        fn()
        if before == self.st.profile:
            self.st.dirty_deploy = dirty
            return
        self.undo = self.undo[-49:] + [before]
        self.redo.clear()
        self.finish()

    def finish(self):
        self.last = deepcopy(self.st.profile)
        self.st.dirty_deploy = self.dirty = self.initial_dirty or self.last != self.base

    def step(self, forward=False):
        self.sync()
        source, target = (self.redo, self.undo) if forward else (self.undo, self.redo)
        if source:
            target.append(deepcopy(self.st.profile))
            self.st.profiles[self.name] = source.pop()
            self.finish()

    def counts(self):
        old, new = set(self.base.enabled), set(self.st.profile.enabled)
        return len(new - old), len(old - new), self.st.profile.order != self.base.order


def move(st, uid, position, locked):
    """Los huecos bloqueados conservan su índice aunque otro mod los cruce."""
    order = st.profile.order
    if uid not in order or uid in locked:
        return
    slots = [i for i, u in enumerate(order) if u not in locked]
    free = [order[i] for i in slots]
    free.remove(uid)
    free.insert(min(range(len(slots)), key=lambda i: abs(slots[i] - position)), uid)
    for i, value in zip(slots, free, strict=True):
        order[i] = value
    st.dirty_deploy = True
