# -*- coding: utf-8 -*-
"""Studio adapter. Reuses installed RC2 HTTP, polling and download provider."""
import json, os, uuid, mimetypes, urllib.request, urllib.parse, urllib.error, sys
from pathlib import Path
import studio_core as c
import az_leonardo_profiles as az_lp
import az_leonardo_ref_priority as az_rp
import az_leonardo_reliability_v1 as az_rel5
MODEL='gemini-2.5-flash-image'

def provider(repo,key=None):
    # Load exact installed provider without importing unrelated enterprise startup.
    import importlib.util
    p=Path(repo)/'src'/'az_enterprise'/'core'/'leonardo_provider_rc2.py'
    spec=importlib.util.spec_from_file_location('az_studio_rc2_provider',p)
    if spec is None or spec.loader is None:raise RuntimeError('Leonardo Provider не найден')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    # Same environment configuration as the enterprise launcher; never print secrets.
    env_file=Path(repo)/'.env'
    if env_file.is_file():
        try:
            from dotenv import load_dotenv
        except ImportError:
            if not (key or os.getenv('LEONARDO_API_KEY')):
                raise RuntimeError('Не найден штатный модуль python-dotenv в окружении AZ.') from None
        else:
            load_dotenv(dotenv_path=env_file,override=False)
    return m.LeonardoProviderRC2(api_key=key,maximum_wait_sec=600)

def upload(p,ref):
    path=Path(ref['file']); ext=path.suffix.lower().lstrip('.')
    if ext not in ('png','jpg','jpeg','webp'):raise ValueError('Неподдерживаемый формат: '+path.name)
    blob=path.read_bytes()
    import hashlib
    if hashlib.sha256(blob).hexdigest()!=ref['sha256']:raise ValueError('Референс изменился: '+path.name)
    if len(blob)>20*1024*1024:raise ValueError('Референс больше 20 МБ: '+path.name)
    data=p._request_json(method='POST',path='/init-image',payload={'extension':ext})['uploadInitImage']
    fields=data['fields'];fields=json.loads(fields) if isinstance(fields,str) else fields
    url=data['url'];u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or not u.hostname:raise ValueError('Некорректный URL загрузки')
    boundary='AZ'+uuid.uuid4().hex; parts=[]
    for k,v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="reference.{ext}"\r\nContent-Type: {mimetypes.guess_type(path.name)[0] or "application/octet-stream"}\r\n\r\n'.encode(),blob,f'\r\n--{boundary}--\r\n'.encode()])
    req=urllib.request.Request(url,data=b''.join(parts),headers={'Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=120) as resp:
            if resp.status not in (200,201,204):raise RuntimeError('Загрузка референса: HTTP '+str(resp.status))
    except Exception as e:raise RuntimeError('Ошибка загрузки референса: '+path.name+' ('+type(e).__name__+')') from None
    return str(data['id'])

def submit(p,payload,dest):
    # Capture the exact HTTP response (no request headers or key) before parsing.
    req=urllib.request.Request('https://cloud.leonardo.ai/api/rest/v2/generations',data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),method='POST',headers={'Authorization':'Bearer '+p.api_key,'Accept':'application/json','Content-Type':'application/json; charset=utf-8'})
    try:
        with urllib.request.urlopen(req,timeout=120) as response:
            status=response.status;raw=response.read()
    except urllib.error.HTTPError as e:
        status=e.code;raw=e.read()
    body=raw.decode('utf-8',errors='replace').replace(p.api_key,'[REDACTED]')
    c.write(dest/'response.json',{'http_status':status,'body':body})
    if not 200<=status<300:raise RuntimeError(f'Leonardo HTTP {status}: '+body[:500])
    try:resp=json.loads(body)
    except ValueError:raise RuntimeError('Leonardo: ответ не JSON. См. response.json') from None
    return resp

def generation_id(resp):
    if not isinstance(resp,dict) or resp.get('error') or resp.get('errors'):return None
    candidates=[resp]
    for name in ('generate','data','sdGenerationJob','generation','result'):
        x=resp.get(name)
        if isinstance(x,dict):
            candidates.append(x)
            for sub in ('generate','sdGenerationJob','generation'):
                if isinstance(x.get(sub),dict):candidates.append(x[sub])
    for x in candidates:
        value=x.get('generationId') or x.get('generation_id') or x.get('id')
        if isinstance(value,str):
            try:return str(uuid.UUID(value))
            except ValueError:pass
    return None

def prepare_prompt(prompt):
    if not isinstance(prompt,str) or not prompt.strip() or prompt.lstrip().startswith("DRAFT"):
        raise ValueError("Доработайте промпт")
    return prompt

def generate(p,prompt,refs,dest,log,profile_name=None):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False)
    selected=profile_name or az_lp.DEFAULT;profile=az_lp.get_profile(selected)
    record={'model':profile['model'],'profile':selected,'profile_config':profile,'prompt':prompt,'references':[{k:r[k] for k in ('id','file','sha256')} for r in refs],'status':'PREPARING'}
    journal=dest/'request.json';c.write(journal,record)
    try:
        if not 1<=len(refs)<=6:raise ValueError('Для первого режима требуется 1–6 референсов')
        submitted_prompt=prepare_prompt(prompt)
        record['prompt_sent']=submitted_prompt;c.write(journal,record)
        # Freeze the role/strength plan before any upload; log it in request.json.
        ref_plan=az_rp.plan(selected,refs)
        record['reference_plan']=ref_plan
        c.write(journal,record)
        uploaded=[]
        for i,r in enumerate(refs,1):
            log(f'Leonardo: загрузка референса {i}/{len(refs)}')
            uploaded.append(upload(p,r))
        inputs=az_rp.make_inputs(selected,refs,uploaded)
        payload=az_lp.build_payload(selected,submitted_prompt,inputs)
        record.update(status='SUBMITTING',payload=payload);c.write(journal,record)
        log('Leonardo: отправка одной генерации')
        resp=submit(p,payload,dest)
        gid=generation_id(resp)
        if not gid:raise RuntimeError('Нет generationId; проверьте response.json и историю Leonardo перед повтором')
        record.update(status='SUBMITTED',generation_id=gid,api_credit_cost=resp.get('apiCreditCost'));c.write(journal,record)
        record['cost']=resp.get('generate',{}).get('cost') if isinstance(resp.get('generate'),dict) else None
        return receive(p,gid,dest,record,log)
    except Exception as e:
        record.update(status='ERROR',error=str(e).replace(p.api_key,'[REDACTED]') if p.api_key else str(e));c.write(journal,record);raise RuntimeError(record['error']+'\nЖурнал: '+str(journal)+'\nАвтоповтор отключён.') from None


