"""
Персонаж «на момент главы»: то, что слушатель уже знает к концу этой главы.

Анализ персонажей хранит версии описания по главам (`description_timeline`) и действия
по главам (`chapter_mentions`). Поле `description` — последняя версия, то есть знание
всей обработанной книги; показывать его слушателю середины книги — спойлер.

Порядок глав берется из `order_index`, а не из строки id: иначе vol_1_chap_10 < vol_1_chap_2.
"""
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from core.data_models import Chapter, Character


def chapter_order(chapters: Iterable[Chapter]) -> Dict[str, int]:
    """id главы -> позиция в книге."""
    return {c.id: (c.order_index if c.order_index is not None else i) for i, c in enumerate(chapters)}


@dataclass
class IdentityRevealView:
    link_id: str
    relation: str                                # same_person, impersonation, possession, duplicate
    role: str                                    # 'persona' (маска) или 'true_identity' (настоящая личность)
    other_character_id: str                      # id связанного персонажа
    other_character_name: str                    # имя связанного персонажа (на момент главы)
    revealed_in: Optional[str]                   # глава раскрытия
    evidence: str = ""                           # краткое обоснование
    active_chapters: List[str] = field(default_factory=list)  # для impersonation: главы подмены


@dataclass
class CharacterAsOf:
    character: Character
    name: str                                # имя, известное к этой главе (до раскрытия — прежнее)
    description: str
    description_from: Optional[str]          # глава, из которой взята версия описания; None — запасное описание
    first_chapter: Optional[str]
    chapter_mentions: Dict[str, str] = field(default_factory=dict)
    aliases: List[str] = field(default_factory=list)  # только те, что читатель знает к этой главе
    reveals: List[IdentityRevealView] = field(default_factory=list)  # связи личностей, раскрытые к этой главе
    role_tier: str = "minor"                 # динамическая важность на момент as_of (без спойлеров)


_ROLE_WINDOW_CHAPTERS = 25


def _facts_count_as_of(char: Character, order: Dict[str, int], limit: int) -> int:
    count = 0
    for f in char.facts or []:
        ch = f.get("chapter") if isinstance(f, dict) else getattr(f, "chapter", None)
        if ch is None or (ch in order and order[ch] <= limit):
            count += 1
    return count


def _peak_in_window(sorted_indices: List[int], window: int) -> int:
    """Максимум появлений в любом скользящем окне шириной `window` глав (O(M))."""
    if not sorted_indices:
        return 0
    best = 0
    left = 0
    for right, pos in enumerate(sorted_indices):
        while pos - sorted_indices[left] >= window:
            left += 1
        span = right - left + 1
        if span > best:
            best = span
    return best


def _classify_role_tier(
    mentions: int,
    max_mentions: int,
    total_chapters: int,
    recent_mentions: int,
    recent_window: int,
    peak_mentions: int,
    peak_window: int,
    facts_count: int,
) -> str:
    global_share = mentions / max(total_chapters, 1)
    rel_mentions = mentions / max(max_mentions, 1)
    recent_share = recent_mentions / max(recent_window, 1)
    peak_share = peak_mentions / max(peak_window, 1)

    if (
        total_chapters >= 3
        and mentions >= 3
        and rel_mentions >= 0.72
        and (global_share >= 0.35 or mentions >= 10)
    ):
        return "protagonist"

    is_global_pillar = mentions >= 3 and (
        rel_mentions >= 0.25
        or global_share >= 0.15
        or (mentions >= 12 and global_share >= 0.08)
    )
    is_active_arc_core = recent_mentions >= 5 and recent_share >= 0.35
    is_lore_heavy_figure = (
        mentions >= 3
        and facts_count >= 10
        and (recent_mentions >= 1 or global_share >= 0.05)
    )
    if is_global_pillar or is_active_arc_core or is_lore_heavy_figure:
        return "major"

    is_past_arc_core = peak_mentions >= 4 and peak_share >= 0.25
    is_recurring_secondary = (
        mentions >= 3
        or (mentions >= 2 and facts_count >= 2)
        or facts_count >= 4
    )
    if is_past_arc_core or is_recurring_secondary:
        return "minor"

    return "background"


def _assign_role_tiers(views: List[CharacterAsOf], order: Dict[str, int], limit: int) -> None:
    """Вычисляет и проставляет спойлер-безопасный `role_tier` всем персонажам на срезе `as_of`."""
    if not views:
        return
    passed_positions = sorted(pos for pos in order.values() if pos <= limit)
    total_chapters = max(len(passed_positions), 1)
    pos_to_dense = {pos: idx for idx, pos in enumerate(passed_positions)}

    window = min(total_chapters, _ROLE_WINDOW_CHAPTERS)
    recent_start = total_chapters - window

    metrics: List[tuple[CharacterAsOf, List[int], int]] = []
    max_mentions = 1
    for view in views:
        known = _known_chapters(view.character, order, limit)
        dense_indices = [pos_to_dense[order[ch]] for ch in known if order[ch] in pos_to_dense]
        if len(dense_indices) > max_mentions:
            max_mentions = len(dense_indices)
        metrics.append((view, dense_indices, _facts_count_as_of(view.character, order, limit)))

    for view, dense_indices, facts_count in metrics:
        mentions = len(dense_indices)
        recent_mentions = sum(1 for idx in dense_indices if idx >= recent_start)
        peak_mentions = _peak_in_window(dense_indices, window)
        view.role_tier = _classify_role_tier(
            mentions=mentions,
            max_mentions=max_mentions,
            total_chapters=total_chapters,
            recent_mentions=recent_mentions,
            recent_window=window,
            peak_mentions=peak_mentions,
            peak_window=window,
            facts_count=facts_count,
        )


