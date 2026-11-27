"""Universal chapter browser/splitter for AZ PRE-PRODUCTION.

No external APIs. Does not modify state.json or approvals. Chapter quantity and
approved scripts come exclusively from the open Project and its full draft.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


def _atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix='.az_chapters_', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8', newline='') as file:
            file.write(value)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _chapter_count(project) -> int:
    count = int(project.state['brief']['chapters'])
    if not 1 <= count <= 40:
        raise ValueError('В брифе должно быть от 1 до 40 глав.')
    return count


def _chapter_title(project, number: int) -> str:
    concept = project.state.get('results', {}).get('concept', {})
    outline = concept.get('outline', [])
    if len(outline) >= number:
        summary = str(outline[number - 1].get('summary', ''))
        found = re.search(r'[«“]([^»”]{2,110})[»”]', summary)
        if found:
            return found.group(1).strip()
    return f'Глава {number}'


def _display(project, number: int, source: str) -> str:
    # Presentation heading only: source chapter itself remains unchanged.
    if re.match(r'^\s*Глава\s+', source, re.IGNORECASE):
        return source
    return f'Глава {number}. {_chapter_title(project, number)}.\n\n{source}'


def _load_verified_draft(project):
    folder = Path(project.folder)
    data_path = folder / 'FULL_SCRIPT_DRAFT.json'
    full_path = folder / 'FULL_SCRIPT_DRAFT_RU.txt'
    if not data_path.is_file() or not full_path.is_file():
        raise ValueError('Не найден полный сценарий: нужны FULL_SCRIPT_DRAFT.json и FULL_SCRIPT_DRAFT_RU.txt.')
    draft = json.loads(data_path.read_text(encoding='utf-8-sig'))
    if draft.get('project') != project.project:
        raise ValueError('Черновик относится к другому проекту. Изменений нет.')
    count = _chapter_count(project)
    chapters = draft.get('chapters')
    if not isinstance(chapters, dict):
        raise ValueError('В полном черновике отсутствуют главы.')
    expected = {f'{number:02}' for number in range(1, count + 1)}
    if set(chapters) != expected:
        raise ValueError(f'В брифе указано {count} глав, а в черновике другой набор. Изменений нет.')
    for number in range(1, count + 1):
        key = f'{number:02}'
        value = chapters[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'Пустая глава {number}. Изменений нет.')
        stage = f'chapter:{number:02}'
        if project.valid_approval(stage):
            approved = project.state['results'][stage]['script_ru']
            if value != approved:
                raise ValueError(f'Глава {number} отличается от утверждённой. Изменений нет.')
    combined = '\n\n'.join(chapters[f'{number:02}'] for number in range(1, count + 1))
    complete = full_path.read_text(encoding='utf-8-sig')
    if combined != complete:
        raise ValueError('Общий сценарий не совпадает с объединёнными главами посимвольно. Изменений нет.')
    return chapters, complete, count


def read_chapter_text(project, stage: str):
    match = re.fullmatch(r'chapter:(\d{2})', stage)
    if not match:
        return None
    number = int(match.group(1))
    if number < 1 or number > _chapter_count(project):
        return None
    item = project.state.get('results', {}).get(stage)
    if isinstance(item, dict) and isinstance(item.get('script_ru'), str):
        return item['script_ru']
    path = Path(project.folder) / 'CHAPTERS_RU' / f'RU_CH{number:02}.txt'
    if path.is_file():
        return path.read_text(encoding='utf-8-sig')
    return None


def split_full_draft(project):
    chapters, full_text, count = _load_verified_draft(project)
    folder = Path(project.folder) / 'CHAPTERS_RU'
    proposed = {
        folder / f'RU_CH{number:02}.txt': _display(project, number, chapters[f'{number:02}'])
        for number in range(1, count + 1)
    }
    # Preflight all outputs before writing anything; never silently overwrite edits.
    for destination, body in proposed.items():
        if destination.exists() and destination.read_text(encoding='utf-8-sig') != body:
            raise ValueError(f'Файл {destination.name} уже изменён. Он не перезаписан.')
    manifest_path = folder / 'manifest.json'
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
        if existing.get('full_sha256') != hashlib.sha256(full_text.encode('utf-8')).hexdigest():
            raise ValueError('Ранее разделён другой черновик. Старые файлы не перезаписаны.')
    for destination, body in proposed.items():
        if not destination.exists():
            _atomic_text(destination, body)
    rows = []
    for number in range(1, count + 1):
        value = chapters[f'{number:02}']
        rows.append({
            'number': number,
            'title': _chapter_title(project, number),
            'word_count': len(re.findall(r'\b[\wА-Яа-яЁё]+(?:[-’][\wА-Яа-яЁё]+)*\b', value)),
            'source_sha256': hashlib.sha256(value.encode('utf-8')).hexdigest(),
            'approved': project.valid_approval(f'chapter:{number:02}'),
            'file': f'RU_CH{number:02}.txt',
        })
    manifest = {
        'project': project.project,
        'chapter_count': count,
        'full_sha256': hashlib.sha256(full_text.encode('utf-8')).hexdigest(),
        'source': 'FULL_SCRIPT_DRAFT.json',
        'note': 'Посимвольная сверка выполнена. Заголовки в файлах просмотра могут быть добавлены, художественный текст неизменен. Этапы и статусы утверждений не меняются.',
        'chapters': rows,
    }
    _atomic_text(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
    return folder, manifest
