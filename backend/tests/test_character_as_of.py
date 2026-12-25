"""Персонаж на момент главы: без знания будущих глав."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.character_view import chapter_order, character_as_of, characters_as_of
from core.data_models import Book, Chapter, Character


def _chapters():
    # order_index задает порядок; строковая сортировка поставила бы chap_10 перед chap_2
    ids = ["vol_1_chap_1", "vol_1_chap_2", "vol_1_chap_10"]
    return [Chapter(id=cid, book_id="b", volume_num=1, chapter_num=int(cid.rsplit("_", 1)[1]), order_index=i)
            for i, cid in enumerate(ids)]


def _jinshi():
    return Character(
        book_id="b", name="Джинши",
        spoiler_free_description="Чиновник заднего дворца.",
        description="Знание всей книги: СПОЙЛЕР.",
        description_timeline={"vol_1_chap_2": "Красивый евнух.", "vol_1_chap_10": "СПОЙЛЕР из главы 10."},
        chapter_mentions={"vol_1_chap_2": "Замечает Маомао.", "vol_1_chap_10": "Раскрывает тайну."},
    )


class TestCharacterView(unittest.TestCase):
    def setUp(self):
        self.order = chapter_order(_chapters())

    def test_not_appeared_yet(self):
        self.assertIsNone(character_as_of(_jinshi(), self.order, "vol_1_chap_1"))

    def test_version_of_that_chapter(self):
        view = character_as_of(_jinshi(), self.order, "vol_1_chap_2")
        self.assertEqual(view.description, "Красивый евнух.")
        self.assertEqual(view.description_from, "vol_1_chap_2")
        self.assertEqual(view.first_chapter, "vol_1_chap_2")
        self.assertEqual(list(view.chapter_mentions), ["vol_1_chap_2"])

    def test_chapter_order_is_not_string_order(self):
        view = character_as_of(_jinshi(), self.order, "vol_1_chap_10")
        self.assertEqual(view.description, "СПОЙЛЕР из главы 10.")

    def test_legacy_character_falls_back_to_first_description(self):
        old = Character(book_id="b", name="Гаошун", spoiler_free_description="Помощник.",
                        description="Последнее описание.", chapter_mentions={"vol_1_chap_1": "Стоит рядом."})
        view = character_as_of(old, self.order, "vol_1_chap_2")
        self.assertEqual(view.description, "Помощник.")
        self.assertIsNone(view.description_from)

    def test_unknown_chapter(self):
        with self.assertRaises(KeyError):
            characters_as_of([_jinshi()], self.order, "vol_9_chap_9")

    def test_identity_reveals_hidden_before_revealed_in(self):
        from uuid import uuid4
        from core.data_models import IdentityLink
        shisui = Character(id=uuid4(), book_id="b", name="Шисуй",
                           description_timeline={"vol_1_chap_2": "Веселая служанка."},
                           chapter_mentions={"vol_1_chap_2": "Гуляет в саду."})
        loulan = Character(id=uuid4(), book_id="b", name="Лоулан",
                           description_timeline={"vol_1_chap_2": "Загадочная наложница."},
                           chapter_mentions={"vol_1_chap_2": "Сидит во дворце."})
        link = IdentityLink(book_id="b", persona_id=shisui.id, true_id=loulan.id,
                            relation="same_person", revealed_in="vol_1_chap_10",
                            status="confirmed", evidence="Шисуй — это Лоулан")

        # В главе 2 (до главы 10) связь СТРОГО скрыта
        view_shisui = character_as_of(shisui, self.order, "vol_1_chap_2",
                                      identity_links=[link], all_characters=[shisui, loulan])
        self.assertEqual(view_shisui.reveals, [])

        view_loulan = character_as_of(loulan, self.order, "vol_1_chap_2",
                                     identity_links=[link], all_characters=[shisui, loulan])
        self.assertEqual(view_loulan.reveals, [])

        # В главе 10 (глава раскрытия) связь появляется у обоих персонажей
        view_shisui_10 = character_as_of(shisui, self.order, "vol_1_chap_10",
                                         identity_links=[link], all_characters=[shisui, loulan])
        self.assertEqual(len(view_shisui_10.reveals), 1)
        r_shisui = view_shisui_10.reveals[0]
        self.assertEqual(r_shisui.role, "persona")
        self.assertEqual(r_shisui.other_character_name, "Лоулан")
        self.assertEqual(r_shisui.relation, "same_person")

        view_loulan_10 = character_as_of(loulan, self.order, "vol_1_chap_10",
                                        identity_links=[link], all_characters=[shisui, loulan])
        self.assertEqual(len(view_loulan_10.reveals), 1)
        r_loulan = view_loulan_10.reveals[0]
        self.assertEqual(r_loulan.role, "true_identity")
        self.assertEqual(r_loulan.other_character_name, "Шисуй")

    def test_unconfirmed_link_never_revealed(self):
        from uuid import uuid4
        from core.data_models import IdentityLink
        shisui = Character(id=uuid4(), book_id="b", name="Шисуй",
                           description_timeline={"vol_1_chap_10": "Служанка."},
                           chapter_mentions={"vol_1_chap_10": "В саду."})
        loulan = Character(id=uuid4(), book_id="b", name="Лоулан",
                           description_timeline={"vol_1_chap_10": "Наложница."},
                           chapter_mentions={"vol_1_chap_10": "Во дворце."})
        # Связь только предложена, но не подтверждена человеком
        link = IdentityLink(book_id="b", persona_id=shisui.id, true_id=loulan.id,
                            relation="same_person", revealed_in="vol_1_chap_2",
                            status="suggested", evidence="Гипотеза")

        view = character_as_of(shisui, self.order, "vol_1_chap_10",
                               identity_links=[link], all_characters=[shisui, loulan])
        self.assertEqual(view.reveals, [])


class TestMobileCharactersAsOf(unittest.TestCase):
    def setUp(self):
        from api_server import create_app
        from api import state
        from core.database import init_book_db, get_book_session
        import config

        self.temp_dir = Path(tempfile.mkdtemp())
        self.book_id = "asof_test_book"
        self.book_dir = self.temp_dir / self.book_id
        self.book_dir.mkdir(parents=True)
        init_book_db(self.book_dir)
        with get_book_session(self.book_dir) as session:
            session.add(Book(id=self.book_id, title="T", author="A"))
            for ch in _chapters():
                ch.book_id = self.book_id
                session.add(ch)
            jinshi = _jinshi()
            jinshi.book_id = self.book_id
            session.add(jinshi)
            session.add(Character(book_id=self.book_id, name="Маомао", spoiler_free_description="Травница.",
                                  description="d", description_timeline={"vol_1_chap_1": "Травница."},
                                  chapter_mentions={"vol_1_chap_1": "Работает."}))
            session.commit()
            self.jinshi_id = str(jinshi.id)

        self.original_output_dir = config.OUTPUT_DIR
        config.OUTPUT_DIR = self.temp_dir
        self.client = TestClient(create_app())
        self.headers = {"Authorization": f"Bearer {state.SERVER_TOKEN}"}

    def tearDown(self):
        import config
        from core.database import dispose_engine
        dispose_engine(self.book_dir)
        config.OUTPUT_DIR = self.original_output_dir
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _get(self, path, **params):
        return self.client.get(f"/api/books/{self.book_id}{path}", params=params, headers=self.headers)

    def test_list_hides_characters_not_appeared_yet(self):
        names = [c["name"] for c in self._get("/characters", asOfChapter="vol_1_chap_1").json()]
        self.assertEqual(names, ["Маомао"])
        self.assertEqual(len(self._get("/characters").json()), 2)  # без параметра — как раньше

    def test_details_as_of_chapter_has_no_spoilers(self):
        data = self._get(f"/characters/{self.jinshi_id}", asOfChapter="vol_1_chap_2").json()
        self.assertEqual(data["description"], "Красивый евнух.")
        self.assertEqual(list(data["chapter_mentions"]), ["vol_1_chap_2"])
        self.assertNotIn("СПОЙЛЕР", str(data))
        self.assertEqual(data["description_from_chapter"], "vol_1_chap_2")

    def test_details_before_first_appearance_and_unknown_chapter(self):
        self.assertEqual(self._get(f"/characters/{self.jinshi_id}", asOfChapter="vol_1_chap_1").status_code, 404)
        self.assertEqual(self._get("/characters", asOfChapter="vol_7_chap_7").status_code, 404)

    def test_mobile_api_reveals_identity_link_as_of_chapter(self):
        from uuid import UUID
        from sqlmodel import select
        from core.database import get_book_session
        from core.data_models import IdentityLink
        with get_book_session(self.book_dir) as session:
            maomao = session.exec(select(Character).where(Character.name == "Маомао")).first()
            link = IdentityLink(
                book_id=self.book_id,
                persona_id=UUID(self.jinshi_id),
                true_id=maomao.id,
                relation="same_person",
                revealed_in="vol_1_chap_10",
                status="confirmed",
                evidence="Тестовое раскрытие"
            )
            session.add(link)
            session.commit()

        # В главе 2 раскрытия еще нет
        res_chap2 = self._get(f"/characters/{self.jinshi_id}", asOfChapter="vol_1_chap_2").json()
        self.assertEqual(res_chap2["reveals"], [])

        # В главе 10 раскрытие появляется
        res_chap10 = self._get(f"/characters/{self.jinshi_id}", asOfChapter="vol_1_chap_10").json()
        self.assertEqual(len(res_chap10["reveals"]), 1)
        self.assertEqual(res_chap10["reveals"][0]["other_character_name"], "Маомао")
        self.assertEqual(res_chap10["reveals"][0]["role"], "persona")
        self.assertEqual(res_chap10["reveals"][0]["relation"], "same_person")

        # Без asOfChapter (полный вид)
        res_full = self._get(f"/characters/{self.jinshi_id}").json()
        self.assertEqual(len(res_full["reveals"]), 1)
        self.assertEqual(res_full["reveals"][0]["other_character_name"], "Маомао")


class TestDynamicRoleTierAsOf(unittest.TestCase):
    def _make_chapters(self, count: int):
        return [
            Chapter(
                id=f"vol_1_chap_{i}",
                book_id="b",
                volume_num=1,
                chapter_num=float(i),
                order_index=i - 1,
            )
            for i in range(1, count + 1)
        ]

    def _mentions(self, indices) -> dict[str, str]:
        return {f"vol_1_chap_{i}": f"Событие в гл. {i}" for i in indices}

    def test_no_future_spoiler_from_db_role_tier(self):
        order = chapter_order(self._make_chapters(50))
        hero = Character(
            book_id="b",
            name="ГГ",
            role_tier="protagonist",
            chapter_mentions=self._mentions(range(1, 51)),
        )
        # В БД уже помечен как major (из-за глав 30..50), но к 10-й главе мелькнул 1 раз
        future_major = Character(
            book_id="b",
            name="Будущий важный",
            role_tier="major",
            chapter_mentions=self._mentions([2, *range(30, 51)]),
        )

        views_10 = {v.name: v for v in characters_as_of([hero, future_major], order, "vol_1_chap_10")}
        self.assertEqual(views_10["ГГ"].role_tier, "protagonist")
        self.assertEqual(views_10["Будущий важный"].role_tier, "background")

        views_50 = {v.name: v for v in characters_as_of([hero, future_major], order, "vol_1_chap_50")}
        self.assertEqual(views_50["Будущий важный"].role_tier, "major")

    def test_arc_hero_dies_and_1000_chapters_pass(self):
        order = chapter_order(self._make_chapters(1020))
        mc = Character(
            book_id="b",
            name="Санни",
            chapter_mentions=self._mentions(range(1, 1021)),
        )
        # 20 глав был в центре событий (1..20), потом погиб и 1000 глав не упоминался
        arc_hero = Character(
            book_id="b",
            name="Герой первой арки",
            chapter_mentions=self._mentions(range(1, 21)),
        )
        # Нед Старк: 20 глав в центре + его регулярно вспоминают ещё ~100 раз за 1000 глав
        ned_stark = Character(
            book_id="b",
            name="Нед Старк",
            chapter_mentions=self._mentions(list(range(1, 21)) + list(range(30, 1021, 10))),
        )
        # Текущий герой арки (активен в последних 15 главах)
        current_arc = Character(
            book_id="b",
            name="Герой текущей арки",
            chapter_mentions=self._mentions(range(1006, 1021)),
        )
        # Разовый прохожий
        guard = Character(
            book_id="b",
            name="Стражник",
            chapter_mentions=self._mentions([5]),
        )

        chars = [mc, arc_hero, ned_stark, current_arc, guard]

        # На 20-й главе герой первой арки — на пике (protagonist/major)
        views_20 = {v.name: v for v in characters_as_of(chars, order, "vol_1_chap_20")}
        self.assertIn(views_20["Герой первой арки"].role_tier, ("protagonist", "major"))

        # Через 1000 глав: герой забытой арки стал minor (не background и не забивает major),
        # Нед Старк и герой текущей арки — major, стражник — background
        views_1020 = {v.name: v for v in characters_as_of(chars, order, "vol_1_chap_1020")}
        self.assertEqual(views_1020["Санни"].role_tier, "protagonist")
        self.assertEqual(views_1020["Герой первой арки"].role_tier, "minor")
        self.assertEqual(views_1020["Нед Старк"].role_tier, "major")
        self.assertEqual(views_1020["Герой текущей арки"].role_tier, "major")
        self.assertEqual(views_1020["Стражник"].role_tier, "background")

    def test_shadow_lore_heavy_figure_is_major(self):
        order = chapter_order(self._make_chapters(60))
        mc = Character(
            book_id="b",
            name="ГГ",
            chapter_mentions=self._mentions(range(1, 61)),
        )
        emperor = Character(
            book_id="b",
            name="Император",
            chapter_mentions=self._mentions([5, 25, 50]),
            facts=[{"chapter": f"vol_1_chap_{i}", "fact": f"Факт {i}"} for i in range(1, 13)],
        )

        views = {v.name: v for v in characters_as_of([mc, emperor], order, "vol_1_chap_60")}
        self.assertEqual(views["Император"].role_tier, "major")


if __name__ == "__main__":
    unittest.main()
