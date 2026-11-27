import json
import os
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.TemporaryDirectory()
os.environ["XDG_DATA_HOME"] = f"{_TMP.name}/data"
os.environ["XDG_CONFIG_HOME"] = f"{_TMP.name}/config"
os.environ["XDG_CACHE_HOME"] = f"{_TMP.name}/cache"

from crisol import games  # noqa: E402
from crisol.games import Game  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\0" * 32


class TestCustomCovers(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=_TMP.name))
        games.CUSTOM_COVERS_DIR = self.tmp / "crisol-covers"
        games.GAMING_DECK_COVERS_DIR = self.tmp / "gd-covers"

    def img(self, name, data=PNG):
        p = self.tmp / name
        p.write_bytes(data)
        return p

    def game(self, key="steam:42", cover=None):
        return Game(key=key, source=key.split(":")[0], source_id=key.split(":", 1)[1], name="X",
                    install_dir=self.tmp, cover=cover)

    def test_set_replaces_and_cleans_old_file(self):
        a = games.set_custom_cover("steam:42", self.img("a.png"))
        self.assertEqual(a.suffix, ".png")
        b = games.set_custom_cover("steam:42", self.img("b.jpg", JPG))
        self.assertNotEqual(a, b)            # nombre nuevo: la interfaz cachea por ruta
        self.assertFalse(a.exists())
        self.assertEqual(games.custom_cover("steam:42"), b)
        self.assertTrue(games.has_own_cover("steam:42"))

    def test_rejects_non_images(self):
        with self.assertRaises(ValueError):
            games.set_custom_cover("steam:42", self.img("x.png", b"not an image at all"))
        self.assertIsNone(games.custom_cover("steam:42"))

    def test_webp_detected(self):
        self.assertEqual(games.image_suffix(self.img("w", b"RIFF\0\0\0\0WEBPVP8 ")), ".webp")

    def test_apply_overrides_and_gaming_deck_fallback(self):
        gd = games.GAMING_DECK_COVERS_DIR
        gd.mkdir()
        (gd / "gd.png").write_bytes(PNG)
        (gd / "index.json").write_text(json.dumps({"umbral:wow": "gd.png", "steam:7": "../evil.png"}))
        orig = self.img("orig.jpg", JPG)
        gs = [self.game("umbral:wow", orig), self.game("steam:7", orig), self.game("steam:42", orig)]
        games.apply_custom_covers(gs)
        self.assertEqual(gs[0].cover, gd / "gd.png")     # la elegida en Gaming Deck
        self.assertEqual(gs[1].cover, orig)               # nombres con ruta: ignorados
        self.assertEqual(gs[2].cover, orig)
        self.assertFalse(games.has_own_cover("umbral:wow"))  # la de Gaming Deck no se borra desde Crisol
        own = games.set_custom_cover("umbral:wow", self.img("own.png"))
        games.apply_custom_covers(gs)
        self.assertEqual(gs[0].cover, own)                # la de Crisol manda

    def test_clear_and_reset_falls_back_to_cached_steam_cover(self):
        games.set_custom_cover("steam:42", self.img("a.png"))
        cached = games.paths.CACHE_DIR / "covers" / "42.jpg"
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(JPG)
        g = self.game("steam:42", games.custom_cover("steam:42"))
        games.clear_custom_cover("steam:42")
        self.assertFalse(games.has_own_cover("steam:42"))
        self.assertEqual(list(games.CUSTOM_COVERS_DIR.glob("*.png")), [])
        games.reset_cover(g)
        self.assertEqual(g.cover, cached)


if __name__ == "__main__":
    unittest.main()
