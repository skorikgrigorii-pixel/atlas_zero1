# -*- coding: utf-8 -*-
"""Safe montage helper: reuse approved frames, never write to chapter rows."""
from pathlib import Path
import hashlib
import re


def find_existing_audio(repo, project, chapter, language='ES', current=''):
    """Only exact chapter audio is accepted, never the full-film track."""
    try:
        n = int(str(chapter))
    except (ValueError, TypeError):
        return None
    if current and Path(current).is_file():
        return Path(current)
    repo = Path(repo)
    project = str(project)
    lang = str(language).upper()
    candidates=[]
    for project_name in (project, 'STORY06' if project.upper() in ('STORY6','STORY06') else project):
        out = repo / 'AZ_PREPRODUCTION_PROJECTS' / project_name / f'{lang}_TTS_OUTPUT'
        candidates.extend((out / f'{project_name}_{lang}_CH{n:02}.mp3',out / f'{project_name}_{lang}_CH{n}.mp3'))
        # Extension fallback supports older completed narration.
        if out.is_dir():
            pattern=re.compile(r'(?:^|[_-])CH0*'+str(n)+r'(?:[_-]|\.)', re.I)
            for p in sorted(out.glob('*.mp3')):
                if pattern.search(p.name) and not re.search(r'FULL|PART',p.name,re.I):
                    candidates.append(p)
    if project == 'STORY05' and lang == 'ES':
        candidates.insert(0, Path.home()/'Downloads'/'STORY05_TTS_V2'/'STORY05_ES_TTS_V2'/'OUTPUT'/'CHAPTERS_CLEAN'/f'STORY05_ES_CH{n:02}_CLEAN.mp3')
    for p in candidates:
        if p.is_file() and p.stat().st_size>0:
            return p
    return None


def _verified_approved_image(row):
    raw = row.get('image') or ''
    if not raw: return None
    p=Path(raw)
    if not p.is_file() or p.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.bmp'):
        return None
    h=row.get('leo_approved_sha256')
    if h:
        got=hashlib.sha256(p.read_bytes()).hexdigest()
        if h.lower()!=got.lower():
            raise ValueError('SHA256 approved image differs: '+str(p))
    return str(p)


def montage_rows(rows):
    """Returns a new row list using only accepted scene.image paths.

    Missing visuals borrow a verified approved still from the nearest preceding
    scene (or from the next approved still at the start). Never touches state.
    """
    if not rows: raise ValueError('No scenes')
    accepted=[_verified_approved_image(r) for r in rows]
    inds=[i for i,p in enumerate(accepted) if p]
    if not inds: raise ValueError('No approved photos in this chapter')
    chosen=[]; held=0
    for i,r in enumerate(rows):
        image=accepted[i]
        if not image:
            preceding=[k for k in inds if k<i]
            src=preceding[-1] if preceding else inds[0]
            image=accepted[src];held+=1
        copy=dict(r)
        copy['image']=image
        copy.pop('leo_candidate',None)
        chosen.append(copy)
    return chosen, len(inds), held