def _known_chapters(char: Character, order: Dict[str, int], limit: int) -> List[str]:
    keys = set((char.chapter_mentions or {}).keys()) | set((char.description_timeline or {}).keys())
    return sorted((k for k in keys if k in order and order[k] <= limit), key=order.__getitem__)


def _reveals_as_of(char: Character, order: Dict[str, int], limit: int,
                    identity_links: Optional[Iterable],
                    all_characters: Optional[Iterable[Character]]) -> List[IdentityRevealView]:
    """Связи личностей, раскрытые читателю не позже главы `limit`."""
    if not identity_links:
        return []
    chars_by_id = {str(c.id): c for c in (all_characters or [])}
    char_id_str = str(char.id)
    reveals = []
    for link in identity_links:
        if getattr(link, "status", None) != "confirmed":
            continue
        p_id = str(link.persona_id)
        t_id = str(link.true_id)
        if char_id_str != p_id and char_id_str != t_id:
            continue

        rev = link.revealed_in
        if rev:
            if rev not in order or order[rev] > limit:
                continue  # Раскрытие в будущей главе — спойлер, скрываем
        else:
            if link.relation != "duplicate":
                continue

        is_persona = (char_id_str == p_id)
        other_id = t_id if is_persona else p_id
        other_char = chars_by_id.get(other_id)
        other_name = name_as_of(other_char, order, limit) if other_char is not None else other_id

        reveals.append(IdentityRevealView(
            link_id=str(link.id),
            relation=link.relation,
            role="persona" if is_persona else "true_identity",
            other_character_id=other_id,
            other_character_name=other_name,
            revealed_in=link.revealed_in,
            evidence=link.evidence or "",
            active_chapters=list(link.active_chapters or []),
        ))
    return reveals


def character_as_of(char: Character, order: Dict[str, int], as_of: str,
                    identity_links: Optional[Iterable] = None,
                    all_characters: Optional[Iterable[Character]] = None) -> Optional[CharacterAsOf]:
    """
    Версия персонажа на момент главы `as_of` (включительно).
    None — персонаж к этой главе еще не появлялся.
    """
    if as_of not in order:
        raise KeyError(f"Глава '{as_of}' не найдена в книге.")
    limit = order[as_of]
    known = _known_chapters(char, order, limit)
    if not known:
        return None

    versions = [k for k in (char.description_timeline or {}) if k in order and order[k] <= limit]
    if versions:
        latest = max(versions, key=order.__getitem__)
        description, description_from = char.description_timeline[latest], latest
    else:
        # Проекты до версионирования: первое описание персонажа, оно не знает будущего так,
        # как последнее (`description`).
        description, description_from = (char.spoiler_free_description or ""), None

    mentions = {k: v for k, v in (char.chapter_mentions or {}).items() if k in order and order[k] <= limit}
    reveals = _reveals_as_of(char, order, limit, identity_links, all_characters)
    return CharacterAsOf(character=char, name=name_as_of(char, order, limit),
                         description=description, description_from=description_from,
                         first_chapter=known[0], chapter_mentions=mentions,
                         aliases=_aliases_as_of(char, order, limit),
                         reveals=reveals)


def name_as_of(char: Character, order: Dict[str, int], limit: int) -> str:
    """Последнее имя из name_timeline не позже главы; без истории — текущее имя.
    Если вся история позже главы — самое раннее имя (текущее было бы спойлером)."""
    timeline = {k: v for k, v in (char.name_timeline or {}).items() if k in order}
    if not timeline:
        return char.name
    known = [k for k in timeline if order[k] <= limit]
    pick = max(known, key=order.__getitem__) if known else min(timeline, key=order.__getitem__)
    return timeline[pick]


def _aliases_as_of(char: Character, order: Dict[str, int], limit: int) -> List[str]:
    """
    Алиасы, известные к главе: «Ка Зуйгэцу» у Джинши раскрыт в 3.20 — раньше его показывать нельзя.
    Алиас без записи в alias_meta (проекты до версионирования) или с неизвестной главой считается
    известным с первого появления персонажа.
    """
    meta = char.alias_meta or {}
    name = name_as_of(char, order, limit)
    result = []
    for alias in char.aliases or []:
        if alias == name:
            continue
        since = (meta.get(alias) or {}).get("since")
        if since is None or since not in order or order[since] <= limit:
            result.append(alias)
    return result


def characters_as_of(chars: Iterable[Character], order: Dict[str, int], as_of: str,
                     identity_links: Optional[Iterable] = None) -> List[CharacterAsOf]:
    """Только персонажи, уже появившиеся к главе `as_of`."""
    if as_of not in order:
        raise KeyError(f"Глава '{as_of}' не найдена в книге.")
    chars_list = list(chars)
    views = [v for v in (character_as_of(c, order, as_of, identity_links=identity_links, all_characters=chars_list)
                         for c in chars_list) if v is not None]
    _assign_role_tiers(views, order, order[as_of])
    return views
