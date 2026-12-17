"""Двадцать правил учебного веб-приложения «Картотека».

Все значения заданы в памяти, не содержат адресов, пользовательских данных
или исполняемого текста. Функции участвуют и в разборе исходников.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    owner: bool
    editor: bool
    member: bool
    archived: bool
    locked: bool
    granted: bool
    day: int
    expires: int
    copies: int
    revision: int
    seen: int
    kind: str
    marked: bool
    consent: bool


def private_note(c: Card) -> bool:
    """Личная заметка. Текст доступен только автору."""
    return c.owner


def reading_room(c: Card) -> bool:
    """Читальный зал. Доступ получают участники, пока зал открыт."""
    return c.member and not c.locked


def shared_copy(c: Card) -> bool:
    """Общая копия. Достаточно авторства или персонального разрешения."""
    return c.owner or c.granted


def release_window(c: Card) -> bool:
    """Выдача. Выдача доступна по разрешению до конца последнего дня срока."""
    return c.granted and c.day <= c.expires


def catalog_edit(c: Card) -> bool:
    """Правка каталога. Редактор может менять только текущую версию."""
    return c.editor and c.seen == c.revision


def guest_pass(c: Card) -> bool:
    """Гостевой пропуск. Участнику достаточно членства. Гостю нужны и разрешение, и согласие."""
    return c.member or (c.consent and c.granted)


def sealed_folder(c: Card) -> bool:
    """Закрытая папка. Автор и редактор могут открыть папку, если она не заблокирована."""
    return not c.locked and (c.owner or c.editor)


def approval_pair(c: Card) -> bool:
    """Два согласования. Требуются роль редактора и согласие. Автор исключён."""
    return c.editor and not c.owner and c.consent


def last_copy(c: Card) -> bool:
    """Резерв. При наличии нескольких копий выдача свободна. Для последней требуется разрешение."""
    return c.copies > 1 or (c.copies == 1 and c.granted)


def returned_issue(c: Card) -> bool:
    """Возврат. Автору запись доступна всегда, редактору только после истечения срока."""
    return c.owner or (c.editor and c.day > c.expires)


def nickname(c: Card) -> bool:
    """Подпись. Имя отображается только при согласии и отсутствии пометки."""
    return c.consent and not c.marked


def archive_preview(c: Card) -> bool:
    """Превью. В архиве видны только выпуски. За его пределами видны все виды материалов."""
    return not c.archived or c.kind == "выпуск"


def version_badge(c: Card) -> bool:
    """Смена версии. Метка появляется при отставании хотя бы на две редакции."""
    return c.revision - c.seen >= 2


def excerpt(c: Card) -> bool:
    """Фрагмент. Показывается только текст. Для помеченного текста нужны разрешение и согласие."""
    return c.kind == "текст" and (not c.marked or (c.granted and c.consent))


def version_marker(c: Card) -> bool:
    """Метка. При блокировке скрыта. В архиве нужна текущая редакция, вне архива нужна пометка."""
    return (c.seen == c.revision if c.archived else c.marked) and not c.locked


def restricted_summary(c: Card) -> bool:
    """Аннотация. Обложка без пометки, текст автора вне архива или выпуск для участника с согласием."""
    if c.kind == "обложка":
        return not c.marked
    if c.kind == "текст":
        return c.owner and not c.archived
    return c.member and c.consent


def badge_conflict(c: Card) -> bool:
    """Предупреждение. Показывается, если из двух признаков, архив и пометка, установлен ровно один."""
    return c.marked != c.archived


def export_stamp(c: Card) -> bool:
    """Печать. Нужно несколько копий и хотя бы два признака из трёх. Учитываются согласие, разрешение и роль редактора."""
    return c.copies > 1 and sum((c.granted, c.consent, c.editor)) >= 2


def notice(c: Card) -> bool:
    """Напоминание. Вне архива видно в два дня перед окончанием срока и в последний день включительно."""
    return not c.archived and 0 <= c.expires - c.day <= 2


def history_line(c: Card) -> bool:
    """История. Старая редакция видна редактору. Для текущей редакции нужна пометка."""
    return (c.seen < c.revision and c.editor) or (c.seen == c.revision and c.marked)


RULES: tuple[Callable[[Card], bool], ...] = (
    private_note,
    reading_room,
    shared_copy,
    release_window,
    catalog_edit,
    guest_pass,
    sealed_folder,
    approval_pair,
    last_copy,
    returned_issue,
    nickname,
    archive_preview,
    version_badge,
    excerpt,
    version_marker,
    restricted_summary,
    badge_conflict,
    export_stamp,
    notice,
    history_line,
)
# Each split spans both access decisions and display consistency.
RESERVED = {3, 5, 8, 10, 12, 14, 17, 19}


def catalog():
    rows = []
    for i, fn in enumerate(RULES, 1):
        title, spec = fn.__doc__.split(". ", 1)
        rows.append(
            dict(
                id=f"F{i:02}",
                title=title,
                description=spec,
                symbol=fn.__name__,
                group="Доступ" if i <= 10 else "Отображение",
                split="holdout" if i in RESERVED else "dev",
            )
        )
    return rows
