"""
BookWeaver CLI: команды без интерактива — для агентов, скриптов и человека.

    uv run cli.py import <файл.epub>
    uv run cli.py volumes split <книга> (--map volumes.json | --every N) [--dry-run] [--keep-ids]
    uv run cli.py run <книга> [--stages summary,chars,scenario,speakers] [--max-chapters N] [--force]
                                            # готовые главы пропускаются; --force — заново
    uv run cli.py tts <книга> vol_1_chap_1 [vol_1_chap_2 ...]
    uv run cli.py export <книга>
    uv run cli.py status <книга>
    uv run cli.py inspect voices|emotions|coverage|characters|links|casting <книга> [--chapter ID]
    uv run cli.py inspect cost|timeline|audio <книга> [--chapter ID]     # аналитика: деньги, время, озвучка
    uv run cli.py link resolve|auto <книга> [--chapter ID] [--force]   # кто стоит за подписями без имени
    uv run cli.py link confirm|reject <книга> --chapter ID --label 'Красавец-евнух'
    uv run cli.py identity suggest|list <книга> [--all] [--no-scan] [--rescore]  # связи личностей (Шисуй = Лоулан)
    uv run cli.py identity confirm|reject <книга> --id 1a2b3c4d
    uv run cli.py identity policy <книга> --id 1a2b3c4d --voice separate|shared|switch_after_reveal
    uv run cli.py identity voice <книга> --id 1a2b3c4d --shift +0.75  # голос маски со сдвигом высоты
    uv run cli.py identity check <книга>  # проверка сходства масок по ECAPA guardrail
    uv run cli.py identity scope <книга> [--id 1a2b3c4d] [--chapters vol_4_chap_9,vol_4_chap_10]  # главы подмены
    uv run cli.py identity add <книга> --persona Шисуй --true Лоулан --relation same_person [--shift +0.75] [--revealed-in vol_4_chap_14]
    uv run cli.py cast profile|design <книга> [--character Имя] [--force] # кастинг: профиль от LLM, затем голос
    uv run cli.py cast set <книга> --character Имя --age 22 [--pitch ...]  # правка профиля, затем design --force
    uv run cli.py cast design <книга> --character Имя --variant low --pitch low   # кандидат для выбора на слух
    uv run cli.py cast pick <книга> --character Имя --variant low                 # назначить кандидата
    uv run cli.py cast compare <книга> --character Имя --reference клип.mp3       # кандидаты по сходству (ECAPA)
    uv run cli.py cast distinct <книга>                                           # насколько похожи голоса состава
    uv run cli.py cast generics                                           # доп. голоса массовки generic_*_2/_3
    uv run cli.py menu                      # старое интерактивное меню

Любая команда: --json (результат в stdout как JSON), -v (подробные логи). Логи всегда в stderr.
Код выхода: 0 — успех, 1 — ошибка, 2 — выполнено не полностью (часть глав упала), 3 — книга/файл не найдены.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
from collections import Counter
from contextlib import redirect_stdout
import sys
from pathlib import Path
from typing import Tuple, Optional

project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from utils.setup_logging import setup_logging

logger = logging.getLogger(__name__)


class BookWeaverCLI:
    def __init__(self, app: Application):
        self.app = app

    def run_import_book(self):
        print("\n--- Импорт новой книги ---")
        path_str = input("Введите полный путь к файлу (.epub или .txt): ").strip().strip('"').strip("'")
        file_path = Path(path_str)

        if not file_path.exists():
            print(f"Файл не найден: {file_path}")
            return

        try:
            book_name = self.app.import_book(file_path)
            print(f"Книга успешно импортирована! ID проекта: '{book_name}'")
        except Exception as e:
            print(f"Ошибка импорта: {e}")

    def run_full_generation(self):
        print("\n--- Полный цикл генерации ---")
        book_name = input("Введите название книги (имя папки): ")
        if not book_name: return

        print("Опции (Enter = выполнять этап, '-' = пропустить):")
        skip_sum = input("1. Саммари? ") == '-'
        skip_char = input("2. Персонажи? ") == '-'

        gen_img = False
        if not skip_char:
             gen_img = input("2.5. Генерировать иллюстрации? (y/n): ").lower() == 'y'

        skip_scen = input("3. Сценарии? ") == '-'

        self.app.run_full_cycle(book_name, skip_sum, skip_char, skip_scen, gen_img)

    def run_export_book(self):
        print("\n--- Экспорт книги в .bw архив ---")
        book_name = input("Введите название книги (имя папки): ")
        if not book_name: return

        archive_path = self.app.export_book(book_name)
        if archive_path:
            print(f"Архив готов: {archive_path}")
            print(f"Папка экспорта: {archive_path.parent}")
        else:
            print("Экспорт не удался (см. логи).")

    def run_character_analysis(self):
        book_name = input("Введите название книги (имя папки): ")
        if book_name: self.app.character_pipeline.run(book_name)

    def run_summary_generation(self):
        book_name = input("Введите название книги (имя папки): ")
        if book_name: self.app.summary_pipeline.run(book_name)

    def run_image_generation(self):
        book_name = input("Введите название книги (имя папки): ")
        if book_name:
            print("Запускаем пайплайн генерации изображений...")
            self.app.image_pipeline.run(book_name=book_name)

    def run_scenario_generation(self):
        info = self._get_chapter_info_from_user()
        if info:
            b, v, c = info
            self.app.scenario_pipeline.run(book_name=b, volume_num=v, chapter_num=c)

    def run_tts_synthesis(self):
        info = self._get_chapter_info_from_user()
        if info:
            b, v, c = info
            self.app.tts_pipeline.run(book_name=b, volume_num=v, chapter_num=c)

    def _get_chapter_info_from_user(self) -> Optional[Tuple[str, int, int]]:
        try:
            book_name = input("Книга: ")
            vol = int(input("Том: "))
            chap = int(input("Глава: "))
            return book_name, vol, chap
        except Exception as e:
            print(f"Ошибка ввода: {e}")
            return None

    def main_menu(self):
        while True:
            print("\n" + "=" * 60)
            print("BOOKWEAVER CLI v2.1")
            print("=" * 60)
            print("ПРОЕКТ:")
            print("  1. Импорт книги (из файла)")
            print("  2. Экспорт книги (в .bw)")
            print("-" * 20)
            print("АВТО:")
            print("  3. Полный цикл генерации (Саммари -> Персы -> [Img] -> Сценарии)")
            print("-" * 20)
            print("РУЧНОЕ УПРАВЛЕНИЕ:")
            print("  4. Анализ персонажей (отдельно)")
            print("  5. Генерация саммари (отдельно)")
            print("  6. Генерация сценария главы (отдельно)")
            print("  7. TTS главы")
            print("  8. Генерация иллюстраций (ComfyUI) [UNSTABLE]")
            print("-" * 20)
            print("0. Выход")
            print("=" * 60)

            choice = input("Ваш выбор: ")

            if choice == '1': self.run_import_book()
            elif choice == '2': self.run_export_book()
            elif choice == '3': self.run_full_generation()
            elif choice == '4': self.run_character_analysis()
            elif choice == '5': self.run_summary_generation()
            elif choice == '6': self.run_scenario_generation()
            elif choice == '7': self.run_tts_synthesis()
            elif choice == '8': self.run_image_generation()
            elif choice == '0': break
            else: print("Неверный ввод.")


# ---------------------------------------------------------------------------
# Неинтерактивные команды
# ---------------------------------------------------------------------------

EXIT_OK, EXIT_ERROR, EXIT_INCOMPLETE, EXIT_NOT_FOUND = 0, 1, 2, 3


class CliError(Exception):
    def __init__(self, message: str, code: int = EXIT_ERROR):
        super().__init__(message)
        self.code = code


def _app():
    from main import Application
    from services.model_manager import ModelManager
    return Application(model_manager=ModelManager())


def _repo(book: str):
    from core import path_manager
    from core.book_repository import BookRepository
    if not (path_manager.get_book_output_dir(book) / "project.db").exists():
        raise CliError(f"Книга '{book}' не найдена (нет {path_manager.get_book_output_dir(book) / 'project.db'})", EXIT_NOT_FOUND)
    return BookRepository(book)


def _entries(repo, chapter: Optional[str] = None):
    from sqlmodel import select
    from core.data_models import ScenarioEntry
    with repo.get_session() as session:
        q = select(ScenarioEntry).order_by(ScenarioEntry.chapter_id, ScenarioEntry.order_index)
        if chapter:
            q = q.where(ScenarioEntry.chapter_id == chapter)
        return session.exec(q).all()


def _on_battery() -> bool:
    """Ноутбук выключался при генерации TTS на батарее (2026-11-11) — предупреждаем."""
    for ac in Path("/sys/class/power_supply").glob("A*/online"):
        try:
            return ac.read_text().strip() == "0"
        except OSError:
            return False
    return False


def _progress(p: float, stage: str, message: str):
    logger.info(f"[{p:.0%}] [{stage}] {message}")


# --- команды запуска ---------------------------------------------------------

def cmd_import(args) -> dict:
    path = Path(args.file)
    if not path.exists():
        raise CliError(f"Файл не найден: {path}", EXIT_NOT_FOUND)
    book_id = _app().import_book(path)
    return {"book": book_id}


STAGES = ("summary", "chars", "scenario", "speakers")


def cmd_run(args) -> dict:
    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    unknown = set(stages) - set(STAGES)
    if unknown:
        raise CliError(f"Неизвестные этапы: {', '.join(sorted(unknown))}. Доступны: {', '.join(STAGES)}")
    _repo(args.book)
    done = _app().run_full_cycle(args.book, skip_summary="summary" not in stages, skip_chars="chars" not in stages,
                          skip_scenario="scenario" not in stages, skip_speakers="speakers" not in stages,
                          max_chapters=args.max_chapters, progress_callback=_progress, force_scenario=args.force) or {}
    return {"book": args.book, "stages": stages, "max_chapters": args.max_chapters, "result": "ok",
            "scenario_skipped": done.get("scenario_skipped", []), "speakers": done.get("speakers", [])}


def cmd_catchup(args) -> dict:
    _repo(args.book)
    from pipelines.fast_catchup import FastCatchupPipeline
    if args.dry_run:
        plan = FastCatchupPipeline.plan(
            book_name=args.book,
            until_chapter=args.until_chapter,
            until_volume=args.until_volume,
            batch_max_words=args.batch_words,
            batch_max_chapters=args.batch_chapters,
            run_boundary_audit=not args.no_audit,
        )
        return {"book": args.book, "result": "ok", **plan}
    pipe = FastCatchupPipeline(_app().model_manager)
    res = pipe.run(
        book_name=args.book,
        until_chapter=args.until_chapter,
        until_volume=args.until_volume,
        batch_max_words=args.batch_words,
        batch_max_chapters=args.batch_chapters,
        run_boundary_audit=not args.no_audit,
        progress_callback=_progress,
    )
    return {"book": args.book, "result": "ok", **res}


def cmd_volumes(args) -> dict:
    from utils.volume_splitter import split_book_volumes
    _repo(args.book)
    if args.action != "split":
        raise CliError(f"Неизвестное действие volumes: {args.action}")
    try:
        return split_book_volumes(
            args.book,
            map_path=Path(args.map) if args.map else None,
            every=args.every,
            dry_run=args.dry_run,
            keep_ids=args.keep_ids,
        )
    except FileNotFoundError as e:
        raise CliError(str(e), code=EXIT_NOT_FOUND)
    except ValueError as e:
        raise CliError(str(e))


def cmd_tts(args) -> dict:
    _repo(args.book)
    if _on_battery():
        logger.warning("⚠️ Ноутбук на батарее: при полной нагрузке TTS он уже выключался. Подключите зарядку.")
    app, done = _app(), []
    for chapter_id in args.chapters:
        m = re.fullmatch(r"vol_(\d+)_chap_(\d+)", chapter_id)
        if not m:
            raise CliError(f"Глава задается как vol_<том>_chap_<номер>, получено: {chapter_id}")
        app.tts_pipeline.run(book_name=args.book, volume_num=int(m.group(1)), chapter_num=int(m.group(2)),
                             progress_callback=_progress)
        done.append(chapter_id)
    return {"book": args.book, "chapters": done, "result": "ok"}


def cmd_export(args) -> dict:
    _repo(args.book)
    archive = _app().export_book(args.book)
    if not archive:
        raise CliError("Экспорт не удался (см. логи)")
    return {"book": args.book, "archive": str(archive)}


def cmd_menu(args) -> dict:
    BookWeaverCLI(_app()).main_menu()
    return {}


# --- команды проверки ----------------------------------------------------------

def cmd_status(args) -> dict:
    from core import path_manager
    repo = _repo(args.book)
    book = repo.get_book()
    per_chapter = Counter(e.chapter_id for e in _entries(repo))
    from sqlmodel import select, func
    from core.data_models import Chapter
    with repo.get_session() as session:  # длину текста считаем в SQL: raw_text — ленивое поле
        lengths = dict(session.exec(select(Chapter.id, func.length(Chapter.raw_text))).all())
    chapters = []
    for c in repo.get_all_chapters():
        audio_dir = path_manager.get_chapter_audio_dir(args.book, c.id)
        chapters.append({
            "chapter": c.id, "title": c.title, "chars": lengths.get(c.id) or 0,
            "status": getattr(c.status, "value", c.status), "characters_state": c.characters_state,
            "entries": per_chapter.get(c.id, 0),
            "audio_files": len(list(audio_dir.glob("*.wav"))) if audio_dir.exists() else 0,
        })
    return {"book": args.book, "title": book.title if book else None,
            "book_status": getattr(book.status, "value", book.status) if book else None,
            "characters": len(repo.get_characters()), "chapters": chapters}


def cmd_inspect_voices(args) -> dict:
    from core.voices import resolve_voice, link_context
    from pipelines.speaker_resolution import chapter_links
    repo = _repo(args.book)
    config, chars = repo.load_manifest().config, repo.get_characters()
    names = {c.id: c.name for c in chars}
    entries = [e for e in _entries(repo, args.chapter) if e.type != "image" and (e.text or "").strip()]
    links_by_chapter = {}
    for link in chapter_links(repo, args.chapter):
        links_by_chapter.setdefault(link.chapter_id, []).append(link)
    contexts = {ch: link_context(links_by_chapter.get(ch, []), [e for e in entries if e.chapter_id == ch])
                for ch in {e.chapter_id for e in entries}}
    from pipelines.identity_links import identity_voices
    identity = identity_voices(repo)
    rows, revoice = Counter(), Counter()
    for e in entries:
        link, idx = contexts[e.chapter_id].get(e.speaker_name, (None, 0))
        v = resolve_voice(e.speaker_name, chars, config, speaker_id=e.speaker_id, link=link, extra_index=idx,
                          identity=identity, chapter_id=e.chapter_id)
        rows[(e.speaker_name or "Рассказчик", v.voice_id, v.source, v.exists, v.wanted, _link_note(link, names), v.via)] += 1
        if v.via and e.audio_file:
            # Озвучено до того, как связь начала менять голос: аудио звучит голосом персоны
            revoice[(e.chapter_id, e.speaker_name, v.voice_id)] += 1
    speakers = [{"speaker": k[0], "replicas": n, "voice": k[1], "source": k[2], "exists": k[3], "wanted": k[4],
                 "link": k[5], "identity": k[6]} for k, n in rows.most_common()]
    known_ids = {c.id for c in chars}
    stale = {str(k): v for k, v in config.character_voices.items() if k not in known_ids}
    return {"book": args.book, "chapter": args.chapter, "narrator_voice": config.default_narrator_voice,
            "speakers": speakers, "config_voices_without_character": stale,
            "revoice": [{"chapter": k[0], "speaker": k[1], "voice": k[2], "replicas": n} for k, n in sorted(revoice.items())]}


def cmd_inspect_emotions(args) -> dict:
    from core.data_models import EMOTION_LABELS
    repo = _repo(args.book)
    labels, chapters = Counter(), {}
    for e in _entries(repo, args.chapter):
        if e.type == "image" or not (e.text or "").strip():
            continue
        ch = chapters.setdefault(e.chapter_id, Counter(replicas=0, with_pauses=0, with_old_tags=0, tts_text_differs=0))
        label = (e.instruct_prompt or "neutral").strip()
        labels[label if label in EMOTION_LABELS else "(свободный текст, старый формат)"] += 1
        tts = e.tts_text or ""
        ch["replicas"] += 1
        ch["with_old_tags"] += "<|" in tts
        ch["with_pauses"] += "\n\n" in tts
        # tts_text должен быть тем же текстом плюс паузы: сравниваем без пробелов и переносов
        if tts and re.sub(r"\s+|<\|[^|]*\|>", "", tts) != re.sub(r"\s+", "", e.text):
            ch["tts_text_differs"] += 1
            if args.examples and len(ch.setdefault("_examples", [])) < args.examples:
                ch["_examples"].append({"text": e.text, "tts_text": tts})
    out = {}
    for chapter, c in chapters.items():
        out[chapter] = {k: v for k, v in c.items()}
    return {"book": args.book, "labels": dict(labels.most_common()), "chapters": out}


def cmd_inspect_coverage(args) -> dict:
    from core import path_manager
    from tools.audit_scenario_coverage import audit_sqlite, diagnose
    _repo(args.book)
    rows = audit_sqlite(path_manager.get_book_output_dir(args.book))
    if args.chapter:
        rows = [r for r in rows if r["chapter"] == args.chapter]
    for r in rows:
        r["diagnosis"] = diagnose(r, args.threshold)
    return {"book": args.book, "threshold": args.threshold, "chapters": rows}


def _link_note(link, names: dict) -> str:
    if link is None:
        return ""
    if link.kind == "character":
        return f"{names.get(link.character_id, '?')} ({link.status}, {link.confidence}{', скрыт' if link.identity_hidden else ''})"
    return f"массовка {link.gender or '?'}/{link.age_group or '?'} [{link.person_key}] ({link.status})"


def cmd_inspect_links(args) -> dict:
    from pipelines.speaker_resolution import chapter_links
    repo = _repo(args.book)
    names = {c.id: c.name for c in repo.get_characters()}
    order = {c.id: c.order_index for c in repo.get_all_chapters()}
    rows = []
    for l in sorted(chapter_links(repo, args.chapter), key=lambda l: (order.get(l.chapter_id, 0), l.speaker_label)):
        rows.append({"chapter": l.chapter_id, "label": l.speaker_label, "kind": l.kind,
                     "target": names.get(l.character_id, "?") if l.kind == "character"
                     else f"{l.gender or '?'}/{l.age_group or '?'}",
                     "person_key": l.person_key, "confidence": l.confidence, "hidden": l.identity_hidden,
                     "status": l.status, "evidence": l.evidence})
    return {"book": args.book, "links": rows}


def cmd_link(args) -> dict:
    from pipelines import speaker_resolution as sr
    repo = _repo(args.book)
    if args.action == "resolve":
        done_statuses = {"scenario_ready", "audio_ready", "tts_ready", "completed"}
        chapters = [c.id for c in repo.get_all_chapters()
                    if getattr(c.status, "value", c.status) in done_statuses and (not args.chapter or c.id == args.chapter)]
        if getattr(args, "recheck", False):
            recheck_chaps = set(sr.recheck_candidates(repo, args.chapter))
            chapters = [ch for ch in chapters if ch in recheck_chaps]
        if args.chapter and not chapters:
            raise CliError(f"Глава {args.chapter} не найдена или у нее нет готового сценария", EXIT_NOT_FOUND)
        pipeline = sr.SpeakerResolutionPipeline(_app().model_manager)
        return {"book": args.book, "action": "resolve", "recheck": getattr(args, "recheck", False),
                "chapters": [pipeline.run(args.book, ch, force=args.force, recheck=getattr(args, "recheck", False))
                             for ch in chapters]}
    if args.action == "auto":
        confirmed = sr.auto_confirm(args.book, args.chapter)
        return {"book": args.book, "action": "auto",
                "confirmed": [{"chapter": l.chapter_id, "label": l.speaker_label} for l in confirmed]}
    if not (args.chapter and args.label):
        raise CliError("confirm/reject: нужны --chapter и --label")
    try:
        link = sr.set_status(args.book, args.chapter, args.label,
                             "confirmed" if args.action == "confirm" else "rejected")
    except KeyError as e:
        raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
    return {"book": args.book, "action": args.action, "chapter": link.chapter_id, "label": link.speaker_label,
            "status": link.status}


def cmd_identity(args) -> dict:
    from pipelines import identity_links as il
    repo = _repo(args.book)
    spoilers = getattr(args, "spoilers", False)
    blind = not spoilers

    if args.action == "suggest":
        auto_confirm = not getattr(args, "no_auto_confirm", False)
        counts = il.IdentitySuggestPipeline(_app().model_manager).run(
            args.book, scan=not args.no_scan, dedup=not args.no_dedup,
            rescore=args.rescore, auto_confirm=auto_confirm
        )
        out = {"book": args.book, "action": "suggest", **counts}
        if getattr(args, "verify", False):
            from pipelines.identity_verifier import IdentityVerifierPipeline
            out["verify"] = IdentityVerifierPipeline(_app().model_manager).run(
                args.book, max_steps=getattr(args, "max_steps", 4), dry_run=getattr(args, "dry_run", False)
            )
        out["links"] = il.list_links(repo, args.all, blind=blind)
        return out
    if args.action == "verify":
        from pipelines.identity_verifier import IdentityVerifierPipeline
        res = IdentityVerifierPipeline(_app().model_manager).run(
            args.book,
            link_prefix=args.id,
            max_volume=getattr(args, "max_volume", None),
            max_steps=getattr(args, "max_steps", 4),
            dry_run=getattr(args, "dry_run", False),
        )
        return {"action": "verify", "blind": blind, **res}
    if args.action == "list":
        return {"book": args.book, "action": "list", "links": il.list_links(repo, args.all, blind=blind)}
    if args.action == "reveal":
        if not args.id:
            raise CliError("reveal: нужен --id (из identity list)")
        try:
            link_info = il.reveal_link(repo, args.id)
            return {"book": args.book, "action": "reveal", "link": link_info}
        except KeyError as e:
            raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
    if args.action == "check":
        tts = _app().model_manager.get_tts_service()
        return {"action": "check", **il.check_identity_guardrails(args.book, tts_client=getattr(tts, "tts_client", None))}
    if args.action == "scope" and not args.chapters:
        done = il.update_scopes(repo, _app().model_manager.get_llm_service('character_analyzer'),
                                prefix=args.id, force=bool(args.id))
        ids = {d["id"] for d in done}
        return {"book": args.book, "action": "scope", "links": [r for r in il.list_links(repo, True, blind=blind) if r["id"] in ids]}
    try:
        if args.action == "add":
            if not (args.persona and args.true and args.relation):
                raise CliError("add: нужны --persona, --true и --relation")
            link = il.add_human_link(args.book, args.persona, args.true, args.relation,
                                      args.revealed_in, shift=args.shift)
        elif not args.id:
            raise CliError(f"{args.action}: нужен --id (из identity list)")
        elif args.action == "scope":
            link = il.set_scope(args.book, args.id, [c.strip() for c in args.chapters.split(",") if c.strip()])
        elif args.action in ("policy", "voice"):
            if not args.voice and args.shift is None:
                raise CliError(f"{args.action}: укажите --shift (+0.75, -0.5) или --voice")
            link = il.set_voice(args.book, args.id, policy=args.voice, shift=args.shift)
        else:
            link = il.set_status(args.book, args.id, "confirmed" if args.action == "confirm" else "rejected")
    except KeyError as e:
        raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
    return {"book": args.book, "action": args.action, "links": [r for r in il.list_links(repo, include_all=True, blind=blind)
                                                                 if r["id"] == str(link.id)[:8]]}


def cmd_cast(args) -> dict:
    if args.action != "generics":
        _repo(args.book)
    if args.action == "profile":
        from pipelines.casting import CastingPipeline
        return {"book": args.book, "action": "profile",
                **CastingPipeline(_app().model_manager).run(args.book, names=args.character or None, force=args.force)}
    from pipelines import casting as cp
    changes = {k: v for k, v in {"age": args.age, "gender": args.gender, "pitch": args.pitch,
                                 "timbre": args.timbre, "pace": args.pace, "manner": args.manner}.items() if v is not None}
    one = args.character[0] if args.character and len(args.character) == 1 else None
    if args.action == "pick":
        if not (one and args.variant):
            raise CliError("cast pick: нужны один --character и --variant")
        try:
            return {"book": args.book, "action": "pick", **cp.pick_candidate(args.book, one, args.variant)}
        except KeyError as e:
            raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
        except ValueError as e:
            raise CliError(str(e))
    if args.action == "set":
        if not one:
            raise CliError("cast set: нужен ровно один --character")
        if not changes:
            raise CliError("cast set: укажите хотя бы одно поле (--age, --pitch, --timbre, --pace, --manner, --gender)")
        try:
            return {"book": args.book, "action": "set", **cp.update_profile(args.book, args.character[0], changes)}
        except KeyError as e:
            raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
        except ValueError as e:
            raise CliError(str(e))
    tts = _app().model_manager.get_tts_service()
    if not tts.tts_client.check_health():
        raise CliError("Сервер озвучки недоступен (tools/qwen_tts_server, порт 9233)")
    if _on_battery():
        logger.warning("⚠️ Ноутбук на батарее: VoiceDesign грузит все ядра. Подключите зарядку.")
    if args.action == "compare":
        if not (one and args.reference):
            raise CliError("cast compare: нужны один --character и --reference <клип>")
        if not Path(args.reference).exists():
            raise CliError(f"Нет файла {args.reference}", EXIT_NOT_FOUND)
        return {"book": args.book, "action": "compare", **cp.compare_to_reference(args.book, tts, one, args.reference)}
    if args.action == "distinct":
        return {"action": "distinct", **cp.cast_distinctness(args.book, tts)}
    if args.action == "design" and args.variant:
        if not one:
            raise CliError("cast design --variant: нужен ровно один --character")
        try:
            return {"book": args.book, "action": "candidate", **cp.design_candidate(args.book, tts, one, args.variant, changes)}
        except KeyError as e:
            raise CliError(str(e.args[0]), EXIT_NOT_FOUND)
    if args.action == "design":
        return {"book": args.book, "action": "design",
                **cp.design_voices(args.book, tts, names=args.character or None, redo=args.force)}
    if args.action == "generics":
        return {"action": "generics", **cp.design_generic_extras(tts, redo=args.force)}
    raise CliError(f"Неизвестное действие: {args.action}")


def cmd_inspect_casting(args) -> dict:
    repo = _repo(args.book)
    rows = []
    for c in repo.get_characters():
        vc = c.voice_casting or {}
        p = vc.get("profile")
        if not p:
            continue
        rows.append({"name": c.name, "status": vc.get("status"), "voice": c.voice_base or vc.get("voice_id", ""),
                     "gender": p["gender"], "age": p["age"], "pitch": p["pitch"], "timbre": p["timbre"],
                     "pace": p["pace"], "manner": p["manner"], "distinct_from": p.get("distinct_from", ""),
                     "f0": vc.get("f0"), "instruct": (vc.get("instructs") or [""])[0]})
    return {"book": args.book, "casting": rows}


def _q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def _llm_rows(repo, chapter=None):
    from sqlmodel import select
    from core.data_models import LLMMetric
    with repo.get_session() as session:
        q = select(LLMMetric).order_by(LLMMetric.timestamp)
        if chapter:
            q = q.where(LLMMetric.chapter_id == chapter)
        return session.exec(q).all()


def cmd_inspect_cost(args) -> dict:
    """Деньги, токены и время LLM по этапам и главам (llmmetric)."""
    repo = _repo(args.book)
    rows = _llm_rows(repo, args.chapter)

    def agg(items):
        costs = [r.cost_usd for r in items if r.cost_usd is not None]
        return {"calls": len(items), "errors": sum(r.status != "success" for r in items),
                "input": sum(r.input_tokens for r in items), "cached": sum(r.cached_tokens or 0 for r in items),
                "output": sum(r.output_tokens for r in items), "reasoning": sum(r.reasoning_tokens or 0 for r in items),
                "cost_usd": round(sum(costs), 4), "cost_unknown": len(items) - len(costs),
                "seconds": round(sum(r.latency_ms for r in items) / 1000)}

    by_stage, by_chapter = {}, {}
    for r in rows:
        by_stage.setdefault(r.prompt_type, []).append(r)
        by_chapter.setdefault(r.chapter_id or "книга", []).append(r)
    order = {c.id: c.order_index for c in repo.get_all_chapters()}
    return {"book": args.book, "chapter": args.chapter, "total": agg(rows),
            "stages": sorted(({"stage": k, **agg(v)} for k, v in by_stage.items()), key=lambda x: -x["cost_usd"]),
            "chapters": sorted(({"chapter": k, **agg(v)} for k, v in by_chapter.items()),
                               key=lambda x: order.get(x["chapter"], -1))}


def cmd_inspect_timeline(args) -> dict:
    """Где уходит время: самые долгие вызовы, повторы (429, таймауты), ошибки, счетчики событий."""
    from datetime import datetime
    from sqlmodel import select
    from core.data_models import MetricCounter
    repo = _repo(args.book)
    rows = _llm_rows(repo, args.chapter)
    fmt = lambda r: {"when": datetime.fromtimestamp(r.timestamp).strftime("%m-%d %H:%M"), "chapter": r.chapter_id or "книга",
                     "stage": r.prompt_type, "seconds": round(r.latency_ms / 1000), "attempts": r.attempts,
                     "status": r.status, "error": (r.error_message or "")[:80]}
    with repo.get_session() as session:
        q = select(MetricCounter)
        if args.chapter:
            q = q.where(MetricCounter.chapter_id == args.chapter)
        counters = [{"chapter": c.chapter_id, "counter": c.counter_name, "value": c.value} for c in session.exec(q).all()]
    return {"book": args.book, "chapter": args.chapter,
            "slowest": [fmt(r) for r in sorted(rows, key=lambda r: -r.latency_ms)[:args.top]],
            "retried": [fmt(r) for r in rows if (r.attempts or 1) > 1],
            "errors": [fmt(r) for r in rows if r.status != "success"],
            "counters": sorted(counters, key=lambda c: (c["chapter"], c["counter"]))}


def cmd_inspect_audio(args) -> dict:
    """Озвучка: длительность, скорость синтеза, CER, повторы, принятые лучшие попытки (audiometric)."""
    import config
    from sqlmodel import select
    from core.data_models import AudioMetric
    repo = _repo(args.book)
    with repo.get_session() as session:
        q = select(AudioMetric).order_by(AudioMetric.timestamp)
        if args.chapter:
            q = q.where(AudioMetric.chapter_id == args.chapter)
        latest = {}
        for m in session.exec(q).all():  # перегенерированная реплика — берем последнюю запись
            latest[(m.chapter_id, m.entry_id)] = m
    threshold = config.TTS_CER_THRESHOLD

    def agg(items):
        ok = [m for m in items if m.status == "success"]
        cers = [m.cer for m in ok]
        audio = sum(m.audio_duration_ms for m in ok) / 1000
        synth = sum(m.synthesis_latency_ms for m in items) / 1000
        return {"lines": len(items), "ok": len(ok), "failed": len(items) - len(ok),
                "retried": sum(m.attempts > 1 for m in items),
                "best_attempt_kept": sum(m.cer > threshold for m in ok),
                "audio_min": round(audio / 60, 1), "synth_min": round(synth / 60, 1),
                "rtf": round(synth / audio, 1) if audio else None,
                "cer_median": round(_q(cers, 0.5), 3) if cers else None,
                "cer_p90": round(_q(cers, 0.9), 3) if cers else None,
                "cer_max": round(max(cers), 3) if cers else None}

    items = list(latest.values())
    by_ch, by_sp = {}, {}
    for m in items:
        by_ch.setdefault(m.chapter_id, []).append(m)
        by_sp.setdefault(m.speaker, []).append(m)
    worst = sorted((m for m in items if m.status == "success"), key=lambda m: -m.cer)[:5]
    return {"book": args.book, "chapter": args.chapter, "cer_threshold": threshold, "total": agg(items),
            "chapters": [{"chapter": k, **agg(v)} for k, v in sorted(by_ch.items())],
            "speakers": sorted(({"speaker": k, **agg(v)} for k, v in by_sp.items()), key=lambda x: -x["lines"]),
            "worst": [{"chapter": m.chapter_id, "speaker": m.speaker, "cer": round(m.cer, 3), "attempts": m.attempts,
                       "entry_id": m.entry_id} for m in worst]}


def cmd_inspect_characters(args) -> dict:
    from core.voices import resolve_voice
    repo = _repo(args.book)
    config, chars = repo.load_manifest().config, repo.get_characters()
    replicas = Counter(e.speaker_name for e in _entries(repo, args.chapter))
    rows = []
    for c in chars:
        v = resolve_voice(c.name, chars, config, speaker_id=c.id)
        rows.append({"name": c.name, "aliases": c.aliases, "gender": getattr(c.gender, "value", c.gender),
                     "role": getattr(c.role_tier, "value", c.role_tier), "chapters": len(c.chapter_mentions or {}),
                     "replicas": replicas.get(c.name, 0), "voice_profile": c.voice_profile or "",
                     "voice": v.voice_id, "voice_source": v.source, "wanted": v.wanted})
    rows.sort(key=lambda r: (-r["replicas"], -r["chapters"], r["name"]))
    return {"book": args.book, "characters": rows}


# --- вывод для человека ----------------------------------------------------------

def _table(rows: list[dict], columns: list[str]) -> str:
    if not rows:
        return "(пусто)"
    cells = [[str("" if r.get(c) is None else r.get(c)) for c in columns] for r in rows]
    widths = [min(max(len(c), *(len(row[i]) for row in cells)), 60) for i, c in enumerate(columns)]
    line = lambda vals: "  ".join(v[:w].ljust(w) for v, w in zip(vals, widths))
    return "\n".join([line(columns), line(["-" * w for w in widths])] + [line(r) for r in cells])


def _human(command: str, result: dict) -> str:
    if command == "status":
        head = f"{result['title']} [{result['book_status']}], персонажей: {result['characters']}"
        return head + "\n" + _table(result["chapters"], ["chapter", "chars", "status", "characters_state", "entries", "audio_files"])
    if command == "voices":
        out = [f"Рассказчик: {result['narrator_voice']}",
               _table([{**s, "exists": "да" if s["exists"] else "НЕТ ФАЙЛА"} for s in result["speakers"]],
                      ["speaker", "replicas", "voice", "source", "exists", "wanted", "link", "identity"])]
        if result.get("revoice"):
            out += ["\nУже озвучено другим голосом (связь личностей меняет голос) — нужна переозвучка:",
                    _table(result["revoice"], ["chapter", "speaker", "voice", "replicas"])]
        if result["config_voices_without_character"]:
            out.append(f"В config.character_voices есть голоса для несуществующих персонажей: {result['config_voices_without_character']}")
        return "\n".join(out)
    if command == "emotions":
        rows = [{"chapter": ch, **{k: v for k, v in c.items() if not k.startswith("_")}} for ch, c in result["chapters"].items()]
        out = [f"Метки: {result['labels']}",
               _table(rows, ["chapter", "replicas", "with_pauses", "with_old_tags", "tts_text_differs"])]
        for ch, c in result["chapters"].items():
            for ex in c.get("_examples", []):
                out.append(f"\n[{ch}] text:     {ex['text']!r}\n[{ch}] tts_text: {ex['tts_text']!r}")
        return "\n".join(out)
    if command == "coverage":
        rows = [{**r, "coverage": f"{r['coverage']:.0%}" if r["coverage"] is not None else "—",
                 "max_gap": f"{r['max_gap_share']:.0%}"} for r in result["chapters"]]
        return _table(rows, ["chapter", "status", "entries", "dialogue", "coverage", "max_gap", "diagnosis"])
    if command == "cost":
        t = result["total"]
        head = (f"Всего: {t['calls']} вызовов, ${t['cost_usd']}"
                + (f" (+{t['cost_unknown']} без цены)" if t["cost_unknown"] else "")
                + f", {t['seconds'] // 60} мин, токены in {t['input']} (кэш {t['cached']}) / out {t['output']} (reasoning {t['reasoning']})")
        cols = ["calls", "errors", "cost_usd", "cost_unknown", "seconds", "input", "cached", "output", "reasoning"]
        return "\n\n".join([head, _table(result["stages"], ["stage"] + cols), _table(result["chapters"], ["chapter"] + cols)])
    if command == "timeline":
        cols = ["when", "chapter", "stage", "seconds", "attempts", "status", "error"]
        out = ["Самые долгие вызовы:", _table(result["slowest"], cols)]
        if result["retried"]:
            out += ["\nС повторами (429, таймауты):", _table(result["retried"], cols)]
        if result["errors"]:
            out += ["\nОшибки:", _table(result["errors"], cols)]
        if result["counters"]:
            out += ["\nСчетчики событий:", _table(result["counters"], ["chapter", "counter", "value"])]
        return "\n".join(out)
    if command == "audio":
        cols = ["lines", "ok", "failed", "retried", "best_attempt_kept", "audio_min", "synth_min", "rtf",
                "cer_median", "cer_p90", "cer_max"]
        t = result["total"]
        head = (f"Всего: {t['lines']} реплик, {t['audio_min']} мин аудио за {t['synth_min']} мин (RTF {t['rtf']}), "
                f"порог CER {result['cer_threshold']}")
        out = [head, _table(result["chapters"], ["chapter"] + cols), "", _table(result["speakers"], ["speaker"] + cols)]
        if result["worst"]:
            out += ["\nХудшие по CER:", _table(result["worst"], ["chapter", "speaker", "cer", "attempts", "entry_id"])]
        return "\n".join(out)
    if command == "casting":
        out = [_table(result["casting"], ["name", "status", "voice", "gender", "age", "pitch", "timbre", "pace", "manner", "f0"])]
        for r in result["casting"]:
            out.append(f"\n{r['name']}: {r['instruct']}\n   отличие: {r['distinct_from']}")
        return "\n".join(out)
    if command == "links":
        rows = [{**r, "hidden": "да" if r["hidden"] else ""} for r in result["links"]]
        return _table(rows, ["chapter", "label", "kind", "target", "person_key", "confidence", "hidden", "status", "evidence"])
    if command == "identity":
        if result.get("action") == "reveal":
            r = result["link"]
            out = [
                "⚠️ [СПОЙЛЕР РАСКРЫТ] Связь личностей:",
                f"ID: {r['id']}",
                f"Маска (персона): {r['persona']}",
                f"Истинная личность: {r['true']}",
                f"Тип связи: {r['relation']}",
                f"Глава раскрытия: {r['revealed_in'] or 'не указана'}",
                f"Уверенность: {r['confidence']}",
                f"Статус: {r['status']}",
                f"Политика голоса: {r['voice_policy']}{' (' + r['shift'] + ')' if r['shift'] else ''}",
            ]
            if r.get("evidence"):
                out.append("\nДоказательства из текста:")
                out += [f"  - {e}" for e in r["evidence"].split(" | ")]
            return "\n".join(out)

        if "checks" in result:
            from pipelines import identity_links as il
            out = [f"Проверка guardrail схожести масок (коридор [{il.IDENTITY_SIMILARITY_MIN}, {il.IDENTITY_SIMILARITY_MAX}]):",
                   _table(result["checks"], ["id", "persona", "true", "shift", "similarity", "status"])]
            return "\n".join(out)
        if result.get("action") == "verify":
            blind = result.get("blind", True)
            dry = " [DRY-RUN]" if result.get("dry_run") else ""
            head = (f"RAG-верификация{dry}: проверено {result['checked']} "
                    f"(confirmed: {result['confirmed']}, dismissed: {result['dismissed']}, unsure: {result['unsure']})\n")
            rows = []
            for o in result.get("outcomes", []):
                rows.append({
                    "id": o["id"],
                    "persona": o["persona"],
                    "true": "[🔒 Скрыто]" if blind else o["true"],
                    "relation": o["relation"],
                    "decision": o["decision"],
                    "steps": o["steps"],
                })
            out = [head + _table(rows, ["id", "persona", "true", "relation", "decision", "steps"])]
            if not blind:
                for o in result.get("outcomes", []):
                    out.append(f"\n[{o['id']}] {o['persona']} → {o['true']} ({o['decision']}, {o['steps']}ш)")
                    if o.get("summary"):
                        out.append(f"  итог: {o['summary']}")
                    if o.get("evidence_for"):
                        out.append(f"  за: {o['evidence_for']}")
                    if o.get("evidence_against"):
                        out.append(f"  против: {o['evidence_against']}")
            elif rows:
                out.append("\n💡 Включен слепой режим. Для просмотра цитат и аргументов добавьте --spoilers")
            return "\n".join(out)
        head = ""
        if result.get("action") == "suggest":
            auto_conf = result.get('auto_confirmed', 0)
            auto_str = f", авто-подтверждено: {auto_conf}" if auto_conf else ""
            head = (f"Найдено по secret-фактам: {result['scanned']}, оценено пар: {result['scored']} "
                    f"(перепроверено судьей: {result['judged']}){auto_str}, предложено: {result['suggested']}, "
                    f"отсеяно: {result['dismissed']}\n")
        # Доводы длинные и многострочные — в таблице их обрезало бы до 60 символов, поэтому отдельно и целиком
        out = [head + _table(result["links"], ["id", "persona", "true", "relation", "revealed_in", "chapters",
                                               "confidence", "status", "source", "voice_policy", "shift", "sim"])]
        for r in result["links"]:
            if r["evidence"]:
                out.append(f"\n[{r['id']}] {r['persona']} → {r['true']}")
                out += [f"  - {e}" for e in r["evidence"].split(" | ")]

        if any(r.get("is_blind") for r in result.get("links", [])):
            out.append("\n💡 Включен слепой режим (спойлер-щит). Чтобы увидеть детали: cli.py identity reveal <книга> --id <id> или используйте флаг --spoilers")

        return "\n".join(out)
    if command == "characters":
        return _table(result["characters"], ["name", "gender", "role", "chapters", "replicas", "voice", "voice_source", "wanted", "voice_profile"])
    if command == "volumes":
        dry = " [DRY-RUN]" if result.get("dry_run") else ""
        mode = result.get("mode", "full")
        head = (
            f"Переразметка томов '{result['book']}'{dry} (режим: {mode}): "
            f"{result['volumes_count']} том(ов), глав: {result['total_chapters']}, "
            f"изменено volume_num: {result['changed_volume']}, "
            f"ID: {result['changed_ids']}, файлов перенесено: {result['files_moved']}\n"
        )
        rows = [
            {
                "volume": r["volume"],
                "title": r.get("title") or "—",
                "range": f"{r['from_chapter']}..{r['to_chapter']}",
                "chapters": r["chapters"],
                "story": r["story_chapters"],
            }
            for r in result.get("volumes", [])
        ]
        out = [head + _table(rows, ["volume", "title", "range", "chapters", "story"])]
        if mode == "volume_only":
            out.append("\nℹ️ Книга уже содержит данные анализа — Chapter.id сохранены без изменений (обновлены только volume_num и названия томов).")
        return "\n".join(out)
    return json.dumps(result, ensure_ascii=False, indent=2, default=str)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="результат в stdout как JSON")
    common.add_argument("-v", "--verbose", action="store_true", help="подробные логи (DEBUG) в stderr")

    parser = argparse.ArgumentParser(prog="cli.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", parents=[common], help="импорт книги из файла (.epub/.txt)")
    p.add_argument("file"); p.set_defaults(func=cmd_import)

    p = sub.add_parser("volumes", parents=[common], help="переразметка томов книги (для веб-новелл без томов)")
    p.add_argument("action", choices=["split"])
    p.add_argument("book")
    p.add_argument("--map", default=None, help="JSON-файл с картой томов ([{volume, from, to, title?}, ...])")
    p.add_argument("--every", type=int, default=None, help="нарезать на тома по N сюжетных глав")
    p.add_argument("--dry-run", action="store_true", help="показать план разбиения без изменения БД и файлов")
    p.add_argument("--keep-ids", action="store_true", help="не менять Chapter.id, обновить только volume_num и названия томов")
    p.set_defaults(func=cmd_volumes)

    p = sub.add_parser("run", parents=[common], help="этапы анализа: summary, chars, scenario, speakers")
    p.add_argument("book")
    p.add_argument("--stages", default="summary,chars,scenario,speakers", help="через запятую (по умолчанию все)")
    p.add_argument("--max-chapters", type=int, default=None, help="обработать главы с начала книги до N-й включительно (включая уже готовые и catchup-главы)")
    p.add_argument("--force", action="store_true",
                   help="переделать сценарии готовых глав с нуля (у озвученных аудио отвяжется от реплик)")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("catchup", parents=[common], help="быстрый прогрев базы знаний до закладки K (главы 1..K)")
    p.add_argument("book")
    p.add_argument("--until-chapter", default=None, help="ID последней главы быстрого прогрева (напр. vol_2_chap_22)")
    p.add_argument("--until-volume", type=int, default=None, help="номер последнего тома быстрого прогрева (включительно)")
    p.add_argument("--batch-words", type=int, default=18_000, help="целевой размер батча в словах (по умолчанию 18000)")
    p.add_argument("--batch-chapters", type=int, default=25, help="максимум глав в одном батче (по умолчанию 25)")
    p.add_argument("--no-audit", action="store_true", help="пропустить аудит плейсхолдеров и связей личностей на границе K")
    p.add_argument("--dry-run", action="store_true", help="показать план батчей и оценку стоимости/времени без вызовов LLM")
    p.set_defaults(func=cmd_catchup)

    p = sub.add_parser("tts", parents=[common], help="озвучка глав")
    p.add_argument("book"); p.add_argument("chapters", nargs="+", help="vol_1_chap_1 ...")
    p.set_defaults(func=cmd_tts)

    p = sub.add_parser("export", parents=[common], help="экспорт в .bw для мобилки")
    p.add_argument("book"); p.set_defaults(func=cmd_export)

    p = sub.add_parser("status", parents=[common], help="главы, этапы, реплики, аудио")
    p.add_argument("book"); p.set_defaults(func=cmd_status)

    p = sub.add_parser("menu", parents=[common], help="старое интерактивное меню")
    p.set_defaults(func=cmd_menu)

    p = sub.add_parser("inspect", help="проверка данных книги")
    isub = p.add_subparsers(dest="what", required=True)
    for name, func, help_ in [("voices", cmd_inspect_voices, "кто каким голосом озвучивается и почему"),
                              ("emotions", cmd_inspect_emotions, "метки эмоций, паузы, старые теги"),
                              ("coverage", cmd_inspect_coverage, "покрытие текста главы сценарием"),
                              ("characters", cmd_inspect_characters, "персонажи, профиль голоса, назначенный голос"),
                              ("links", cmd_inspect_links, "кто стоит за подписями без имени: связи и массовка"),
                              ("casting", cmd_inspect_casting, "профили голосов от кастинга и описания для VoiceDesign"),
                              ("cost", cmd_inspect_cost, "деньги, токены и время LLM по этапам и главам"),
                              ("timeline", cmd_inspect_timeline, "самые долгие вызовы LLM, повторы, ошибки, счетчики"),
                              ("audio", cmd_inspect_audio, "озвучка: длительность, RTF, CER, повторы, по говорящим")]:
        ip = isub.add_parser(name, parents=[common], help=help_)
        ip.add_argument("book"); ip.add_argument("--chapter", help="только эта глава (vol_1_chap_1)")
        ip.set_defaults(func=func)
        if name == "emotions":
            ip.add_argument("--examples", type=int, default=0, help="показать N примеров, где tts_text отличается от текста")
        if name == "coverage":
            ip.add_argument("--threshold", type=float, default=0.90)
        if name == "timeline":
            ip.add_argument("--top", type=int, default=10, help="сколько самых долгих вызовов показать")

    p = sub.add_parser("link", parents=[common], help="связи подписей с персонажами: resolve, confirm, reject, auto")
    p.add_argument("action", choices=["resolve", "confirm", "reject", "auto"])
    p.add_argument("book")
    p.add_argument("--chapter", help="vol_1_chap_4")
    p.add_argument("--label", help="подпись говорящего, например 'Красавец-евнух'")
    p.add_argument("--force", action="store_true", help="resolve: переспросить LLM о неподтвержденных связях")
    p.add_argument("--recheck", action="store_true", help="resolve: перепроверить только подписи extra/неуверенные с учетом новых персонажей")
    p.set_defaults(func=cmd_link)

    p = sub.add_parser("identity", parents=[common], help="связи личностей: suggest, verify, list, reveal, confirm, reject, policy, voice, scope, add, check")
    p.add_argument("action", choices=["suggest", "verify", "list", "reveal", "confirm", "reject", "policy", "voice", "scope", "add", "check"])
    p.add_argument("book")
    p.add_argument("--id", help="начало id связи из identity list")
    p.add_argument("--all", action="store_true", help="list/suggest: показать и отсеянные/отклоненные")
    p.add_argument("--spoilers", action="store_true", help="list/suggest/confirm: показать истинные имена и сюжетные спойлеры (по умолчанию включен слепой режим)")
    p.add_argument("--no-auto-confirm", action="store_true", help="suggest: отключить автоматическое подтверждение при уверенности >= 0.95")
    p.add_argument("--no-scan", action="store_true", help="suggest: без поиска по secret-фактам, только оценить кандидатов")
    p.add_argument("--no-dedup", action="store_true", help="suggest: без поиска дубликатов базы по паттернам и фактам")
    p.add_argument("--rescore", action="store_true", help="suggest: переоценить уже оцененные (кроме решений человека)")
    p.add_argument("--verify", action="store_true", help="suggest: сразу допроверить спорные suggested-связи через RAG-судью")
    p.add_argument("--dry-run", action="store_true", help="verify: не менять статусы в БД, только показать вердикты RAG-судьи")
    p.add_argument("--max-steps", type=int, default=4, help="verify: максимум шагов ReAct-судьи на одну связь (по умолчанию 4)")
    p.add_argument("--max-volume", type=int, default=None, help="verify: ограничить поиск FTS5 главами не позже указанного тома")
    p.add_argument("--voice", choices=["separate", "shared", "switch_after_reveal"], help="policy/voice")
    p.add_argument("--shift", type=float, help="voice/add: сдвиг высоты в полутонах (+0.75, -0.5) для похожих голосов")
    p.add_argument("--chapters", help="scope: главы подмены через запятую (без --chapters — определить LLM)")
    p.add_argument("--persona", help="add: кем выступает (маска, двойник, тело)")
    p.add_argument("--true", help="add: кто на самом деле")
    p.add_argument("--relation", choices=["same_person", "impersonation", "possession", "duplicate"], help="add")
    p.add_argument("--revealed-in", help="add: глава раскрытия, vol_4_chap_14")
    p.set_defaults(func=cmd_identity)

    p = sub.add_parser("cast", parents=[common], help="кастинг голосов: profile (LLM), design (голоса), generics (массовка)")
    p.add_argument("action", choices=["profile", "set", "design", "pick", "compare", "distinct", "generics"])
    p.add_argument("--reference", help="compare: клип голоса, с которым сравнивать (wav/mp3)")
    p.add_argument("--variant", help="design: сделать кандидата <voice>__<variant> с правками профиля; pick: выбрать его")
    p.add_argument("book", nargs="?", default="", help="для generics не нужна")
    p.add_argument("--character", action="append", help="только этот персонаж (можно несколько раз)")
    p.add_argument("--force", action="store_true", help="profile: переспросить; design/generics: пересоздать (кроме уже озвученных)")
    p.add_argument("--age", type=int, help="set: возраст голоса")
    p.add_argument("--gender", choices=["male", "female"], help="set")
    p.add_argument("--pitch", choices=["low", "medium-low", "medium", "medium-high", "high"], help="set")
    p.add_argument("--timbre", help="set: по-английски, 'warm, slightly husky'")
    p.add_argument("--pace", choices=["slow", "moderate", "fast"], help="set")
    p.add_argument("--manner", help="set: по-английски, 'dry, precise'")
    p.set_defaults(func=cmd_cast)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(console_stream=sys.stderr, console_level=logging.DEBUG if args.verbose else logging.INFO)
    from core.errors import PipelineIncompleteError
    try:
        if args.command == "menu":
            result = args.func(args)
        else:
            # Пайплайны и конвертер местами пишут print(); stdout держим только под итог/JSON.
            with redirect_stdout(sys.stderr):
                result = args.func(args)
    except CliError as e:
        logger.error(str(e))
        if args.json:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return e.code
    except PipelineIncompleteError as e:
        logger.error(str(e))
        if args.json:
            print(json.dumps({"error": str(e), "failed": getattr(e, "failed", {})}, ensure_ascii=False, default=str))
        return EXIT_INCOMPLETE
    except Exception as e:
        logger.exception(f"Ошибка: {e}")
        if args.json:
            print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return EXIT_ERROR
    if result:
        command = args.what if args.command == "inspect" else args.command
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str) if args.json else _human(command, result))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
