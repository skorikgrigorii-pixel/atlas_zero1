"""Art department handoff on approved screenplay. No billing or calls on import.

Existing V4 planner is the sole generator of reference prompts. This module
coordinates and audits its results, without editing approved images or script.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timezone


def prepare(project):
    from az_script_approval import approval_status
    from az_reference_planner import planned_batches, entries
    if approval_status(project) != 'approved':
        raise ValueError('Художественный пакет требует неизменённого утверждённого сценария')
    items = entries(project)
    if not items:
        raise ValueError('В художественной концепции нет объектов для планирования')
    batches = planned_batches(project)
    return {'objects': len(items), 'pending': sum(len(x) for x in batches),
            'calls': len(batches), 'batches': batches}


def report(project):
    from az_reference_planner import entries, load_plan
    from az_script_approval import approval_status
    objects = []
    for group, obj in entries(project):
        plan = load_plan(project, obj['id'])
        objects.append({'id':obj['id'], 'name':str(obj.get('name') or obj.get('description') or '')[:180],
                        'department': {'Персонажи':'character_and_costume', 'Локации':'production_design', 'Реквизит':'props'}[group],
                        'status':'planned' if plan else 'pending',
                        'slots': ([{'id':s['slot'],'label':s['label'],'reason':s.get('reason','')}
                                   for s in plan['slots']] if plan else [])})
    return {'schema':1,'project':project.project, 'script_status':approval_status(project),
            'generated_at_utc':datetime.now(timezone.utc).isoformat(),
            'objects':objects, 'complete':bool(objects) and all(x['status']=='planned' for x in objects)}


def save_report(project):
    from az_reference_studio import _atomic
    data = report(project)
    target = project.folder / 'REFERENCES' / 'ART_DEPARTMENT_REPORT.json'
    _atomic(target, data)
    return target, data


def run(project, *, model, progress=None):
    """Make paid V4 calls only AFTER the GUI asked for explicit consent."""
    from az_reference_planner import generate_plans
    info = prepare(project)
    if info['calls']:
        generate_plans(project, info['batches'], model=model, progress=progress)
    return save_report(project)
