# -*- coding: utf-8 -*-
"""Deterministic, no-API, non-mutating cinematic blocking for future generations.
Does not rewrite scripts, row prompts, refs, image/candidate approval state.
"""
from __future__ import annotations
import re

MARKER='[AZ_DIRECTOR_STAGE4_V1]'
SHOT_TYPES=(
    'общий план, среда и расположение действующих лиц',
    'средний план, естественное взаимодействие героев',
    'ракурс три четверти, действие внутри пространства',
    'план через плечо, реакция собеседника',
    'крупный план эмоции в контексте действия',
    'деталь жеста или важного предмета, если это оправдано сценой',
)


def _string(x):
    return x if isinstance(x,str) else ''


def _has(text, patterns):
    return any(re.search(p,text,re.I) for p in patterns)


def classify(row):
    text=(_string(row.get('prompt'))+' '+_string(row.get('anchor'))).lower()
    ids=[_string(x).lower() for x in row.get('refs',[]) if isinstance(x,str)]
    persons={re.search(r'char_\d+',x).group(0) for x in ids if re.search(r'char_\d+',x)}
    scenery=_has(text,[r'\b(?:пейзаж|ландшафт|улиц[аые]|архитектур|фасад|сад|комнат[аые]|интерьер|дом снаружи|corridor|landscape|establishing shot|exterior|interior)\b'])
    explicitly_empty=_has(text,[r'без людей',r'без персонажей',r'empty room',r'no people',r'no characters',r'пустой интерьер',r'пустая комната'])
    person_text=_has(text,[r'\b(?:эмили[яиюе]|ричард[а-я]*|шарлотт[а-я]*|виктори[яиюе]|граф[а-я]*|девушк[а-я]*|женщин[а-я]*|мужчин[а-я]*|геро[яию]|персонаж[а-я]*|лиц[оа]|girl|woman|man|count|person|actor)\b'])
    if explicitly_empty:
        return 'environment',0
    if len(persons)>=2:
        return 'dialogue',len(persons)
    if len(persons)==1:
        return 'character',1
    if person_text:
        return ('dialogue' if _has(text,[r'диалог',r'вдво[её]м',r'собеседник',r'друг на друга',r'разговар',r'dialogue',r'conversation']) else 'character'),1
    if scenery or any(x.startswith(('loc_','kitchen','living_room','garden_','house')) for x in ids):
        return 'environment',0
    return 'detail',0


def explicit_angle(text):
    return _has(text,[r'крупн(?:ый|ым) план',r'средн(?:ий|им) план',r'общ(?:ий|им) план',r'профил',r'крупный эмоциональный кадр',r'вид сзади',r'через плечо',r'овер[ -]?шолдер',r'close[ -]?up',r'medium shot',r'wide shot',r'over.the.shoulder',r'three.quarter'])


def intentional_look(text):
    return _has(text,[r'смотрит (?:прямо )?в камер',r'взгляд (?:прямо )?в камер',r'обраща[ея]тся к зрител',r'looking (?:directly )?at (?:the )?camera',r'looking at viewer',r'direct eye contact with camera'])


def plan(index,row):
    if not isinstance(row,dict):raise TypeError('Scene must be a mapping')
    typ,n=classify(row)
    content=(_string(row.get('prompt'))+' '+_string(row.get('anchor'))).lower()
    chosen=SHOT_TYPES[index % len(SHOT_TYPES)]
    if typ=='environment':
        chosen=('широкий контекстный план пространства','средний план архитектурной детали','ракурс с глубиной пространства')[index%3]
        gaze='не применяется: персонажей в кадре нет'
    elif typ=='detail':
        chosen=('крупная деталь сюжетного объекта','натюрморт предмета в естественном окружении','деталь с пространственным контекстом')[index%3]
        gaze='не применяется: акцент на предмете'
    elif typ=='character':
        if index%3==0:chosen='средний план героя в окружающем пространстве'
        elif index%3==1:chosen='три четверти, естественный жест или движение'
        else:chosen='крупный эмоциональный план без портретного позирования'
        gaze='взгляд на партнёра по сцене, объект действия или в сторону; не в объектив'
    else:
        # multiple identifiable performers; no invented identities or relational claims
        chosen=('средний двухплановый кадр диалога','через плечо говорящего, реакция второго','полупрофиль, герои взаимодействуют друг с другом')[index%3]
        gaze='на собеседника или на предмет взаимодействия; не в объектив'
    angle_source='исходный промпт' if explicit_angle(content) else 'автоматическая композиция'
    if explicit_angle(content):chosen='сохранить явно заданный в исходном промпте план/ракурс'
    if intentional_look(content):gaze='сохранить осознанно заданный взгляд в камеру по сценарию'
    return {'shot':index+1,'kind':typ,'people':n,'composition':chosen,'gaze':gaze,'composition_source':angle_source,'anchor':_string(row.get('anchor'))[:120]}


def apply(index,prompt,rows):
    """Append instructions only to the generation-time prompt; preserve source text."""
    if not isinstance(prompt,str) or not prompt.strip():return prompt
    if MARKER in prompt:return prompt
    if not 0<=index<len(rows):return prompt
    s=plan(index,rows[index])
    instructions=[MARKER,
       'Режиссёрская организация этой сцены (не менять сюжет и референсы):',
       'Постановка: '+s['composition']+'.',
       'Взгляд: '+s['gaze']+'.',
       'Наблюдаемая естественная ситуация, а не рекламный постер: персонажи заняты действием, позы и эмоции соответствуют исходному сценарию.',
       'Сохранять утверждённые внешность, одежду, эпоху, обстановку и реквизит согласно прикреплённым референсам.',
       'Не добавлять незаявленных героев или предметов, не дублировать соседнюю композицию без сюжетной необходимости.',
    ]
    return prompt.rstrip()+'\n\n'+'\n'.join(instructions)


def preview(rows):
    lines=['РЕЖИССЁРСКИЙ ПЛАН ГЛАВЫ — ОФЛАЙН',
           'Это предложения по постановке. Сохранённые промпты и кадры НЕ меняются.',
           'Заданные в исходном промпте планы и намеренные взгляды в камеру сохраняются.','']
    for i,r in enumerate(rows):
        s=plan(i,r)
        ready='кадр/кандидат задан' if r.get('image') or r.get('leo_candidate') else 'без кадра'
        lines.extend([f'{i+1:03d}: {s["kind"]} | {ready}',
            f'    {s["anchor"]}',
            f'    Ракурс: {s["composition"]}',
            f'    Взгляд: {s["gaze"]}', ''])
    return '\n'.join(lines)
