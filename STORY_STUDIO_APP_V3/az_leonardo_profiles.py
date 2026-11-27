# -*- coding: utf-8 -*-
"""Leonardo V2 profiles. Pure payload builder: no network, no API keys."""
from __future__ import annotations
import json
from pathlib import Path

DYNAMIC = '111dc692-d470-4eec-b791-3475abac4c46'
FILM = '581ba6d6-5aac-4492-bebe-54c424a0d46e'
DEFAULT = 'CURRENT_API'
PROFILES = {
    'AUTO_DIRECTOR': {
        'model':'Определяется отдельно для каждой сцены', 'width':1376, 'height':768,
        'style':None, 'prompt_enhance':'OFF',
        'description':'Анализ промпта и ролей референсов без API. Для героев и костюмов FILM_CONSISTENCY; для локаций и реквизита MANUAL_MATCH. Режим предварительный.'
    },
    'CURRENT_API': {
        'model': 'gemini-2.5-flash-image', 'width': 1344, 'height': 768,
        'style': None, 'prompt_enhance': 'OFF',
        'description': 'Существующая конфигурация без изменений; для сравнения и отката.'
    },
    'MANUAL_MATCH': {
        'model': 'nano-banana-2-lite', 'width': 1376, 'height': 768,
        'style': DYNAMIC, 'prompt_enhance': 'AUTO',
        'description': 'Nano Banana 2 Lite / 16:9 Small / Dynamic / Enhance Auto. Настройки близки к ранее показанным в браузере, но не гарантируют идентичный результат.'
    },
    'FILM_CONSISTENCY': {
        'model': 'nano-banana-2-lite', 'width': 1376, 'height': 768,
        'style': FILM, 'prompt_enhance': 'OFF',
        'description': 'Nano Banana 2 Lite / Pro Film Photography / Enhance Off. Экспериментальный профиль; отдельная настройка веса референсов — следующий этап.'
    },
}

def get_profile(name=None):
    key = str(name or DEFAULT)
    if key not in PROFILES:
        raise ValueError('Неизвестный профиль Leonardo: '+key)
    return dict(PROFILES[key])

def config_path(repo):
    return Path(repo) / 'AZ_STUDIO_CONFIG' / 'leonardo_profile.json'

def load_preference(repo):
    p = config_path(repo)
    try:
        name = json.loads(p.read_text(encoding='utf-8')).get('profile', DEFAULT)
        return name if name in PROFILES else DEFAULT
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT

def save_preference(repo, name):
    get_profile(name)
    p = config_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps({'schema':'atlas_zero.leonardo_profiles.v1','profile':name}, ensure_ascii=False, indent=2)
    tmp = p.with_suffix('.json.tmp')
    tmp.write_text(data+'\n', encoding='utf-8')
    tmp.replace(p)
    return p

def build_payload(name, prompt, reference_inputs):
    """Build V2 request using only documented fields. No uploads or charge."""
    if name == 'AUTO_DIRECTOR':
        raise ValueError('AUTO_DIRECTOR требует выбора профиля для конкретной сцены')
    p = get_profile(name)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError('Пустой промпт')
    if not 1 <= len(reference_inputs) <= 6:
        raise ValueError('Нужно 1–6 референсов')
    # Does not silently alter ordering or reference strengths.
    params = {
        'width': p['width'], 'height': p['height'], 'prompt': prompt,
        'quantity': 1, 'prompt_enhance': p['prompt_enhance'],
        'guidances': {'image_reference': reference_inputs},
    }
    if p['style']:
        params['style_ids'] = [p['style']]
    return {'model':p['model'],'public':False,'parameters':params}
