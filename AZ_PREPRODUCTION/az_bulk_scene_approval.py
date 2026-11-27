"""Bulk approve pre-generated visual scene drafts via the canonical Project approval workflow.

No network, no media generation and no changes to accepted/approved stages.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path


def preflight(project):
    from az_visual_scenes import approved_inputs, plan_for, draft_path, sha, check_scenes

    chapters, count, concept = approved_inputs(project)
    ready = []
    already = []
    stale_approved = []
    missing = []
    for number in range(1, count + 1):
        stage = f'chapter:{number:02d}'
        path = draft_path(project, number)
        if project.valid_approval(stage):
            already.append(number)
            if path.is_file():
                try:
                    existing_draft = json.loads(path.read_text(encoding='utf-8-sig'))
                    if (existing_draft.get('ready') and 'result' in existing_draft
                        and project.state['results'][stage].get('scenes') != existing_draft['result'].get('scenes')):
                        stale_approved.append(number)
                except Exception:
                    stale_approved.append(number)
            continue
        if not path.is_file():
            missing.append(number)
            continue
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        source = chapters[f'{number:02d}']
        planned = plan_for(source, number)
        if not data.get('ready') or data.get('script_sha256') != sha(source) or data.get('plan') != planned:
            raise ValueError(f'Глава {number:02d}: черновик не готов или относится к другому сценарию.')
        result = data.get('result')
        if not isinstance(result, dict) or result.get('script_ru') != source:
            raise ValueError(f'Глава {number:02d}: текст черновика не совпадает с утверждённым.')
        all_scenes = result.get('scenes')
        check_scenes({'scenes': all_scenes}, planned, concept)
        project.validate(stage, result)
        present = project.state['results'].get(stage)
        # Project.digest is a module function on current GUI versions, not a method.
        if present is not None and json.dumps(present, ensure_ascii=False, sort_keys=True) != json.dumps(result, ensure_ascii=False, sort_keys=True):
            raise ValueError(f'Глава {number:02d}: уже импортирован другой результат. Массовая замена запрещена.')
        ready.append({'number': number, 'stage': stage, 'path': path,
                      'result': result, 'scenes': len(all_scenes)})

    if missing:
        raise ValueError('Нет готовой раскадровки глав: ' + ', '.join(f'{n:02d}' for n in missing))
    current = project.next()
    if ready and current != ready[0]['stage']:
        raise ValueError(f'Следующий этап в АЗ — {current}; начать пакет с {ready[0]["stage"]} нельзя.')
    return {'ready': ready, 'already': already, 'stale_approved': stale_approved,
            'total_shots': sum(x['scenes'] for x in ready), 'count': count}


def approve_all(project, plan, progress=None):
    """Sequential canonical import + approve. Partial completion is safe to resume."""
    # Revalidate current disk content and in-memory project before changes.
    updated = preflight(project)
    if [(x['stage'], x['scenes']) for x in updated['ready']] != [(x['stage'], x['scenes']) for x in plan['ready']]:
        raise ValueError('Состояние раскадровок изменилось после проверки. Повторите операцию.')
    if not updated['ready']:
        return []
    # One state snapshot before modifying any approvals.
    state_path = Path(project.path)
    if state_path.is_file():
        folder = state_path.parent / 'BACKUP'
        folder.mkdir(parents=True, exist_ok=True)
        backup = folder / f'state.before_bulk_scene_approval_{datetime.now():%Y%m%d_%H%M%S_%f}.json'
        shutil.copy2(state_path, backup)
    completed = []
    for item in updated['ready']:
        stage = item['stage']
        if project.next() != stage:
            raise ValueError(f'Ожидался {stage}, но текущий этап {project.next()}. Уже приняты: {completed}')
        result = item['result']
        # Check source hasn't changed since preflight.
        saved = json.loads(item['path'].read_text(encoding='utf-8-sig'))
        if saved.get('result') != result or not saved.get('ready'):
            raise ValueError(f'Содержимое {stage} изменилось во время обработки. Уже приняты: {completed}')
        if stage not in project.state['results']:
            envelope = {'request_id': project.request(stage)['request_id'], 'result': result}
            project.import_result(stage, envelope)
        project.approve(stage)
        completed.append(item['number'])
        if progress:
            progress(f'Глава {item["number"]:02d}: {item["scenes"]} сцен утверждены')
    return completed
