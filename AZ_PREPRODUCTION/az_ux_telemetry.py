"""Local-only AZ button activity tracking. No prompt, document, operator or key contents."""
from __future__ import annotations
import csv
import hashlib
import inspect
import json
import os
from pathlib import Path
import threading
import time
from datetime import datetime, timezone

_installed = False
_store = None
_guard = threading.local()


def storage():
    override = os.environ.get('AZ_UX_DATA_DIR')
    if override:
        return Path(override)
    home = os.environ.get('LOCALAPPDATA')
    return (Path(home) if home else Path.home() / '.local' / 'share') / 'ATLAS_ZERO' / 'UX_ANALYTICS'


def _settings(folder):
    p = folder / 'settings.json'
    if not p.is_file():
        return {'enabled': True}
    try:
        v = json.loads(p.read_text(encoding='utf-8-sig'))
        return {'enabled': v.get('enabled') is True}
    except Exception:
        return {'enabled': False}  # fail closed if config invalid


def _append(event):
    folder = _store or storage()
    if not _settings(folder)['enabled']:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / 'events.jsonl').open('a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n')
    except OSError:
        pass  # telemetry must never disrupt production


def _callback_id(callback):
    func = getattr(callback, '__func__', callback)
    return getattr(func, '__qualname__', getattr(type(func), '__name__', 'callback'))[:100]


def _wrap(command, button_id, module, callback):
    if not callable(command) or getattr(command, '_az_ux_wrapped', False):
        return command
    def tracked(*args, **kwargs):
        started = time.monotonic()
        outcome = 'returned'
        error = None
        try:
            return command(*args, **kwargs)
        except Exception as exc:
            outcome = 'exception'
            error = type(exc).__name__
            raise
        finally:
            event = {
                'schema': 1,
                'at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'event': 'button_command',
                'button_id': button_id,
                'module': module,
                'callback': callback,
                'outcome': outcome,
                'duration_ms': round((time.monotonic() - started) * 1000, 1),
            }
            if error: event['error_type'] = error
            _append(event)
    tracked._az_ux_wrapped = True
    return tracked


def install():
    """Instrument new Tk and ttk Button callbacks without changing behavior."""
    global _installed, _store
    if _installed: return
    import tkinter as tk
    from tkinter import ttk
    _store = storage()
    # Don't create data until first actual click; config is opt-out.
    for cls, kind in ((ttk.Button, 'ttk'), (tk.Button, 'tk')):
        old_init = cls.__init__
        old_configure = cls.configure
        def make_init(original, kind_name):
            def init(self, *args, **kwargs):
                caller = inspect.currentframe().f_back
                code = caller.f_code
                module = Path(code.co_filename).name
                location = f'{module}:{caller.f_lineno}:{kind_name}'
                button_id = hashlib.sha256(location.encode('utf-8')).hexdigest()[:16]
                self._az_ux_id = button_id
                self._az_ux_module = module
                if callable(kwargs.get('command')):
                    cmd = kwargs['command']
                    kwargs['command'] = _wrap(cmd, button_id, module, _callback_id(cmd))
                return original(self, *args, **kwargs)
            return init
        def make_config(original):
            def configure(self, cnf=None, **kwargs):
                if isinstance(cnf, dict) and callable(cnf.get('command')):
                    cnf = dict(cnf)
                    cmd = cnf['command']
                    cnf['command'] = _wrap(cmd, getattr(self,'_az_ux_id','unknown'),
                       getattr(self,'_az_ux_module','unknown'), _callback_id(cmd))
                if callable(kwargs.get('command')):
                    cmd = kwargs['command']
                    kwargs['command'] = _wrap(cmd, getattr(self,'_az_ux_id','unknown'),
                       getattr(self,'_az_ux_module','unknown'), _callback_id(cmd))
                return original(self, cnf, **kwargs)
            return configure
        cls.__init__ = make_init(old_init, kind)
        cls.configure = make_config(old_configure)
        cls.config = cls.configure
    _installed = True


def inventory(repo):
    import ast
    root = Path(repo) / 'AZ_PREPRODUCTION'
    records=[]
    for p in sorted(root.glob('*.py')):
        if '.before_' in p.name or p.name.startswith('test_') or p.name.startswith('install_'):
            continue
        try: tree=ast.parse(p.read_text(encoding='utf-8-sig'))
        except (OSError, SyntaxError, UnicodeError): continue
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call): continue
            func=node.func
            fname = func.attr if isinstance(func,ast.Attribute) else func.id if isinstance(func,ast.Name) else ''
            if fname not in ('Button','btn'):continue
            text_arg=next((x.value for x in node.keywords if x.arg=='text'),None)
            if fname=='btn' and len(node.args)>=2: text_arg=node.args[1]
            label=text_arg.value if isinstance(text_arg,ast.Constant) and isinstance(text_arg.value,str) else ''
            callback=next((x.value for x in node.keywords if x.arg=='command'),None)
            if fname=='btn' and len(node.args)>=3: callback=node.args[2]
            cb=callback.id if isinstance(callback,ast.Name) else callback.attr if isinstance(callback,ast.Attribute) else ''
            records.append({'module':p.name,'line':node.lineno,'label':label[:100],
                            'callback':cb, 'kind':fname})
    return records


def report(repo=None):
    folder=storage()
    counts={}; total=0; malformed=0
    events=folder/'events.jsonl'
    if events.is_file():
        with events.open(encoding='utf-8') as f:
            for line in f:
                try: e=json.loads(line)
                except json.JSONDecodeError:
                    malformed+=1; continue
                if e.get('event')!='button_command':continue
                total+=1
                key=(e.get('module',''),e.get('button_id',''),e.get('callback',''))
                a=counts.setdefault(key,{'clicks':0,'exceptions':0,'duration_ms':0})
                a['clicks']+=1
                a['exceptions']+=int(e.get('outcome')=='exception')
                a['duration_ms']+=max(0,float(e.get('duration_ms',0)))
    sorted_rows=[{'module':k[0],'button_id':k[1],'callback':k[2],
                  'clicks':v['clicks'],'exceptions':v['exceptions'],
                  'mean_callback_ms':round(v['duration_ms']/v['clicks'],1)}
                 for k,v in counts.items()]
    sorted_rows.sort(key=lambda r:(-r['clicks'],r['module']))
    snapshot={'total_actions':total,'unique_buttons_used':len(counts),'malformed_lines':malformed,
              'since': 'logging starts only after installation',
              'limitations': 'button callback return is not background job completion; no earlier history',
              'counts':sorted_rows}
    if repo:
        snapshot['static_inventory']=inventory(repo)
        snapshot['static_button_count']=len(snapshot['static_inventory'])
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'report.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding='utf-8')
    if repo:
        (folder/'button_inventory.json').write_text(json.dumps(snapshot['static_inventory'],ensure_ascii=False,indent=2),encoding='utf-8')
    with (folder/'report.csv').open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=['module','button_id','callback','clicks','exceptions','mean_callback_ms'])
        writer.writeheader();writer.writerows(sorted_rows)
    return snapshot
