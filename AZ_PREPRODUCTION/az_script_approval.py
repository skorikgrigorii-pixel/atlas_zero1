"""Approval of immutable RU literary screenplay, independent from scene approvals.

Never modifies Project.state, chapter texts, or stage approvals.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from az_chapter_split import _load_verified_draft, _display, _chapter_title

APPROVAL_FILENAME = 'SCRIPT_APPROVAL_RU.json'


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _snapshot(project) -> dict:
    chapters, combined, count = _load_verified_draft(project)
    directory = Path(project.folder) / 'CHAPTERS_RU'
    manifest_path = directory / 'manifest.json'
    if not manifest_path.is_file():
        raise ValueError('Сначала нажмите «Разделить сценарий на главы».')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
    if manifest.get('project') != project.project or manifest.get('chapter_count') != count or manifest.get('full_sha256') != _sha(combined):
        raise ValueError('Данные разделения не соответствуют полному сценарию. Утверждение остановлено.')
    hashes = {}
    for number in range(1, count + 1):
        key = f'{number:02}'
        path = directory / f'RU_CH{key}.txt'
        if not path.is_file():
            raise ValueError(f'Нет файла главы {number}.')
        actual = path.read_text(encoding='utf-8-sig')
        expected = _display(project, number, chapters[key])
        if actual != expected:
            raise ValueError(f'Текст главы {number} изменён после разделения. Утверждение остановлено.')
        hashes[key] = {'source_sha256': _sha(chapters[key]), 'file_sha256': _sha(actual), 'title': _chapter_title(project, number)}
    return {'project': project.project, 'chapter_count': count, 'full_sha256': _sha(combined), 'chapters': hashes}


def _load_approval(project):
    path = Path(project.folder) / APPROVAL_FILENAME
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8-sig'))


def approval_status(project) -> str:
    """Return 'not_approved', 'approved' or 'modified' (never raises)."""
    try:
        recorded = _load_approval(project)
        if recorded is None:
            return 'not_approved'
        current = _snapshot(project)
        keys = ('project', 'chapter_count', 'full_sha256', 'chapters')
        return 'approved' if all(recorded.get(key) == current[key] for key in keys) else 'modified'
    except Exception:
        return 'modified' if (Path(project.folder) / APPROVAL_FILENAME).exists() else 'not_approved'


def approve_script(project) -> tuple[int, str]:
    """Store literary approval hashes atomically; no scene/stage modifications."""
    existing = _load_approval(project)
    current = _snapshot(project)
    if existing is not None:
        if approval_status(project) == 'approved':
            return current['chapter_count'], 'already_approved'
        raise ValueError('Сценарий уже утверждался, но данные изменены. Повторное утверждение заблокировано.')
    current['approved_at_utc'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    current['approval_type'] = 'author_ru_literary_text_only'
    current['note'] = 'Утверждены художественный текст и границы глав. Визуальные сцены и переводы утверждаются отдельно.'
    target = Path(project.folder) / APPROVAL_FILENAME
    fd, temporary = tempfile.mkstemp(prefix='.az_approve_', suffix='.tmp', dir=str(target.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(current, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return current['chapter_count'], 'approved'
