# -*- coding: utf-8 -*-
"""Non-destructive bulk-reference fix and batch Leonardo for existing Story Studio V3.3.5.
No provider calls until GUI obtains explicit user approval.
"""
import json
import re
import threading
import uuid
import az_leonardo_profiles as az_lp
import az_leonardo_auto_director as az_auto
import az_leonardo_reliability_v1 as az_rel5
import az_production_review_v1 as az_review
from pathlib import Path
from tkinter import messagebox as mb


def _safe_suggestions(row, refs):
    """Only unambiguous exact identity from original scene metadata; no costume guessing."""
    approved = [v for v in refs if v.get('status') == 'APPROVED' and Path(v.get('file', '')).is_file()]
    byobj = {}
    for r in approved:
        tags = r.get('tags') or []
        if len(tags) >= 2:
            byobj.setdefault(str(tags[0]), []).append((str(tags[1]), r['id']))
    out = []
    missing = []
    for original in row.get('az_requested_reference_ids', []):
        choices = byobj.get(original, [])
        if original.startswith('CHAR_'):
            found = [rid for typ, rid in choices if typ == 'portrait']
        elif original.startswith('LOC_'):
            found = [rid for typ, rid in choices if typ == 'location']
        elif original.startswith('PROP_'):
            found = [rid for typ, rid in choices if typ == 'prop']
        elif original.startswith('COST_'):
            found = [rid for typ, rid in choices if typ.startswith('costume')]
        else:
            found = []
        if len(found) == 1:
            if found[0] not in out: out.append(found[0])
        elif not found:
            missing.append(original)
        else:
            missing.append(original + ' (несколько вариантов)')
    return out, missing


def safe_auto_all_refs(studio):
    """Never reset confirmation, image, candidate, or manually added references."""
    if not studio.rows: raise ValueError('Нет сцен')
    if studio.selected is not None:
        row = studio.rows[studio.selected]
        edited = (studio.prompt.get('1.0','end-1c').strip() != row.get('prompt','').strip() or
                  studio.anchor.get('1.0','end-1c').strip() != row.get('anchor','').strip() or
                  [x.strip() for x in studio.ref_ids.get().split(',') if x.strip()] != row.get('refs',[]))
        if edited: raise ValueError('Сохраните изменения текущей сцены перед пакетным подбором')
    unchanged = added = skipped = 0
    known = {r['id'] for r in studio.refs if r.get('status') == 'APPROVED'}
    for row in studio.rows:
        if row.get('refs_confirmed'):
            unchanged += 1
            continue
        original = [v for v in row.get('refs',[]) if v in known]
        if row.get('az_requested_reference_ids'):
            proposed, missing = _safe_suggestions(row, studio.refs)
        else:
            proposed, missing = [], ['нет исходной схемы сцены']
        merged = list(dict.fromkeys(original + proposed))
        # Preserve all original assignments and retain unresolved status; do not assert approval.
        if len(merged) <= 6:
            if merged != row.get('refs',[]):
                row['refs'] = merged
                added += 1
            else:
                skipped += 1
        else:
            skipped += 1
    selected = studio.selected
    studio.refresh_rows()
    if selected is not None and selected < len(studio.rows):
        studio.tree.selection_set(str(selected));studio.select_scene()
    studio.save()
    studio.status.set(f'Подбор безопасен: {unchanged} подтверждений сохранено; {added} сцен дополнено; {skipped} без изменений. Новые привязки требуют приёмки.')
    mb.showinfo('Референсы без потерь',
                f'Подтверждения сохранены: {unchanged}\nДополнены назначения: {added}\nБез изменений: {skipped}\n\nФотографии и результаты Leonardo не затронуты.\nНовые назначения требуют приёмки.',parent=studio)


def _ready_jobs(studio, core, leo):
    jobs=[];skip={'ready_image':[],'pending_review':[],'unfinished_refs':[],'recoverable':[],'blocked':[]}
    for i,row in enumerate(studio.rows):
        if row.get('image') and Path(row['image']).is_file():
            skip['ready_image'].append(i+1);continue
        if row.get('leo_candidate') and Path(row['leo_candidate']).is_file():
            skip['pending_review'].append(i+1);continue
        folder=studio.current/'leonardo'/f'SHOT_{i+1:03d}'
        history=az_rel5.classify_history(folder)
        if history['state'] in ('HOLD','FAILED') and not az_review.unlocked(folder):
            skip['blocked'].append(i+1);continue
        if leo.recoverable(folder):
            skip['recoverable'].append(i+1);continue
        if not row.get('refs_confirmed') or not row.get('prompt','').strip() or row.get('prompt','').startswith('DRAFT'):
            skip['unfinished_refs'].append(i+1);continue
        try:
            refs=core.validate_refs(row,studio.refs)
            prev=studio.previous_frame(i,strict=True)
            if prev:refs.append(prev)
            if not 1<=len(refs)<=6:raise ValueError('Нужно 1–6 референсов')
            prompt=studio.continuity_prompt(i,row['prompt'])
            leo.prepare_prompt(prompt)
        except Exception:
            skip['unfinished_refs'].append(i+1);continue
        jobs.append((i,prompt,refs))
    return jobs,skip


