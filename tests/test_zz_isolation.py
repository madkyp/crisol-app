import os
import unittest
from pathlib import Path


class TestIsolation(unittest.TestCase):
    def test_paths_are_never_the_real_ones(self):
        from crisol import paths
        home = Path.home()
        for p in (paths.DATA_DIR, paths.CONFIG_DIR, paths.CACHE_DIR):
            self.assertFalse(p.is_relative_to(home / ".local") or p.is_relative_to(home / ".config")
                             or p.is_relative_to(home / ".cache"), f"las pruebas usan una carpeta real: {p}")
        self.assertTrue(str(paths.DATA_DIR).startswith(os.environ["XDG_DATA_HOME"]) or "crisol-tests-" in str(paths.DATA_DIR))


if __name__ == "__main__":
    unittest.main()
