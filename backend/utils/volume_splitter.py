"""
Переразметка томов книги для веб-новелл без деления на тома (или с одним vol_1).

Поддерживает два режима:
- по JSON-карте диапазонов глав (--map volumes.json, с опциональными названиями томов);
- автоматическая нарезка по N сюжетных глав (--every N).

Для необработанных книг (DRAFT, без персонажей/саммари/сценариев) обновляет volume_num,
пересчитывает Chapter.id (vol_X_chap_Y) и переносит текстовые файлы в input/books/<book>/vol_X/.
Для уже частично обработанных книг работает в безопасном режиме volume_only: меняет только
Chapter.volume_num и Book.config["volume_titles"], сохраняя Chapter.id и все ссылки на главы.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text as sa_text
from sqlmodel import select

from core import path_manager
from core.book_repository import BookRepository
from core.data_models import (
    Book,
    Chapter,
    ChapterStatus,
    ChapterSummary,
    Character,
    IdentityLink,
    ScenarioEntry,
    VolumeSummaryRecord,
)

logger = logging.getLogger(__name__)

_CHAP_ID_RE = re.compile(r"^vol_\d+_chap_(.+)$")


class VolumeSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    volume: int = Field(..., ge=1, description="Номер тома (>= 1)")
    from_chapter: float = Field(..., alias="from", description="Первая глава диапазона (включительно)")
    to_chapter: Optional[float] = Field(
        None, alias="to", description="Последняя глава диапазона (включительно); null — до конца книги"
    )
    title: Optional[str] = Field(None, description="Название тома или арки (опционально)")

    @model_validator(mode="after")
    def validate_bounds(self) -> "VolumeSpec":
        if self.to_chapter is not None and self.to_chapter < self.from_chapter:
            raise ValueError(
                f"Том {self.volume}: 'to' ({self.to_chapter}) меньше 'from' ({self.from_chapter})"
            )
        if self.title is not None:
            cleaned = self.title.strip()
            self.title = cleaned or None
        return self


@dataclass(frozen=True)
class ChapterReassignment:
    old_id: str
    new_id: str
    old_volume: int
    new_volume: int
    chapter_num: float
    is_service: bool


def _format_chap_suffix(ch: Chapter) -> str:
    m = _CHAP_ID_RE.match(ch.id)
    if m:
        return m.group(1)
    num = ch.chapter_num
    if isinstance(num, float) and num.is_integer() and str(num) != "0.0":
        return str(int(num))
    return str(num)


def load_volume_map(path: Path) -> List[VolumeSpec]:
    """Загружает и валидирует JSON-карту томов (массив или {'volumes': [...]})."""
    if not path.exists():
        raise FileNotFoundError(f"Файл карты томов не найден: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "volumes" in raw:
        items = raw["volumes"]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError("JSON карты томов должен быть списком объектов или словарём с ключом 'volumes'")

    if not items:
        raise ValueError("Карта томов пуста")

    specs = [VolumeSpec.model_validate(item) for item in items]

    seen_volumes: set[int] = set()
    for spec in specs:
        if spec.volume in seen_volumes:
            raise ValueError(f"Дублирующийся номер тома в карте: {spec.volume}")
        seen_volumes.add(spec.volume)

    ordered = sorted(specs, key=lambda s: s.from_chapter)
    for prev, curr in zip(ordered, ordered[1:]):
        if prev.to_chapter is None:
            raise ValueError(
                f"Том {prev.volume} имеет открытую границу 'to: null', но после него указан том {curr.volume}"
            )
        if curr.from_chapter <= prev.to_chapter:
            raise ValueError(
                f"Пересечение диапазонов томов {prev.volume} ({prev.from_chapter}..{prev.to_chapter}) "
                f"и {curr.volume} ({curr.from_chapter}..{curr.to_chapter})"
            )

    return ordered


def _sorted_chapters(chapters: Sequence[Chapter]) -> List[Chapter]:
    return sorted(chapters, key=lambda c: (c.order_index, c.volume_num, c.chapter_num, c.id))


def plan_split_by_map(
    chapters: Sequence[Chapter],
    specs: Sequence[VolumeSpec],
) -> Tuple[List[ChapterReassignment], Dict[str, str]]:
    """Строит план переразметки глав по карте диапазонов VolumeSpec."""
    if not chapters:
        raise ValueError("В книге нет глав для переразметки")
    if not specs:
        raise ValueError("Карта томов пуста")

    ordered_specs = sorted(specs, key=lambda s: s.from_chapter)
    first_spec = ordered_specs[0]
    ordered_chapters = _sorted_chapters(chapters)

    assignments: List[ChapterReassignment] = []
    unmatched: List[str] = []

    for ch in ordered_chapters:
        chap_num = float(ch.chapter_num)
        matched_spec: Optional[VolumeSpec] = None
        for spec in ordered_specs:
            if chap_num >= spec.from_chapter and (
                spec.to_chapter is None or chap_num <= spec.to_chapter
            ):
                matched_spec = spec
                break

        # Прологи и служебные главы перед началом 1-го тома (напр. 0.0 / 0.5 при from=1) относим к первому тому.
        if matched_spec is None and chap_num < first_spec.from_chapter:
            matched_spec = first_spec

        if matched_spec is None:
            unmatched.append(f"{ch.id} (chapter_num={ch.chapter_num})")
            continue

        suffix = _format_chap_suffix(ch)
        new_id = f"vol_{matched_spec.volume}_chap_{suffix}"
        assignments.append(
            ChapterReassignment(
                old_id=ch.id,
                new_id=new_id,
                old_volume=ch.volume_num,
                new_volume=matched_spec.volume,
                chapter_num=ch.chapter_num,
                is_service=bool(getattr(ch, "is_service", False)),
            )
        )

    if unmatched:
        preview = ", ".join(unmatched[:5])
        suffix = f" и ещё {len(unmatched) - 5}" if len(unmatched) > 5 else ""
        raise ValueError(
            f"Найдены главы вне диапазонов карты томов ({len(unmatched)} шт.): {preview}{suffix}. "
            "Проверьте границы 'from'/'to' или укажите 'to': null для последнего тома."
        )

    volume_titles = {
        str(spec.volume): spec.title
        for spec in ordered_specs
        if spec.title
    }
    return assignments, volume_titles


def plan_split_every(
    chapters: Sequence[Chapter],
    every: int,
) -> Tuple[List[ChapterReassignment], Dict[str, str]]:
    """Нарезает главы в порядке order_index на равные тома по `every` сюжетных глав."""
    if every < 1:
        raise ValueError("Параметр 'every' должен быть >= 1")
    if not chapters:
        raise ValueError("В книге нет глав для переразметки")

    ordered_chapters = _sorted_chapters(chapters)
    assignments: List[ChapterReassignment] = []
    story_seen = 0

    for ch in ordered_chapters:
        is_service = bool(getattr(ch, "is_service", False))
        if is_service:
            # Служебная глава относится к текущему тому (или к 1-му, если стоит в самом начале).
            vol_num = (story_seen // every) + 1 if story_seen > 0 else 1
        else:
            vol_num = (story_seen // every) + 1
            story_seen += 1

        suffix = _format_chap_suffix(ch)
        new_id = f"vol_{vol_num}_chap_{suffix}"
        assignments.append(
            ChapterReassignment(
                old_id=ch.id,
                new_id=new_id,
                old_volume=ch.volume_num,
                new_volume=vol_num,
                chapter_num=ch.chapter_num,
                is_service=is_service,
            )
        )

    return assignments, {}


def detect_split_mode(
    repo: BookRepository,
    chapters: Sequence[Chapter],
) -> Literal["full", "volume_only"]:
    """Определяет, безопасно ли менять Chapter.id (full) или только volume_num (volume_only)."""
    for ch in chapters:
        if ch.characters_state is not None:
            return "volume_only"
        status_val = getattr(ch.status, "value", ch.status)
        if status_val != ChapterStatus.DRAFT.value:
            return "volume_only"

    with repo.get_session() as session:
        has_dependent = (
            session.exec(select(Character.id).limit(1)).first() is not None
            or session.exec(select(ChapterSummary.chapter_id).limit(1)).first() is not None
            or session.exec(select(VolumeSummaryRecord.id).limit(1)).first() is not None
            or session.exec(select(ScenarioEntry.id).limit(1)).first() is not None
            or session.exec(select(IdentityLink.id).limit(1)).first() is not None
        )
    return "volume_only" if has_dependent else "full"


def _validate_unique_new_ids(assignments: Sequence[ChapterReassignment]) -> None:
    seen: Dict[str, str] = {}
    duplicates: List[str] = []
    for item in assignments:
        if item.new_id in seen:
            duplicates.append(f"{item.new_id} (из {seen[item.new_id]} и {item.old_id})")
        else:
            seen[item.new_id] = item.old_id
    if duplicates:
        preview = ", ".join(duplicates[:5])
        raise ValueError(
            f"Коллизия ID глав при переразметке томов: {preview}. "
            "Используйте флаг --keep-ids для обновления только volume_num."
        )


def _move_chapter_files(book_name: str, assignments: Sequence[ChapterReassignment]) -> int:
    """Переносит исходные текстовые файлы глав в новые папки vol_X/."""
    book_dir = path_manager.get_book_dir(book_name)
    if not book_dir.exists():
        return 0

    moves: List[Tuple[Path, Path]] = []
    for item in assignments:
        if item.old_volume == item.new_volume:
            continue
        old_path = path_manager.get_chapter_text_path(book_name, item.old_volume, item.chapter_num)
        if not old_path.exists():
            continue
        new_vol_dir = book_dir / f"vol_{item.new_volume}"
        new_path = new_vol_dir / old_path.name
        if old_path.resolve() != new_path.resolve():
            moves.append((old_path, new_path))

    if not moves:
        return 0

    # Двухфазный перенос через временное имя защищает от перезаписи при циклических сдвигах.
    staged: List[Tuple[Path, Path]] = []
    for idx, (src, dst) in enumerate(moves):
        tmp_path = src.with_name(f".__volsplit_{idx}_{src.name}")
        shutil.move(str(src), str(tmp_path))
        staged.append((tmp_path, dst))

    for tmp_path, dst in staged:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_path), str(dst))

    # Удаляем опустевшие старые папки vol_*
    for vol_dir in book_dir.glob("vol_*"):
        if vol_dir.is_dir() and not any(vol_dir.iterdir()):
            vol_dir.rmdir()

    return len(moves)


def _build_volume_summary_rows(
    assignments: Sequence[ChapterReassignment],
    volume_titles: Dict[str, str],
) -> List[Dict[str, Any]]:
    grouped: Dict[int, List[ChapterReassignment]] = {}
    for item in assignments:
        grouped.setdefault(item.new_volume, []).append(item)

    rows: List[Dict[str, Any]] = []
    for vol in sorted(grouped):
        items = grouped[vol]
        story_count = sum(1 for x in items if not x.is_service)
        first_num = items[0].chapter_num
        last_num = items[-1].chapter_num
        rows.append(
            {
                "volume": vol,
                "title": volume_titles.get(str(vol)),
                "chapters": len(items),
                "story_chapters": story_count,
                "from_chapter": first_num,
                "to_chapter": last_num,
            }
        )
    return rows


def split_book_volumes(
    book_name: str,
    *,
    map_path: Optional[Path] = None,
    every: Optional[int] = None,
    dry_run: bool = False,
    keep_ids: bool = False,
) -> Dict[str, Any]:
    """Выполняет (или планирует при dry_run=True) переразметку томов книги."""
    if bool(map_path) == bool(every is not None):
        raise ValueError("Укажите ровно один способ разбиения: --map <file.json> или --every <N>")

    repo = BookRepository(book_id=book_name)
    book = repo.get_book()
    if not book:
        raise FileNotFoundError(f"Книга '{book_name}' не найдена в БД")

    chapters = repo.get_all_chapters()
    if not chapters:
        raise ValueError(f"В книге '{book_name}' нет глав")

    if map_path is not None:
        specs = load_volume_map(map_path)
        assignments, volume_titles = plan_split_by_map(chapters, specs)
    else:
        assert every is not None
        assignments, volume_titles = plan_split_every(chapters, every)

    detected_mode = detect_split_mode(repo, chapters)
    mode: Literal["full", "volume_only"] = "volume_only" if keep_ids else detected_mode

    if mode == "full":
        _validate_unique_new_ids(assignments)

    changed_volume = sum(1 for a in assignments if a.old_volume != a.new_volume)
    changed_ids = sum(1 for a in assignments if a.old_id != a.new_id) if mode == "full" else 0
    volumes_summary = _build_volume_summary_rows(assignments, volume_titles)

    files_moved = 0
    if not dry_run:
        with repo.get_session() as session:
            if mode == "full":
                # Двухфазный UPDATE первичного ключа Chapter.id в одной транзакции.
                id_changes = [a for a in assignments if a.old_id != a.new_id]
                for idx, item in enumerate(id_changes):
                    session.exec(
                        sa_text("UPDATE chapter SET id = :tmp_id WHERE id = :old_id").bindparams(
                            tmp_id=f"__tmp_volsplit_{idx}", old_id=item.old_id
                        )
                    )
                for idx, item in enumerate(id_changes):
                    session.exec(
                        sa_text(
                            "UPDATE chapter SET id = :new_id, volume_num = :vol WHERE id = :tmp_id"
                        ).bindparams(
                            new_id=item.new_id,
                            vol=item.new_volume,
                            tmp_id=f"__tmp_volsplit_{idx}",
                        )
                    )
                for item in assignments:
                    if item.old_id == item.new_id and item.old_volume != item.new_volume:
                        session.exec(
                            sa_text("UPDATE chapter SET volume_num = :vol WHERE id = :cid").bindparams(
                                vol=item.new_volume, cid=item.old_id
                            )
                        )
            else:
                for item in assignments:
                    if item.old_volume != item.new_volume:
                        session.exec(
                            sa_text("UPDATE chapter SET volume_num = :vol WHERE id = :cid").bindparams(
                                vol=item.new_volume, cid=item.old_id
                            )
                        )

            db_book = session.get(Book, book_name)
            if db_book is not None:
                cfg = dict(db_book.config or {})
                if volume_titles:
                    cfg["volume_titles"] = volume_titles
                else:
                    cfg.pop("volume_titles", None)
                db_book.config = cfg
                session.add(db_book)

            session.commit()

        if mode == "full":
            files_moved = _move_chapter_files(book_name, assignments)

    return {
        "book": book_name,
        "dry_run": dry_run,
        "mode": mode,
        "total_chapters": len(assignments),
        "changed_volume": changed_volume,
        "changed_ids": changed_ids,
        "files_moved": files_moved,
        "volumes_count": len(volumes_summary),
        "volume_titles": volume_titles,
        "volumes": volumes_summary,
    }
