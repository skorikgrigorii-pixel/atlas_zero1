"""Guarded, resumable full-film literary draft generator for AZ PRE-PRODUCTION.

No external calls occur except inside generate(), with explicit allow_paid=True
supplied by the UI after user approval. Keeps chapter approval state untouched.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.az_full_', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _words(text):
    return len(re.findall(r'\b[\wА-Яа-яЁё]+(?:[-’][\wА-Яа-яЁё]+)*\b', text, re.UNICODE))


def generate(repo, project, progress=None):
    """Generate missing chapters; reuse approved chapters exactly, save every step.

    Call only after explicit in-app paid approval. Raises with progress preserved.
    """
    root = Path(repo)
    sys.path.insert(0, str(root / 'src'))
    from az_enterprise.core.openai_adapter_rc2 import OpenAIAdapterRC2

    src = project.state
    concept = src['results'].get('concept')
    if not concept or not project.valid_approval('concept'):
        raise ValueError('Сначала утвердите концепцию.')
    if not os.getenv('OPENAI_API_KEY'):
        raise ValueError('OPENAI_API_KEY недоступен текущему процессу АЗ.')
    if os.getenv('AZ_ENABLE_LIVE_CALLS') != '1':
        raise ValueError('Внешние вызовы отключены. Нужен AZ_ENABLE_LIVE_CALLS=1.')
    b = src['brief']
    n = int(b['chapters'])
    outline = concept['outline']
    destination = project.folder / 'FULL_SCRIPT_DRAFT.json'
    if destination.exists():
        draft = json.loads(destination.read_text(encoding='utf-8'))
        if draft.get('project') != project.project or draft.get('brief_hash') != _fingerprint(b, concept):
            raise ValueError('Существующий черновик относится к другой версии проекта. Не перезаписываю.')
    else:
        draft = {'project': project.project, 'brief_hash': _fingerprint(b, concept), 'chapters': {}, 'statuses': {}, 'model': '', 'note': 'Черновик; утверждённые результаты не изменены'}
    adapter = OpenAIAdapterRC2(timeout_sec=240)
    for number in range(1, n + 1):
        key = f'chapter:{number:02d}'
        k = f'{number:02d}'
        if project.valid_approval(key):
            approved = src['results'][key]['script_ru']
            draft['chapters'][k] = approved
            draft['statuses'][k] = 'approved_reused'
            _atomic_json(destination, draft)
            if progress: progress(f'Глава {number}/{n}: сохранён утверждённый текст.')
            continue
        if draft['statuses'].get(k) == 'generated' and draft['chapters'].get(k):
            if progress: progress(f'Глава {number}/{n}: черновик уже существует.')
            continue
        item = outline[number - 1]
        target_words = round(float(item['minutes']) * 150)
        previous = '\n\n'.join(
            f'Глава {i}: {draft["chapters"].get(f"{i:02d}", "")[-1900:]}'
            for i in range(1, number) if draft['chapters'].get(f'{i:02d}')
        )
        instructions = (
            'Ты профессиональный русский писатель исторических романтических мелодрам. '
            'Напиши ТОЛЬКО окончательный художественный текст одной главы для единого фильма. '
            'Третье лицо, литературный русский, живые диалоги, эмоциональная драматургия; '
            'не добавляй пояснений, планов, списков или пометок сцены. '
            'Строго соблюдай утверждённый синопсис, характеры и хронологию. '
            'Не сокращай диалоги и события. Не повторяй обращение к зрителям, '
            'кроме случая, когда это первая генерация главы 2, тогда используй только точный утверждённый CTA.'
        )
        prompt = json.dumps({
            'film_title': b['title'], 'year': '1878, England',
            'chapter': number, 'chapters_total': n,
            'chapter_outline': item, 'target_words': target_words,
            'full_synopsis': concept['synopsis'], 'style': concept['style'],
            'character_bible': [{'name': x['name'], 'biography': x['biography']} for x in concept['characters']],
            'already_written_chapter_endings': previous,
            'instruction': 'Продолжи единый фильм. Напиши главу целиком, примерно в указанный объём. Не переписывай прежние главы. Если это глава 4, начни с прогулки, предложенной графом в конце главы 3.'
        }, ensure_ascii=False)
        if progress: progress(f'Глава {number}/{n}: запрос в OpenAI…')
        res = adapter.generate_text(instructions=instructions, input_text=prompt, allow_paid=True, reasoning_effort='low')
        if not res.text.strip():
            raise RuntimeError(f'Глава {number}: {res.status}: {res.error or "Пустой ответ"}. Созданное ранее сохранено.')
        draft['chapters'][k] = res.text.strip()
        draft['statuses'][k] = 'generated'
        draft['model'] = res.model
        _atomic_json(destination, draft)
        if progress: progress(f'Глава {number}/{n}: сохранено {_words(res.text)} слов.')
    full = '\n\n'.join(draft['chapters'][f'{i:02d}'] for i in range(1, n+1))
    (project.folder / 'FULL_SCRIPT_DRAFT_RU.txt').write_text(full, encoding='utf-8')
    if progress: progress(f'Готово: {_words(full)} слов. Откройте полный черновик на проверку.')
    return full


def _fingerprint(brief, concept):
    import hashlib
    blob = json.dumps([brief, concept], ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()
