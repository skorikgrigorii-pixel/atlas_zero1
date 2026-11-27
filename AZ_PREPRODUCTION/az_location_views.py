"""Project independent location camera views; no API calls or reference mutations on import."""
from __future__ import annotations
import json
import re
import uuid
from pathlib import Path

_SLOT = re.compile(r'^location_view_[a-z0-9]{8,20}$')

def family_id(object_id):
    return re.sub(r'_V\d+$', '', str(object_id), flags=re.I)

def groups(locations):
    """Keep original concept order, grouping only IDs that encode a shared place."""
    result = {}
    for obj in locations:
        fid = family_id(obj['id'])
        result.setdefault(fid, []).append(obj)
    return result

def primary(members):
    """The current V3 recognises the lowest V number as canonical MASTER."""
    return min(members, key=lambda x: (int(re.search(r'_V(\d+)$', x['id'], re.I).group(1)) if re.search(r'_V(\d+)$', x['id'], re.I) else 0, x['id']))

def path(base, fid):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,90}', fid):
        raise ValueError('Invalid location family ID')
    return Path(base) / 'LOCATION_FAMILIES' / fid / 'views.json'

def read(base, fid):
    p = path(base, fid)
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding='utf-8-sig'))
    if data.get('family_id') != fid or not isinstance(data.get('views'), list):
        raise ValueError('Invalid location views manifest: ' + fid)
    result=[]; seen=set()
    for item in data['views']:
        sid=item.get('slot'); label=item.get('label')
        if not isinstance(sid,str) or not _SLOT.fullmatch(sid) or not isinstance(label,str) or not (3<=len(label.strip())<=100) or sid in seen:
            raise ValueError('Invalid camera view in ' + fid)
        seen.add(sid); result.append({'slot':sid,'label':label.strip()})
    return result

def add(base, fid, label):
    label=label.strip()
    if not 3<=len(label)<=100 or any(x in label for x in '\r\n\t'):
        raise ValueError('Укажите конкретный ракурс (3–100 символов)')
    existing=read(base,fid)
    if any(v['label'].casefold()==label.casefold() for v in existing):
        raise ValueError('Этот ракурс уже существует')
    # File is under REFERENCES only; all approved image manifests remain untouched.
    from az_reference_studio import _atomic
    slot='location_view_'+uuid.uuid4().hex[:12]
    updated=existing+[{'slot':slot, 'label':label}]
    _atomic(path(base,fid), {'schema':1,'family_id':fid,'views':updated})
    return slot

def camera_slots(base,fid):
    return [('location','Основной вид / MASTER')]+[(x['slot'],'Ракурс: '+x['label']) for x in read(base,fid)]

def prompt(base_prompt, camera_label, *, variant):
    # Never put story exposition in an image request.
    direction = ('Requested viewpoint, SAME AS THE APPROVED CAMERA IMAGE: ' if variant else 'Requested NEW camera viewpoint: ') + camera_label + '. '
    directive=(
      'Architectural continuity reference, EMPTY location, absolutely no humans, characters or silhouettes. '
      'Use the supplied approved image of this exact place as spatial reference. '
      + direction
      +       'Keep one coherent room or building: the same door/window count and positions, fireplace, structural walls, '
      'material palette and fixed furniture. Do not mirror or redesign the space. '
      'A different viewpoint is not a change in architecture; use a physically plausible camera placement. '
      + ('Match the state-specific changes described here while preserving the chosen camera viewpoint. ' if variant else '')
    )
    return directive+'\n'+base_prompt
