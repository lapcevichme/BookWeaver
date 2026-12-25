import hashlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools.ranobelib_loader import RanobeLibLoader
from utils.book_converter import BookConverter, _unwrap_hard_line_breaks
from utils.book_parsers import FolderParser


class TestBookConverterCleanup(unittest.TestCase):
    def setUp(self) -> None:
        self.converter = BookConverter.__new__(BookConverter)

    def test_preserves_paragraph_breaks(self) -> None:
        raw = "Первый абзац.\n\nВторой абзац.\n\n\nТретий абзац."
        self.assertEqual(
            self.converter._cleanup_text(raw),
            "Первый абзац.\n\nВторой абзац.\n\nТретий абзац.",
        )

    def test_unwraps_hard_line_breaks_inside_sentence(self) -> None:
        raw = (
            "Напротив полицейского участка сидел хрупкий на\n"
            "вид молодой человек. В руках он\n"
            "держал стакан кофе.\n"
            "Но в этот день Санни решил побаловать себя."
        )
        expected = (
            "Напротив полицейского участка сидел хрупкий на вид молодой человек. "
            "В руках он держал стакан кофе.\n"
            "Но в этот день Санни решил побаловать себя."
        )
        self.assertEqual(self.converter._cleanup_text(raw), expected)

    def test_keeps_dialogs_headings_and_images_separate(self) -> None:
        raw = (
            "# Глава 1\n"
            "он сказал:\n"
            "— привет\n"
            "![Иллюстрация](../images/img_1.jpg)\n"
            "продолжение текста"
        )
        self.assertEqual(_unwrap_hard_line_breaks(raw), raw)


class TestFolderParserHiddenDirs(unittest.TestCase):
    def test_ignores_cache_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".cache" / "images").mkdir(parents=True)
            (root / ".cache" / "images" / "cached_hash.jpg").write_bytes(b"cached")
            (root / "images").mkdir()
            (root / "images" / "img_abc.jpg").write_bytes(b"real")
            (root / "vol_01").mkdir()
            (root / "vol_01" / "1 — Test.txt").write_text("Текст главы", encoding="utf-8")

            volumes, _meta, _cover, images = FolderParser().parse(root)
            self.assertEqual(list(images.keys()), ["img_abc.jpg"])
            self.assertIn(1, volumes)
            self.assertIn("1", volumes[1])

    def test_parses_underscore_fractional_chapters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vol = root / "vol_01"
            vol.mkdir()
            (vol / "0 — Иллюстрации.txt").write_text("Картинки", encoding="utf-8")
            (vol / "0_1 — Аннотация.txt").write_text("Аннотация", encoding="utf-8")
            (vol / "1_5 — Экстра.txt").write_text("Экстра", encoding="utf-8")

            volumes, _meta, _cover, _images = FolderParser().parse(root)
            self.assertEqual(set(volumes[1].keys()), {"0", "0.1", "1.5"})
            self.assertEqual(volumes[1]["0"], "Картинки")
            self.assertEqual(volumes[1]["0.1"], "Аннотация")


class TestRanobeLibLoaderImages(unittest.TestCase):
    def test_image_only_chapter_returns_empty_without_images(self) -> None:
        loader = RanobeLibLoader.__new__(RanobeLibLoader)
        loader.img_url = "https://cover.imglib.info"
        content = {
            "type": "doc",
            "content": [
                {"type": "image", "attrs": {"images": [{"image": "pic-1"}]}},
            ],
        }
        attachments = [{"name": "pic-1", "url": "/uploads/pic-1.jpg"}]

        self.assertEqual(loader._parse_content_node(content, attachments, include_images=False), "")
        with_img = loader._parse_content_node(content, attachments, include_images=True)
        self.assertIn("[Image: https://ranobelib.me/uploads/pic-1.jpg]", with_img)

    def test_materialize_txt_images_saves_and_rewrites_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp)
            loader = RanobeLibLoader.__new__(RanobeLibLoader)
            loader.images_cache_dir = save_dir / ".cache" / "images"
            loader.images_cache_dir.mkdir(parents=True)
            loader.embedded_images = {}

            url = "https://ranobelib.me/uploads/pic-1.jpg"
            img_hash = hashlib.md5(url.encode("utf-8")).hexdigest()
            (loader.images_cache_dir / f"{img_hash}.jpg").write_bytes(b"fake-jpg-bytes")

            text = f"Начало.\n\n[Image: {url}]\n\nКонец."
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = loader._materialize_txt_images(text, save_dir, "https://ranobelib.me/", pool)

            expected_name = f"img_{img_hash[:10]}.jpg"
            self.assertIn(f"![Иллюстрация](../images/{expected_name})", result)
            self.assertTrue((save_dir / "images" / expected_name).exists())
            self.assertEqual((save_dir / "images" / expected_name).read_bytes(), b"fake-jpg-bytes")


if __name__ == "__main__":
    unittest.main()