def ascii_image_url(url):
    # Preserve existing percent escapes and all ASCII bytes (including signed query).
    u=urllib.parse.urlsplit(url)
    if u.scheme.lower()!='https' or not u.hostname or u.username or u.password:
        raise ValueError('Некорректный HTTPS URL изображения')
    return ''.join(ch if ord(ch)<128 else urllib.parse.quote(ch,safe='') for ch in url)


def receive(p,gid,dest,record,log):
    dest=Path(dest);journal=dest/'request.json'
    record.update(status='SUBMITTED',generation_id=gid);c.write(journal,record)
    log('Leonardo: получен ID, ожидаем изображение')
    record['receive_stage']='poll';c.write(journal,record)
    result=p.wait_for_generation(gid)
    c.write(dest/'result.json',json.loads(json.dumps(result,ensure_ascii=False).replace(p.api_key,'[REDACTED]')))
    record['receive_stage']='download';c.write(journal,record)
    normalized=dict(result)
    normalized['images']=[dict(image,url=ascii_image_url(image['url'])) if image.get('url') else dict(image) for image in result.get('images',[])]
    images=p.download_images(result=normalized,destination_dir=dest,basename='candidate')
    if not images:raise RuntimeError('Leonardo не вернул ссылку на изображение')
    record['receive_stage']='validate';c.write(journal,record)
    path=Path(images[0]['path']);info=c.probe(path)
    if not any(x.get('codec_type')=='video' for x in info['streams']):raise RuntimeError('Полученный файл не является изображением')
    record.pop('error',None)
    record.update(status='DOWNLOADED',receive_stage='complete',image=str(path),image_sha256=c.digest(path));c.write(journal,record)
    return str(path)

def recoverable(shot_dir):
    for journal in sorted(Path(shot_dir).glob('*/request.json'),key=lambda x:x.stat().st_mtime,reverse=True):
        try:
            record=c.read(journal);gid=record.get('generation_id')
            response=journal.with_name('response.json')
            if not gid and response.is_file():
                raw=c.read(response)
                if not 200<=int(raw.get('http_status',0))<300:continue
                body=raw.get('body');gid=generation_id(json.loads(body) if isinstance(body,str) else body)
            if gid: return journal.parent,str(uuid.UUID(gid))
        except (ValueError,TypeError,OSError,AttributeError):continue
    return None

def recover(p,dest,gid,log):
    dest=Path(dest);record=c.read(dest/'request.json')
    try:
        old=Path(record.get('image') or '')
        if record.get('status')=='DOWNLOADED' and old.is_file() and c.digest(old)==record.get('image_sha256'):return str(old)
        return receive(p,gid,dest,record,log)
    except Exception as e:
        record.update(status='ERROR',generation_id=gid,error=(type(e).__name__+' ['+record.get('receive_stage','unknown')+']: '+str(e)).replace(p.api_key,'[REDACTED]'));c.write(dest/'request.json',record)
        raise RuntimeError(record['error']+'\nПовторная генерация не отправлялась.') from None

# Stage5 runtime guards for terminal failures and ambiguous submissions.
az_rel5.install_leonardo(sys.modules[__name__])
