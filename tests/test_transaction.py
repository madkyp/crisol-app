import os
from unittest.mock import patch, Mock

from .test_core import Base, manager, deploy


class RecoveryTest(Base):
    game_files = {"UnityPlayer.dll": b"base"}

    def setUp(self):
        super().setUp()
        self.addCleanup(self.ctx.state.path.unlink, missing_ok=True)
        self.add("A", {"UnityPlayer.dll": b"mods"})
        self.file = self.game_dir / "UnityPlayer.dll"
        self.d = self.ctx.deployer
        self.bk = self.d.backup_root / self.file.name

    def test_write_failure(self):
        def partial(src, dst):
            dst.write_bytes(b"partial")
            raise OSError("full")
        with patch.object(deploy, "_place", partial), self.assertRaises(OSError):
            manager.apply(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"base")
        self.assertFalse(self.d.is_deployed())
        self.assertFalse(self.bk.exists())

    def test_missing_source(self):
        manager.apply(self.ctx)
        next(iter(self.ctx.plan().files.values()))[1].unlink()
        with self.assertRaises(deploy.DeployError):
            manager.apply(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"mods")
        self.assert_restored()

    def test_missing_backup(self):
        manager.apply(self.ctx)
        self.bk.unlink()
        with self.assertRaises(deploy.DeployError):
            manager.restore(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"mods")
        self.assertTrue(self.d.is_deployed())

    def test_interrupted_reapply(self):
        manager.apply(self.ctx)
        with patch.object(deploy, "_place", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            manager.apply(self.ctx)
        self.assertTrue(manager.recover_pending(self.ctx))
        self.assertFalse(manager.recover_pending(self.ctx))
        self.assertEqual(self.file.read_bytes(), b"mods")
        self.assert_restored()

    def test_checksum(self):
        manager.apply(self.ctx)
        st = self.file.stat()
        self.file.write_bytes(b"edit")
        os.utime(self.file, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(manager.restore(self.ctx).kept_changed, [self.file.name])
        self.assertEqual(self.file.read_bytes(), b"edit")

    def test_space(self):
        with patch.object(deploy.shutil, "disk_usage", return_value=Mock(free=0)):
            with self.assertRaises(deploy.DeployError):
                manager.apply(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"base")

    def test_preview_history_diagnosis(self):
        lines, errors = manager.review(self.ctx)
        self.assertFalse(errors)
        self.assertIn(self.file.name, str(lines))
        self.assertEqual(self.file.read_bytes(), b"base")
        manager.apply(self.ctx)
        self.assertIn(self.file.name, self.d.journal.read())
        self.bk.write_bytes(b"oops")
        self.assertTrue(manager.review(self.ctx, True)[1])
        with self.assertRaises(deploy.DeployError):
            manager.restore(self.ctx)

    def test_rollback_without_hardlinks(self):
        manager.apply(self.ctx)
        with patch("os.link", side_effect=OSError()), patch.object(deploy, "_place", side_effect=OSError()):
            with self.assertRaises(OSError):
                manager.apply(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"mods")
        manager.restore(self.ctx)
        self.assertEqual(self.file.read_bytes(), b"base")
