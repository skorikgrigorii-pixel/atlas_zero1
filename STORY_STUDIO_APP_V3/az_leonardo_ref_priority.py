# -*- coding: utf-8 -*-
"""Stage 3: deterministic, offline image-reference strengths for Leonardo V2."""
from __future__ import annotations
import re

ROLE_TO_STRENGTH = {'face':'HIGH', 'costume':'HIGH', 'continuity':'MID',
                    'location':'MID', 'prop':'LOW', 'other':'MID'}


def role_of(ref):
    rid = str(ref.get('id', '') or '').casefold()
    kind = str(ref.get('kind', '') or '').casefold()
    tags = ref.get('tags') or []
    values = [str(x).casefold() for x in tags] if isinstance(tags, (list,tuple)) else []
    if kind == 'previous_generated_frame' or rid.startswith('continuity_'):
        return 'continuity'
    if 'costume_' in rid or rid.startswith('cost_') or kind in ('costume','wardrobe') or any('costume' in x or x == 'wardrobe' for x in values):
        return 'costume'
    if '_portrait' in rid or '_fullbody' in rid or kind in ('portrait','character','person') or any(x in ('portrait','fullbody','character') for x in values):
        return 'face'
    if rid.startswith(('loc_','living_room','kitchen','house','bedroom','garden_','workshop_')) or kind in ('location','interior','exterior') or any(x in ('location','interior','exterior','kitchen','living room') for x in values):
        return 'location'
    if rid.startswith('prop_') or kind == 'prop' or 'prop' in values:
        return 'prop'
    if re.match(r'^char_\d',rid):
        return 'face'
    return 'other'


def plan(profile_name, refs):
    """Retain caller's exact reference selection and order; no changes on disk."""
    if not 1 <= len(refs) <= 6:
        raise ValueError('Для Leonardo допускается 1–6 референсов')
    result = []
    for ref in refs:
        role = role_of(ref)
        # CURRENT_API is the exact original baseline (never silently change it).
        if profile_name == 'CURRENT_API':
            strength = 'MID' if role == 'continuity' else 'HIGH'
        else:
            strength = ROLE_TO_STRENGTH[role]
        result.append({'id':str(ref.get('id','')), 'role':role, 'strength':strength})
    return result


def make_inputs(profile_name, refs, uploaded_ids):
    if len(refs) != len(uploaded_ids):
        raise ValueError('Число загруженных референсов не соответствует назначениям')
    decisions = plan(profile_name, refs)
    return [{'image':{'id':str(uploaded),'type':'UPLOADED'},'strength':item['strength']}
            for item,uploaded in zip(decisions,uploaded_ids)]


def preview(profile_name, refs):
    return '\n'.join(f"{r['id']}: {r['role']} → {r['strength']}" for r in plan(profile_name,refs))
