"""ATLAS ZERO V8: dependency-aware batch image candidates, NEVER auto-approve.

No network calls are performed by this module until explicitly called by GUI.
"""
from __future__ import annotations
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Job:
    object_id: str
    group: str
    slot: str
    label: str
    prompt: str
    source: Path | None
    source_sha256: str | None
    directory: Path
    size: str


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _approved(base, oid, sid):
    from az_reference_studio_v3 import _approved_image
    return _approved_image(base, oid, sid)


def _members(project):
    from az_reference_planner import entries, load_plan
    from az_location_views import groups, primary, camera_slots
    concept = project.state.get('results', {}).get('concept', {})
    families = groups(concept.get('locations', []))
    roots = {fid: primary(members)['id'] for fid, members in families.items()}
    results=[]
    for group, obj in entries(project):
        plan=load_plan(project,obj['id'])
        if not plan:
            continue
        if group == 'Персонажи':
            slots=[(s['slot'],s['label']) for s in plan['slots']]
        elif group == 'Локации':
            from az_location_views import family_id
            slots=camera_slots(project.folder/'REFERENCES',family_id(obj['id']))
        else:
            slots=[('prop','Реквизит')]
        for slot,label in slots:
            results.append((group,obj,plan,slot,label,roots))
    return results


def _prompt(project,group,obj,plan,sid):
    base=project.folder/'REFERENCES'
    p=base/obj['id']/'SLOTS'/sid/'prompt.txt'
    if p.is_file():
        value=p.read_text(encoding='utf-8-sig').strip()
        # Don't reuse previously contaminated legacy prompts.
        if value and not any(t in value for t in ('Film visual style:', 'Story setting:')):
            return value
    entry=next((v for v in plan['slots'] if v['slot']==sid),None)
    if entry:
        return entry['prompt'].strip()
    if group=='Локации' and sid.startswith('location_view_'):
        from az_location_views import family_id, read, prompt as view_prompt
        views=read(base,family_id(obj['id']))
        camera=next((x for x in views if x['slot']==sid),None)
        basic=next((x for x in plan['slots'] if x['slot']=='location'),None)
        if camera and basic:
            from az_reference_studio_v3 import _location_master_id
            concept=project.state.get('results',{}).get('concept',{})
            return view_prompt(basic['prompt'],camera['label'],variant=obj['id']!=_location_master_id(concept,obj))
    raise ValueError('No prompt available for '+obj['id']+':'+sid)


def _source(base,group,oid,sid,roots):
    if group=='Персонажи':
        return _approved(base,oid,'portrait') if sid!='portrait' else None, sid!='portrait'
    if group=='Локации':
        master=roots[re.sub(r'_V\d+$','',oid,flags=re.I)]
        if oid==master and sid=='location':
            return None,False
        if sid=='location':
            return _approved(base,master,'location'),True
        if sid.startswith('location_view_'):
            return _approved(base, master, sid if oid!=master else 'location'),True
    return None,False


def _candidate_matches(directory, source_sha, base=None, oid=None, sid=None):
    """Skip only nonrejected candidates linked to current master. No silent duplicates."""
    def read_json(p):
        return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else None
    rejected=set((read_json(directory/'rejected.json') or {}).get('hashes', []))
    paths=list(directory.glob('candidate_*.png'))
    if base is not None and sid=='location':
        paths += list((base/oid).glob('candidate_*.png'))
    if base is not None and sid in ('portrait','fullbody'):
        aliases={'portrait':'Emilia_portrait_candidate.png','fullbody':'Emilia_fullbody_candidate.png'}
        path=base/oid/aliases[sid]
        if path.exists():paths.append(path)
    for f in paths:
        if _digest(f) in rejected:
            continue
        if source_sha is None:
            # Unlinked candidates on master slots are still reviewable.
            return True
        m=read_json(f.with_suffix('.json'))
        if m and m.get('source_sha256')==source_sha:
            return True
    return False


def preview(project):
    """Dry run. One job per empty/unapproved slot with satisfied dependencies.

    Returns jobs, blocked count, existing candidate count, approved count.
    Never makes a request or modifies any project files.
    """
    base=project.folder/'REFERENCES'
    jobs=[];blocked=[]; existing=[]; approved=[]
    for group,obj,plan,sid,label,roots in _members(project):
        oid=obj['id']; directory=base/oid/'SLOTS'/sid
        # Do not overwrite any approved ref; stale refs require explicit human action.
        if _approved(base,oid,sid) is not None:
            approved.append((oid,sid))
            continue
        source,required=_source(base,group,oid,sid,roots)
        if required and source is None:
            blocked.append((oid,sid,'Требуется утверждённый MASTER'))
            continue
        sha=_digest(source) if source is not None else None
        if _candidate_matches(directory,sha,base,oid,sid):
            existing.append((oid,sid))
            continue
        prompt=_prompt(project,group,obj,plan,sid)
        if len(prompt)<30:
            blocked.append((oid,sid,'Нет подходящего промпта'))
            continue
        if group=='Локации':
            prefix='EMPTY architectural reference, NO PEOPLE, no characters, no silhouettes. '
            if source is not None:
                prefix+=('EDIT THE SUPPLIED APPROVED REFERENCE OF THIS EXACT PLACE. '
                         'Preserve wall geometry, doors, windows, fireplace and fixed architectural elements. '
                         + ('Change the camera viewpoint without redesigning the location. ' if oid==roots.get(re.sub(r'_V\d+$','',oid,flags=re.I)) and sid!='location' else 'Preserve viewpoint; apply only the specified state change. '))
            prompt=prefix+prompt
        elif group=='Персонажи' and sid!='portrait':
            prompt=('Use the supplied APPROVED portrait to preserve the exact facial identity. '
                    'Exactly one person, head and shoes fully visible for full-body and costume references. '+prompt)
        jobs.append(Job(oid,group,sid,label,prompt,source,sha,directory,
                        '1536x1024' if group=='Локации' else '1024x1536'))
    return {'jobs':jobs,'blocked':blocked,'existing':existing,'approved':approved}


def perform_job(job, model, key):
    """One paid Image API call; caller MUST confirm batch first."""
    from az_reference_studio import _image_request, _atomic
    job.directory.mkdir(parents=True,exist_ok=True)
    # The source could have changed during the batch; refuse to use stale dependency.
    if job.source is not None and (not job.source.exists() or _digest(job.source)!=job.source_sha256):
        raise ValueError('MASTER changed during generation: '+job.object_id+':'+job.slot)
    content=_image_request(key,model,job.prompt,job.source,job.size)
    dest=job.directory/('candidate_'+uuid.uuid4().hex[:12]+'.png')
    temp=dest.with_suffix('.tmp')
    try:
        temp.write_bytes(content)
        temp.replace(dest)
        _atomic(dest.with_suffix('.json'),{'schema':1,'object_id':job.object_id,'slot':job.slot,
                 'source_sha256':job.source_sha256,'source_path':str(job.source) if job.source else None,
                 'generation_kind':'image_edit' if job.source else 'image_generation',
                 'prompt_sha256':hashlib.sha256(job.prompt.encode('utf-8')).hexdigest(),
                 'review_status':'pending_human_review','approved':False})
    finally:
        temp.unlink(missing_ok=True)
    return dest