def generate_chapter(studio, core, leo):
    if not studio.rows:raise ValueError('Нет сцен главы')
    if studio.selected is not None:
        row=studio.rows[studio.selected]
        if (studio.prompt.get('1.0','end-1c').strip() != row.get('prompt','').strip() or
            studio.anchor.get('1.0','end-1c').strip() != row.get('anchor','').strip() or
            [x.strip() for x in studio.ref_ids.get().split(',') if x.strip()] != row.get('refs',[])):
            raise ValueError('Есть несохранённые правки: сначала «Подтвердить и сохранить»')
    jobs,skip=_ready_jobs(studio,core,leo)
    if not jobs:
        mb.showinfo('Глава',
            'Нет сцен, готовых к платному запуску.\nГотовых фото: {}\nОжидают приёмки: {}\nОжидают подтверждения референсов: {}\nНужно восстановить без повторной генерации: {}\nЗаблокированы после сбоя/неясного ответа: {}'.format(*[len(skip[k]) for k in ('ready_image','pending_review','unfinished_refs','recoverable','blocked')]),parent=studio)
        return
    provider=studio.leo_provider()  # no paid call
    requested=studio.az_leo_profile.get()
    # Freeze one decision per ready job before user approval. These decisions
    # are reused in the worker, even if GUI state changes later.
    decisions=[]
    for i,prompt,refs in jobs:
        selected=az_auto.select(requested,prompt,refs)
        decisions.append(selected)
    number=len(jobs)
    counts={}
    for d in decisions:counts[d['profile']]=counts.get(d['profile'],0)+1
    breakdown=', '.join(f'{k}: {n}' for k,n in sorted(counts.items()))

    msg=(f'Проект {studio.project.get()}, глава {studio.chapter.get()}\n\n'
         f'Новых платных генераций: {number}\n'
         f'Готовых изображений пропущено: {len(skip["ready_image"])}\n'
         f'Уже полученные кандидаты пропущены: {len(skip["pending_review"])}\n'
         f'Не готовы референсы: {len(skip["unfinished_refs"])}\n'
         f'Есть ID восстановления (без повтора): {len(skip["recoverable"])}\n'
         f'Заблокировано после сбоя/неясного ответа: {len(skip["blocked"])}\n\n'
         f'Режим {requested}. По сценам: {breakdown}; 1 изображение на сцену.\n'
         'Стоимость зависит от тарифа Leonardo, точная сумма НЕ определена.\n'
         'Кадры будут сохранены как кандидаты и потребуют просмотра.\n\n'
         f'РАЗРЕШАЕТЕ {number} ПЛАТНЫХ ГЕНЕРАЦИЙ?')
    if not mb.askyesno('Подтверждение стоимости / глава',msg,parent=studio):return
    studio.busy=True;studio.freeze();studio.status.set(f'Leonardo: глава — 0/{number}')
    studio.progress.configure(mode='determinate',maximum=number,value=0)
    def worker():
        made=0;failures=[]
        for (i,prompt,refs),decision in zip(jobs,decisions):
            profile_name=decision['profile']
            dest=studio.current/'leonardo'/f'SHOT_{i+1:03d}'/uuid.uuid4().hex
            try:
                path=leo.generate(provider,prompt,refs,dest,
                    lambda s:studio.events.put(('status',f'Глава {made+1}/{number}, кадр {i+1:03d}: {s}')),profile_name=profile_name)
                done=threading.Event()
                studio.events.put(('az_batch_image',(i,str(path),done)))
                if not done.wait(timeout=120):raise RuntimeError('GUI не записал кандидат кадра: остановлено для предотвращения повторной оплаты')
                made+=1
                studio.events.put(('az_batch_progress',made))
            except Exception as e:
                reason=str(e).replace(provider.api_key,'[REDACTED]') if getattr(provider,'api_key',None) else str(e)
                failures.append((i+1,reason))
                studio.events.put(('status',f'Кадр {i+1:03d}: ошибка сохранена, перехожу к следующему'))
                if any(w in reason.lower() for w in az_rel5.CREDIT_WORDS):
                    failures.extend((j+1,'Остановлено: недостаточно API-кредитов; запрос не отправлен') for j,_,_ in jobs[jobs.index((i,prompt,refs))+1:])
                    break
                continue
        if failures:
            details='; '.join(f'{i:03d}: {msg.splitlines()[0][:110]}' for i,msg in failures)
            studio.events.put(('az_batch_done',(made,number,','.join(str(i) for i,_ in failures),details)))
        else:
            studio.events.put(('az_batch_done',(made,number,None,None)))
    threading.Thread(target=worker,daemon=True).start()


def recover_saved_candidates(studio):
    """Recover candidate pointers without silently approving their content."""
    changed=[]
    for i,row in enumerate(studio.rows,1):
        if (row.get('image') and Path(row['image']).is_file()) or (row.get('leo_candidate') and Path(row['leo_candidate']).is_file()):
            continue
        root=studio.current/'leonardo'/f'SHOT_{i:03d}'
        candidates=list(root.glob('*/candidate_01.*')) if root.is_dir() else []
        if not candidates:continue
        latest=max(candidates,key=lambda x:x.stat().st_mtime)
        row['leo_candidate']=str(latest.resolve());changed.append(i)
    if changed: studio.save()
    return changed
