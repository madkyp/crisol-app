import unittest
from types import SimpleNamespace

from crisol import edits
from crisol.store import Profile


class State(SimpleNamespace):
    @property
    def profile(self):
        return self.profiles[self.active]


class TestEdits(unittest.TestCase):
    def setUp(self):
        self.st = State(
            active="A",
            profiles={"A": Profile(list("abcd"), list("abc")), "B": Profile(list("abcd"), [])},
            mods=dict.fromkeys("abcd"),
            dirty_deploy=False,
        )
        self.e = edits.Edits(self.st)

    def test_roundtrip(self):
        self.e.change(lambda: self.st.profile.enabled.clear())
        self.assertEqual(self.e.counts(), (0, 3, False))
        self.e.step()
        self.assertFalse(self.st.dirty_deploy)
        self.e.sync()
        self.e.step(True)
        self.assertEqual(self.st.profile.enabled, [])
        self.assertTrue(self.st.dirty_deploy)

    def test_lock(self):
        self.e.change(lambda: edits.move(self.st, "a", 3, {"b"}))
        self.assertEqual(self.st.profile.order, list("cbda"))
        self.e.change(lambda: edits.move(self.st, "b", 0, {"b"}))
        self.assertEqual(self.st.profile.order, list("cbda"))
        self.e.step()
        self.assertEqual(self.st.profile.order, list("abcd"))

    def test_no_cross_profile(self):
        self.e.change(lambda: self.st.profile.enabled.clear())
        self.st.active = "B"
        self.e.step()
        self.assertEqual(self.st.profile.enabled, [])
        self.assertFalse(self.e.undo)

    def test_new_action_discards_redo(self):
        self.e.change(lambda: self.st.profile.enabled.clear())
        self.e.step()
        self.e.change(lambda: self.st.profile.overrides.update({"x": "b"}))
        self.assertFalse(self.e.redo)

    def test_apply_clears_undo(self):
        self.e.change(lambda: self.st.profile.enabled.clear())
        self.st.dirty_deploy = False
        self.e.sync()
        self.assertFalse(self.e.undo)
