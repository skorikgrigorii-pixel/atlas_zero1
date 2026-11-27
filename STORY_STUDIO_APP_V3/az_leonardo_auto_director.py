# -*- coding: utf-8 -*-
"""Deterministic offline decision for per-shot Leonardo profile. No API calls."""
from __future__ import annotations
import re

AUTO = 'AUTO_DIRECTOR'


def _role(ref):
    rid = str(ref.get('id','')).casefold()
    kind = str(ref.get('kind','')).casefold()
    if kind == 'previous_generated_frame' or rid.startswith('continuity_'):
        return 'continuity'
    if 'costume_' in rid or kind in ('costume','wardrobe'):
        return 'costume'
    if '_portrait' in rid or '_fullbody' in rid or re.match(r'^char_\d',rid):
        return 'person'
    if rid.startswith(('loc_','living_room','kitchen','house','bedroom')) or kind in ('location','interior'):
        return 'location'
    if rid.startswith('prop_') or kind == 'prop':
        return 'prop'
    return 'other'


def select(requested, prompt, refs):
    """Return actual API profile and a human-readable reason; no model invocation.

    An explicit manual selection always wins. AUTO_DIRECTOR chooses the
    film style for character-led, wardrobe and multi-person scenes and
    browser-matching Dynamic for establishing scenery and objects.
    """
    import az_leonardo_profiles as lp
    if requested != AUTO:
        lp.get_profile(requested)
        return {'profile':requested,'reason':'Выбран вручную','roles':{}}
    roles = {}
    for r in refs:
        role = _role(r)
        roles[role]=roles.get(role,0)+1
    text=(prompt or '').lower()
    costume=roles.get('costume',0)>0
    people=roles.get('person',0)>0
    continuity=roles.get('continuity',0)>0
    # A person can be identified by text alone, even if only an environment
    # image was supplied. Avoid specific named-actor assumptions.
    character_action=bool(re.search(r'\b(женщин[а-я]*|мужчин[а-я]*|девушк[а-я]*|граф[а-я]*|леди|эмили[а-я]*|ричард[а-я]*|лаура|матео|char_\d+|portrait|person|woman|man|couple|dress|плать[а-я]*|взгляд[а-я]*|лиц[а-я]*|диалог[а-я]*)\b',text))
    if costume or people or continuity or character_action:
        reasons=[]
        if costume: reasons.append('костюм')
        if people: reasons.append('персонаж')
        if continuity: reasons.append('предыдущий кадр')
        if character_action and not people: reasons.append('действие с героем')
        return {'profile':'FILM_CONSISTENCY','reason':'Приоритет киношной сцены: '+', '.join(reasons),'roles':roles}
    return {'profile':'MANUAL_MATCH','reason':'Локация / предмет / общий план без выделенного персонажа','roles':roles}
