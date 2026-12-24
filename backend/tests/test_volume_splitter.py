"""Юнит- и интеграционные тесты переразметки томов (volume_splitter) и прокидывания volume_titles в API."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
from api.projects import router as projects_router
from core.book_repository import BookRepository
from core.data_models import (
    Book,
    Chapter,
    ChapterStatus,
    ChapterSummary,
    Character,
    VolumeSummaryRecord,
)
from core.database import dispose_engine, get_book_session, init_book_db
from utils.volume_splitter import load_volume_map, split_book_volumes


class TestVolumeSplitter(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp())
        self.output_dir = self.temp_dir / "output"
        self.input_dir = self.temp_dir / "input"
        self.book_name = "shadow_test"
        self.book_out = self.output_dir / self.book_name
        self.book_in_vol1 = self.input_dir / config.BOOKS_DIR_NAME / self.book_name / "vol_1"
        self.book_out.mkdir(parents=True)
        self.book_in_vol1.mkdir(parents=True)

        self.patch_out = patch.object(config, "OUTPUT_DIR", self.output_dir)
        self.patch_in = patch.object(config, "INPUT_DIR", self.input_dir)
        self.patch_out.start()
        self.patch_in.start()

        init_book_db(self.book_out)
        with get_book_session(self.book_out) as s:
            s.add(Book(id=self.book_name, title="Shadow Test", author="Author"))
            chapters = [
                Chapter(id="vol_1_chap_0.0", book_id=self.book_name, volume_num=1, chapter_num=0.0, order_index=1, title="Инфо", is_service=True, raw_text="info"),
                Chapter(id="vol_1_chap_0.5", book_id=self.book_name, volume_num=1, chapter_num=0.5, order_index=2, title="Пролог", raw_text="prologue"),
                Chapter(id="vol_1_chap_1", book_id=self.book_name, volume_num=1, chapter_num=1.0, order_index=3, title="Глава 1", raw_text="ch1"),
                Chapter(id="vol_1_chap_2", book_id=self.book_name, volume_num=1, chapter_num=2.0, order_index=4, title="Глава 2", raw_text="ch2"),
                Chapter(id="vol_1_chap_3", book_id=self.book_name, volume_num=1, chapter_num=3.0, order_index=5, title="Глава 3", raw_text="ch3"),
                Chapter(id="vol_1_chap_4", book_id=self.book_name, volume_num=1, chapter_num=4.0, order_index=6, title="Глава 4", raw_text="ch4"),
            ]
            for ch in chapters:
                s.add(ch)
            s.commit()

        for fname in ("chapter_0.0.txt", "chapter_0.5.txt", "chapter_1.txt", "chapter_2.txt", "chapter_3.txt", "chapter_4.txt"):
            (self.book_in_vol1 / fname).write_text("text", encoding="utf-8")

    def tearDown(self) -> None:
        dispose_engine(self.book_out)
        self.patch_out.stop()
        self.patch_in.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write_map(self, payload: object) -> Path:
        p = self.temp_dir / "volumes.json"
        p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return p

    def test_load_volume_map_validation(self) -> None:
        # Пересечение диапазонов
        bad_overlap = self._write_map([
            {"volume": 1, "from": 1, "to": 10},
            {"volume": 2, "from": 10, "to": 20},
        ])
        with self.assertRaises(ValueError):
            load_volume_map(bad_overlap)

        # Открытая граница не в конце
        bad_open = self._write_map({
            "volumes": [
                {"volume": 1, "from": 1, "to": None},
                {"volume": 2, "from": 5, "to": 10},
            ]
        })
        with self.assertRaises(ValueError):
            load_volume_map(bad_open)

    def test_split_by_map_full_and_dry_run(self) -> None:
        map_path = self._write_map([
            {"volume": 1, "from": 1, "to": 2, "title": "Child of Shadows"},
            {"volume": 2, "from": 3, "to": None, "title": "Demon of Change"},
        ])

        # Dry-run не меняет БД и файлы
        dry_res = split_book_volumes(self.book_name, map_path=map_path, dry_run=True)
        self.assertTrue(dry_res["dry_run"])
        self.assertEqual(dry_res["mode"], "full")
        self.assertEqual(dry_res["volumes_count"], 2)
        self.assertEqual(dry_res["changed_volume"], 2)
        self.assertTrue((self.book_in_vol1 / "chapter_3.txt").exists())

        # Реальное применение
        res = split_book_volumes(self.book_name, map_path=map_path, dry_run=False)
        self.assertEqual(res["mode"], "full")
        self.assertEqual(res["changed_volume"], 2)
        self.assertEqual(res["changed_ids"], 2)
        self.assertEqual(res["files_moved"], 2)

        repo = BookRepository(book_id=self.book_name)
        chaps = repo.get_all_chapters()
        self.assertEqual([c.id for c in chaps], [
            "vol_1_chap_0.0",
            "vol_1_chap_0.5",
            "vol_1_chap_1",
            "vol_1_chap_2",
            "vol_2_chap_3",
            "vol_2_chap_4",
        ])
        self.assertEqual([c.volume_num for c in chaps], [1, 1, 1, 1, 2, 2])
        self.assertEqual([c.order_index for c in chaps], [1, 2, 3, 4, 5, 6])

        book = repo.get_book()
        assert book is not None
        self.assertEqual(book.config.get("volume_titles"), {"1": "Child of Shadows", "2": "Demon of Change"})

        book_in = self.input_dir / config.BOOKS_DIR_NAME / self.book_name
        self.assertFalse((book_in / "vol_1" / "chapter_3.txt").exists())
        self.assertTrue((book_in / "vol_2" / "chapter_3.txt").exists())
        self.assertTrue((book_in / "vol_2" / "chapter_4.txt").exists())

    def test_split_every_ignores_service_chapters_in_count(self) -> None:
        # 5 сюжетных глав (0.5, 1, 2, 3, 4) + 1 служебная (0.0). При every=2 -> 3 тома: (0.0,0.5,1), (2,3), (4)
        res = split_book_volumes(self.book_name, every=2, dry_run=False)
        self.assertEqual(res["volumes_count"], 3)
        repo = BookRepository(book_id=self.book_name)
        chaps = repo.get_all_chapters()
        self.assertEqual([(c.chapter_num, c.volume_num) for c in chaps], [
            (0.0, 1),
            (0.5, 1),
            (1.0, 1),
            (2.0, 2),
            (3.0, 2),
            (4.0, 3),
        ])

    def test_split_volume_only_preserves_ids_on_processed_book(self) -> None:
        with get_book_session(self.book_out) as s:
            s.add(Character(book_id=self.book_name, name="Sunny", spoiler_free_description="", description=""))
            s.add(ChapterSummary(chapter_id="vol_1_chap_3", teaser="t", synopsis="s"))
            s.commit()

        map_path = self._write_map([
            {"volume": 1, "from": 1, "to": 2, "title": "Vol One"},
            {"volume": 2, "from": 3, "to": 4, "title": "Vol Two"},
        ])
        res = split_book_volumes(self.book_name, map_path=map_path, dry_run=False)
        self.assertEqual(res["mode"], "volume_only")
        self.assertEqual(res["changed_volume"], 2)
        self.assertEqual(res["changed_ids"], 0)
        self.assertEqual(res["files_moved"], 0)

        repo = BookRepository(book_id=self.book_name)
        ch3 = next(c for c in repo.get_all_chapters() if c.chapter_num == 3.0)
        self.assertEqual(ch3.id, "vol_1_chap_3")
        self.assertEqual(ch3.volume_num, 2)

    def test_api_exposes_volume_titles_with_spoiler_shield(self) -> None:
        map_path = self._write_map([
            {"volume": 1, "from": 1, "to": 2, "title": "Child of Shadows"},
            {"volume": 2, "from": 3, "to": 4, "title": "Demon of Change"},
        ])
        split_book_volumes(self.book_name, map_path=map_path, dry_run=False)

        with get_book_session(self.book_out) as s:
            s.add(VolumeSummaryRecord(id="vol_1", book_id=self.book_name, volume_num=1, summary="Recap 1"))
            s.add(VolumeSummaryRecord(id="vol_2", book_id=self.book_name, volume_num=2, summary="Recap 2"))
            s.commit()

        app = FastAPI()
        app.include_router(projects_router)
        client = TestClient(app)

        details_resp = client.get(f"/api/v1/projects/{self.book_name}")
        self.assertEqual(details_resp.status_code, 200)
        self.assertEqual(
            details_resp.json()["volume_titles"],
            {"1": "Child of Shadows", "2": "Demon of Change"},
        )

        # На главе vol_1_chap_2 название 2-го тома не должно утечь в /summaries
        sum_resp = client.get(f"/api/v1/projects/{self.book_name}/summaries", params={"as_of": "vol_1_chap_2"})
        self.assertEqual(sum_resp.status_code, 200)
        data = sum_resp.json()
        self.assertEqual(data["volume_titles"], {"1": "Child of Shadows"})
        self.assertEqual(len(data["volumes"]), 1)
        self.assertEqual(data["volumes"][0]["title"], "Child of Shadows")

        # На главе vol_2_chap_4 доступны оба тома
        sum_all = client.get(f"/api/v1/projects/{self.book_name}/summaries", params={"as_of": "vol_2_chap_4"})
        self.assertEqual(sum_all.status_code, 200)
        data_all = sum_all.json()
        self.assertEqual(data_all["volume_titles"], {"1": "Child of Shadows", "2": "Demon of Change"})
        self.assertEqual([v["title"] for v in data_all["volumes"]], ["Child of Shadows", "Demon of Change"])


if __name__ == "__main__":
    unittest.main()
