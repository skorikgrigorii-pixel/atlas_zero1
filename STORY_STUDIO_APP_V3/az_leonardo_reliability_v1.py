# -*- coding: utf-8 -*-
"""Stage 5: classify Leonardo attempts; never submit jobs here. Offline only."""
from __future__ import annotations
import json
from pathlib import Path

FAILED_WORDS=('finished with status FAILED','"status":"FAILED"','"status": "FAILED"')
CREDIT_WORDS=('insufficient tokens','insufficient credits')

def read_json(path):
    try:
        with Path(path).open(encoding='utf-8') as f:return json.load(f)
    except (ValueError,TypeError,OSError):return {}

def response_detail(resp):
    status=resp.get('http_status')
    raw=resp.get('body',{})
    try:body=json.loads(raw) if isinstance(raw,str) else raw
    except (ValueError,TypeError):body={'message':str(raw)[:200]}
    if isinstance(body,list):items=body
    elif isinstance(body,dict):items=body.get('errors') or body.get('error') or [body]
    else:items=[{'message':str(body)}]
    if not isinstance(items,list):items=[items]
    messages=[];codes=[]
    for item in items:
        if isinstance(item,dict):
            msg=item.get('message') or item.get('details') or ''
            ext=item.get('extensions') or {}
            code=(ext.get('statusCode') or ext.get('code')) if isinstance(ext,dict) else None
            if code:codes.append(str(code))
            if msg:messages.append(str(msg))
    return {'http_status':status,'api_codes':codes,'messages':messages,'body':body}

def classify_attempt(attempt_dir):
    p=Path(attempt_dir)
    record=read_json(p/'request.json')
    response=read_json(p/'response.json')
    result=read_json(p/'result.json')
    err=str(record.get('error') or '')
    text=(err+' '+str(result.get('status',''))).lower()
    info=response_detail(response) if response else {}
    msgs=' '.join(info.get('messages',[])).lower()
    gid=record.get('generation_id')
    if not gid:
        body=info.get('body')
        if isinstance(body,dict):
            node=body.get('generate')
            if isinstance(node,dict):gid=node.get('generationId') or node.get('generation_id')
    photo=record.get('image')
    if photo and Path(photo).is_file() and record.get('status')=='DOWNLOADED':
        return {'state':'DOWNLOADED','generation_id':gid,'reason':'Изображение загружено'}
    if 'failed' in text and ('finished with status' in text or str(result.get('status','')).lower()=='failed'):
        return {'state':'FAILED','generation_id':gid,'reason':'Leonardo сообщил FAILED; автоматического повтора не будет'}
    if any(word in msgs for word in CREDIT_WORDS) or any(word in err.lower() for word in CREDIT_WORDS):
        return {'state':'FAILED','generation_id':gid,'reason':'Недостаточно API-кредитов'}
    if response and (info.get('http_status') not in (None,200,201,202)):
        return {'state':'FAILED','generation_id':gid,'reason':'HTTP '+str(info.get('http_status'))}
    if msgs and not gid:
        return {'state':'HOLD','generation_id':None,'reason':'API вернул сообщение без ID: '+', '.join(info['messages'])[:160]}
    if gid:return {'state':'RECOVERABLE','generation_id':gid,'reason':'Есть ID; сначала получение результата без нового создания'}
    if record or response:
        return {'state':'HOLD','generation_id':None,'reason':'Отправка могла начаться, но ID не сохранён; требуется проверка истории Leonardo'}
    return {'state':'NONE','generation_id':None,'reason':'Нет попыток'}

def classify_history(shot_dir):
    root=Path(shot_dir)
    paths=sorted(root.glob('*/request.json'),key=lambda p:p.stat().st_mtime,reverse=True) if root.is_dir() else []
    if not paths:return {'state':'NONE','reason':'Нет прежних попыток'}
    return classify_attempt(paths[0].parent)

def install_leonardo(module):
    """Wrap receive to annotate terminal failure; no changes to provider or external API."""
    if getattr(module,'_az_reliability_stage5',False):return
    old_receive=module.receive
    def receive_guard(p,gid,dest,record,log):
        try:return old_receive(p,gid,dest,record,log)
        except Exception as exc:
            message=str(exc)
            if 'finished with status FAILED' in message:
                record.update(status='FAILED',generation_id=gid,terminal_failure=True,error=message.replace(p.api_key,'[REDACTED]') if getattr(p,'api_key',None) else message)
                module.c.write(Path(dest)/'request.json',record)
            raise
    module.receive=receive_guard
    old_recoverable=module.recoverable
    def recoverable_guard(shot_dir):
        status=classify_history(shot_dir)
        if status['state'] in ('FAILED','HOLD','DOWNLOADED'):return None
        return old_recoverable(shot_dir)
    module.recoverable=recoverable_guard
    old_submit=module.submit
    def submit_guard(p,payload,dest):
        resp=old_submit(p,payload,dest)
        if not module.generation_id(resp):
            d=response_detail({'http_status':200,'body':resp})
            if d['messages']:
                raise RuntimeError('Leonardo API: '+ '; '.join(d['messages'])[:300] +'. ID генерации не получен; перед повтором проверьте историю.')
        return resp
    module.submit=submit_guard
    module._az_reliability_stage5=True
