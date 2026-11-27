"""Approved-script-safe visual draft generator for AZ PRE-PRODUCTION.

This module does not change approved text or Project approvals. All model calls are
explicitly gated in the GUI and again here. Drafts are local and resumable.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from az_chapter_split import _load_verified_draft
from az_script_approval import approval_status

FIELDS = ('action', 'emotion', 'camera', 'light', 'continuity', 'prompt_ru', 'method', 'risk', 'sound')
METHODS = {'PHOTO', 'I2V', 'VIDEO', 'COMPOSITE'}
BATCH = 8


def sha(t):
    return hashlib.sha256(t.encode('utf-8')).hexdigest()


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.visual_', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def approved_inputs(project):
    if approval_status(project) != 'approved':
        raise ValueError('Сначала требуется утверждённый, неизменённый русский сценарий.')
    chapters, full, count = _load_verified_draft(project)
    if not project.valid_approval('concept'):
        raise ValueError('Концепция не утверждена.')
    return chapters, count, project.state['results']['concept']


def paragraphs(text):
    """Return exact paragraph start offsets and text, preserving script characters."""
    found = [(m.start(), m.group(0).strip()) for m in re.finditer(r'[^\r\n]+', text) if m.group(0).strip()]
    return found


def plan_for(text, chapter_number):
    """22±3 cinematic beats with stable anchors (not dialogue-per-frame)."""
    from az_smart_storyboard import plan_for as smart_plan_for
    return smart_plan_for(text, chapter_number)


def parse_json(text):
    s = text.strip()
    if s.startswith('```'):
        s = re.sub(r'^```(?:json)?\s*', '', s, count=1, flags=re.I)
        s = re.sub(r'\s*```$', '', s, count=1)
    return json.loads(s)


def check_scenes(part, planned, concept):
    if not isinstance(part, dict) or not isinstance(part.get('scenes'), list):
        raise ValueError('ИИ не вернул объект {"scenes": [...]}')
    received=part['scenes']
    if len(received) != len(planned):
        raise ValueError(f'Ответ содержит {len(received)} сцен вместо {len(planned)}.')
    allowed={key:{item['id'] for item in concept[key]} for key in ('characters','costumes','locations','props')}
    costume_owner={item['id']:item['character_id'] for item in concept['costumes']}
    for actual, goal in zip(received, planned):
        if not isinstance(actual, dict) or actual.get('id') != goal['id']:
            raise ValueError('Ответ изменил порядок/ID кадров.')
        if actual.get('anchor') != goal['anchor']:
            raise ValueError(f'ИИ изменил точную цитату {goal["id"]}.')
        if actual.get('location_id') not in allowed['locations']:
            raise ValueError(f'Некорректная локация {goal["id"]}.')
        for field, collection in (('character_ids','characters'),('costume_ids','costumes'),('prop_ids','props')):
            value=actual.get(field)
            if not isinstance(value,list) or not set(value) <= allowed[collection]:
                raise ValueError(f'Некорректные {field} в {goal["id"]}.')
        if any(costume_owner[c] not in actual['character_ids'] for c in actual['costume_ids']):
            raise ValueError(f'Костюм не соответствует персонажу в {goal["id"]}.')
        for field in FIELDS:
            if not isinstance(actual.get(field),str) or not actual[field].strip():
                raise ValueError(f'Пустое поле {field} в {goal["id"]}.')
        if actual['method'] not in METHODS:
            raise ValueError(f'Некорректный method в {goal["id"]}.')
    return received


def draft_path(project, chapter):
    return Path(project.folder) / 'VISUAL_DRAFTS' / f'CH{chapter:02d}.json'


def generate(repo, project, progress=None):
    chapters,count,concept=approved_inputs(project)
    if not os.getenv('OPENAI_API_KEY'):
        raise ValueError('OPENAI_API_KEY недоступен процессу.')
    if os.getenv('AZ_ENABLE_LIVE_CALLS') != '1':
        raise ValueError('Внешние вызовы отключены: AZ_ENABLE_LIVE_CALLS != 1.')
    sys.path.insert(0, str(Path(repo)/'src'))
    from az_enterprise.core.openai_adapter_rc2 import OpenAIAdapterRC2
    adapter=OpenAIAdapterRC2(timeout_sec=240)
    total=0
    for n in range(1,count+1):
        stage=f'chapter:{n:02d}'
        source=chapters[f'{n:02d}']
        planned=plan_for(source,n)
        path=draft_path(project,n)
        if path.exists():
            saved=json.loads(path.read_text(encoding='utf-8-sig'))
            if saved.get('script_sha256') != sha(source) or saved.get('plan') != planned:
                raise ValueError(f'Глава {n}: черновик относится к другому тексту/плану. Файл не перезаписан.')
        else:
            saved={'schema':1,'project':project.project,'chapter':n,
                   'script_sha256':sha(source),'plan':planned,'batches':{},'ready':False}
            write_json(path,saved)
        for start in range(0,len(planned),BATCH):
            index=start//BATCH
            key=str(index)
            goals=planned[start:start+BATCH]
            if key in saved['batches']:
                check_scenes({'scenes':saved['batches'][key]},goals,concept)
                continue
            data={'film':project.state['brief']['title'],'chapter':n,
                  'story_synopsis':concept['synopsis'],
                  'characters':concept['characters'],'costumes':concept['costumes'],
                  'locations':concept['locations'],'props':concept['props'],
                  'ordered_shots':goals,
                  'rules':('Верни ровно по одному детальному кинематографическому кадру на ordered_shot; '
                           'НЕ МЕНЯЙ id и anchor; используй только ID из библии. '
                           'Кадр соответствует содержанию excerpt. Если кадр без людей, character_ids и costume_ids пустые. '
                           'Для каждого кадра: id, anchor, character_ids, costume_ids, location_id, prop_ids, '
                           'action, emotion, camera, light, continuity, prompt_ru, method, risk, sound. '
                           'method только PHOTO/I2V/VIDEO/COMPOSITE. '
                           'prompt_ru должен быть самостоятельным русским промптом, конкретные лица/одежда/обстановка, '
                           'без непоказанных событий. Раздели видимые действия реалистично. '
                           'Не утверждай, что проверки качества реально пройдены. '
                            'Не дублируй соседние кадры; новый кадр только при значимом изменении действия, эмоции, места или композиции. '
                            'Сохраняй костюм и визуальную преемственность в одном сюжетном блоке; указывай costume_ids для одетых персонажей. '
                            'Чередуй ракурсы обоснованно, не добавляй событий вне текста.')}
            instructions=('Ты опытный режиссёр и художник-раскадровщик исторической кинодрамы. '
                          'Ответ ТОЛЬКО валидный JSON объект {"scenes":[...]}, без markdown. '
                          'Поле anchor копируй посимвольно, включая пунктуацию. '
                          'Верни все указанные поля для каждого кадра, без лишних кадров.')
            if progress: progress(f'Глава {n}/{count}, кадры {start+1}–{min(start+BATCH,len(planned))}: OpenAI…')
            res=adapter.generate_text(instructions=instructions,
                         input_text=json.dumps(data,ensure_ascii=False),allow_paid=True,reasoning_effort='low')
            if not res.text.strip():
                raise RuntimeError(f'Глава {n}, пакет {index+1}: {res.status}: {res.error}. Ранее готовые пакеты сохранены.')
            parsed=parse_json(res.text)
            saved['batches'][key]=check_scenes(parsed,goals,concept)
            write_json(path,saved)
        all_scenes=[s for start in range(0,len(planned),BATCH) for s in saved['batches'][str(start//BATCH)]]
        # Reuse native project validator for full scene draft. No mutation.
        result={'number':n,'script_ru':source,
                'summary':concept['outline'][n-1]['summary'],
                'continuity':'ЧЕРНОВИК: проверить окончания эпизодов и реквизит перед утверждением',
                'scenes':all_scenes,
                'qc':'Автоматический контроль ID, якорей и последовательности пройден; художественное качество требует проверки режиссёра.'}
        project.validate(stage,result)
        saved['result']=result
        saved['ready']=True
        write_json(path,saved)
        total+=1
        if progress: progress(f'Глава {n}/{count}: {len(all_scenes)} визуальных сцен подготовлено на проверку.')
    return total


def preview(project, chapter):
    path=draft_path(project,chapter)
    if not path.exists():
        raise ValueError(f'Для главы {chapter} ещё нет визуального черновика.')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not data.get('ready'):
        raise ValueError(f'Для главы {chapter} раскадровка пока не завершена.')
    return data['result']


def import_next(project):
    chapters,count,concept=approved_inputs(project)
    stage=project.next()
    if not stage or not stage.startswith('chapter:'):
        raise ValueError('Следующий этап не является главой; визуальные сцены уже готовы или требуется перевод.')
    chapter=int(stage.split(':')[1]); result=preview(project,chapter)
    if result['script_ru'] != chapters[f'{chapter:02d}']:
        raise ValueError('Художественный текст отличается от утверждённого. Импорт запрещён.')
    request=project.request(stage)
    project.import_result(stage,{'request_id':request['request_id'],'result':result})
    return chapter,len(result['scenes'])


def estimate(project):
    chapters, count, concept = approved_inputs(project)
    pending = []
    for n in range(1, count + 1):
        plan = plan_for(chapters[f'{n:02d}'], n)
        remaining = math.ceil(len(plan) / BATCH)
        path = draft_path(project, n)
        if path.exists():
            saved = json.loads(path.read_text(encoding='utf-8-sig'))
            if (saved.get('script_sha256') != sha(chapters[f'{n:02d}'])
                    or saved.get('plan') != plan):
                raise ValueError(
                    f'Visual draft CH{n:02d} does not match approved script.'
                )
            remaining -= len(saved.get('batches', {}))
        pending.append((n, len(plan), max(0, remaining)))
    return pending
