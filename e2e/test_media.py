#!/usr/bin/env python3
"""checks for brand icons, OLED palette tokens, and deterministic hero capture."""

import pathlib
import struct
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
MEDIA_DIR = REPO_ROOT / "docs/media"
ICON_COLOR = MEDIA_DIR / "icon.svg"
ICON_MONO = MEDIA_DIR / "icon-mono.svg"
HERO_PNG = MEDIA_DIR / "hero.png"
MAKEFILE = REPO_ROOT / "Makefile"
SIM_DISPLAY = REPO_ROOT / "crates/sextant-sim/src/display.rs"
SIM_GEOMETRY = REPO_ROOT / "crates/sextant-sim/src/geometry.rs"

MAX_ICON_BYTES = 10 * 1024
MAX_HERO_BYTES = 500 * 1024
HERO_WIDTH = 1280
HERO_HEIGHT = 800


def png_dimensions(path: pathlib.Path) -> tuple[int, int]:
    """read width and height from a PNG IHDR chunk without third-party deps."""
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a valid PNG")
    return struct.unpack(">II", header[16:24])


class MediaAndBrandTest(unittest.TestCase):
    def test_color_icon(self):
        self.assertTrue(ICON_COLOR.is_file(), "docs/media/icon.svg missing")
        raw = ICON_COLOR.read_bytes()
        self.assertLessEqual(len(raw), MAX_ICON_BYTES)
        text = raw.decode("utf-8")
        self.assertTrue(text.isascii(), "icon.svg must be ASCII only")
        self.assertIn('viewBox="0 0 48 48"', text)
        self.assertIn("#f472b6", text)
        self.assertNotIn("<text", text)
        self.assertNotIn("<image", text)
        self.assertNotIn("<filter", text)

    def test_mono_icon(self):
        self.assertTrue(ICON_MONO.is_file(), "docs/media/icon-mono.svg missing")
        raw = ICON_MONO.read_bytes()
        self.assertLessEqual(len(raw), MAX_ICON_BYTES)
        text = raw.decode("utf-8")
        self.assertTrue(text.isascii(), "icon-mono.svg must be ASCII only")
        self.assertIn('viewBox="0 0 48 48"', text)
        self.assertIn('fill="none"', text)
        self.assertIn('stroke="currentColor"', text)
        self.assertNotIn("<text", text)
        self.assertNotIn("<image", text)
        self.assertNotIn("<filter", text)

    def test_hero_image(self):
        self.assertTrue(HERO_PNG.is_file(), "docs/media/hero.png missing")
        size = HERO_PNG.stat().st_size
        self.assertGreater(size, 0)
        self.assertLessEqual(size, MAX_HERO_BYTES)
        self.assertEqual(png_dimensions(HERO_PNG), (HERO_WIDTH, HERO_HEIGHT))

    def test_make_media_target(self):
        makefile = MAKEFILE.read_text(encoding="utf-8")
        self.assertIn("\nmedia: build", makefile)
        self.assertIn("docs/media/hero.png", makefile)

    def test_sim_uses_brand_oled_tokens(self):
        sim_src = (
            SIM_DISPLAY.read_text(encoding="utf-8")
            + "\n"
            + SIM_GEOMETRY.read_text(encoding="utf-8")
        )
        # dark OLED canvas #09090b, surface #121215, border #232329, rose accent #f472b6
        for token in ("0x09, 0x09, 0x0b", "0x12, 0x12, 0x15", "0x23, 0x23, 0x29", "0xf4, 0x72, 0xb6"):
            self.assertIn(token, sim_src)


if __name__ == "__main__":
    unittest.main()
