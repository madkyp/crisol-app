from unittest.mock import Mock, patch

from crisol import advisor, jsonio, proton, vault
from crisol.providers.base import FileInfo, ModInfo
from .test_core import Base, manager, write


class AssistantTest(Base):
    game_files = {"UnityPlayer.dll": b"base"}

    def setUp(self):
        super().setUp()
        self.st = self.ctx.state
        self.addCleanup(self.st.path.unlink, missing_ok=True)
        self.a = self.add("A", {"UnityPlayer.dll": b"first"})
        self.b = self.add("B", {"b.dll": b"second"})
        self.a.version = "1.0"
        self.st.save()

    def test_restore_and_gc(self):
        version = vault.capture(self.st, "v1")
        self.st.remove(self.a.uid)
        vault.restore(self.ctx, version)
        self.assertIn(self.a.uid, self.st.profile.enabled)
        manager.apply(self.ctx)
        self.assertEqual((self.game_dir/"UnityPlayer.dll").read_bytes(), b"first")
        vault.discard(self.st, version)
        self.assertEqual(len(list((vault.root(self.st)/"objects").iterdir())), 2)
        self.assert_restored()

    def test_trash(self):
        v = vault.capture(self.st, "trash", self.a.uid)
        self.st.remove(self.a.uid)
        vault.restore(self.ctx, v)
        self.assertIn(self.a.uid, self.st.mods)
        self.assertFalse(self.st.is_enabled(self.a.uid))
        self.assertTrue(self.st.is_enabled(self.b.uid))

    def test_corrupt_blob(self):
        v = vault.capture(self.st, "v1")
        (self.st.staging(self.a.uid)/"UnityPlayer.dll").write_bytes(b"new")
        (self.st.staging(self.b.uid)/"b.dll").write_bytes(b"update")
        next((vault.root(self.st)/"objects").iterdir()).write_bytes(b"bad")
        with self.assertRaises(IOError):
            vault.restore(self.ctx, v)
        self.assertEqual((self.st.staging(self.a.uid)/"UnityPlayer.dll").read_bytes(), b"new")

    def test_save_link(self):
        manager.apply(self.ctx)
        self.st.set_enabled(self.a.uid, False)
        self.assertEqual(vault.save_link(self.game)["mods"][0], [self.a.uid, "A", "1.0"])

    def test_trial(self):
        original = self.st.active
        advisor.trial(self.ctx, "begin")
        with self.assertRaises(ValueError):
            advisor.trial(self.ctx, "ok")
        manager.apply(self.ctx)
        advisor.trial(self.ctx, "ok")
        self.assertEqual(self.st.profile.enabled, [self.b.uid])
        advisor.trial(self.ctx, "end")
        self.assertEqual(self.st.active, original)
        self.assertEqual(len(self.st.profile.enabled), 2)

    def test_rules(self):
        jsonio.save(advisor.file(self.ctx, "rules"), [[self.a.uid, self.b.uid]])
        self.assertEqual(advisor.health(self.ctx), "🔴")
        self.st.set_enabled(self.b.uid, False)
        self.assertFalse(advisor.issues(self.ctx))

    def test_dependencies(self):
        self.a.requirements = [{"mod_id": 25}, {"mod_id": 4, "name": "manual", "external": True}]
        nexus = Mock()
        nexus.mod.side_effect = lambda d, mid: ModInfo("nexus", mid, str(mid),
            requirements=[{"mod_id": 26 if mid == 25 else 25}])
        nexus.files.return_value = [FileInfo(123, "main", "1", "MAIN", 100, "x")]
        items, enable, manual = advisor.resolve(self.ctx, nexus)
        self.assertEqual([i.mod_id for i in items], [26, 25])
        self.assertEqual(manual, ["manual"])

    def test_log_match(self):
        write(self.game_dir, {"BepInEx/LogOutput.log": b"Error loading b.dll"})
        self.assertIn("B →", str(advisor.log_report(self.ctx)))

    def test_prefix(self):
        p = self.tmp/"1/pfx"
        self.game.prefix = p
        write(p, {"drive_c/x": b"base"})
        with patch("shutil.which", return_value="/usr/bin/protontricks"), patch("subprocess.run") as run:
            proton.change(self.ctx, "dotnet48")
            run.assert_called_with(["protontricks", "1", "dotnet48"], check=True)
        write(p, {"drive_c/x": b"changed"})
        proton.change(self.ctx, "undo")
        self.assertEqual((p/"drive_c/x").read_bytes(), b"base")
        self.assertTrue(proton.report(self.ctx))
