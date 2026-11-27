"""Aviso de versión nueva: compara versiones y respeta la caché diaria (sin red)."""
import os as _os
import tempfile as _tempfile

# Antes de importar crisol: sus rutas se fijan al importarlo y nunca deben ser las reales (vale también
# si se lanza sin «-t .», cuando tests/__init__.py no se carga).
_ISO = _tempfile.TemporaryDirectory(prefix="crisol-tests-")
for _v in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
    _os.environ[_v] = _os.path.join(_ISO.name, _v.lower())

import os  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402

os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp()

from crisol import VERSION, jsonio, paths, selfupdate  # noqa: E402


class SelfUpdateTest(unittest.TestCase):
    def cached(self, version):
        jsonio.save(paths.CACHE_DIR / "selfupdate.json",
                    {"checked": time.time(), "version": version, "url": "u", "asset": "a.pkg.tar.zst"})

    def test_newer_older_same(self):
        major, minor, patch = selfupdate._vtuple(VERSION)
        self.cached(f"{major}.{minor + 1}.0")
        self.assertEqual(selfupdate.latest()["asset"], "a.pkg.tar.zst")
        self.cached(VERSION)
        self.assertIsNone(selfupdate.latest())
        self.cached("0.0.1")
        self.assertIsNone(selfupdate.latest())
        self.assertGreater(selfupdate._vtuple("0.10.0"), selfupdate._vtuple("0.9.9"))


if __name__ == "__main__":
    unittest.main()
