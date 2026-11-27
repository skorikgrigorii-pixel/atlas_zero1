# -*- coding: utf-8 -*-
"""Offline English equivalents for the existing reviewed CH07 plan."""
import re
from director_ru import PLAN
from studio_core import norm
STYLE_RU='Сохранить утверждённую внешность видимых персонажей, их одежду по контексту и архитектуру локации по прикреплённым референсам. Один кинематографичный фотореалистичный кадр, 16:9, естественная анатомия, средиземноморская цветовая гамма, без наложенных надписей.'
STYLE_EN='Preserve the approved appearance of the visible characters, their context-appropriate clothing and the architecture of the location using the attached references. One cinematic photorealistic still, 16:9, natural anatomy, Mediterranean color palette, no overlaid text.'
CONT_RU='Использовать приложенный кадр предыдущей сцены для визуальной преемственности внешности, одежды и обстановки, если они совпадают по сюжету. Новое действие и композиция — согласно текущей сцене.'
CONT_EN='Use the attached previous-scene frame for visual continuity of appearance, clothing and setting wherever consistent with the story. Follow the current scene for the new action and composition.'
EN=[
'Morning in the kitchen of an old Spanish house. Laura listens to familiar sounds while Naranjo, a ginger cat, touches the kitchen cabinet door with his paw. Soft window light, quiet everyday life, wide shot.',
'Laura measures a room alone with a tape measure; a notebook and calculation sheets are nearby. An empty staircase is visible in the background. Restrained sadness and composure, daylight, medium shot.',
'Laura examines wooden ceiling beams inside the old house, holding a notebook with renovation plans. Focused and determined to make the house safe; realistic renovation surroundings, medium shot.',
'Laura reads a message on her phone beside a worktable covered with plans for the future house. Briefly distracted from work, tense expression, unreadable screen, medium close-up.',
'Laura puts down her phone and returns to her notes. Naranjo the ginger cat sleeps peacefully nearby. Quiet determination, natural light, medium shot.',
'Rosario has brought soup and sits across from Laura at the kitchen table. Laura pauses with her spoon above the bowl; her neighbor looks at her with affectionate irony. Warm everyday atmosphere, wide shot.',
'Rosario takes a thin old notebook out of her bag and shows it to Laura at the kitchen table. Both women focus on the discovery, soft daylight, medium shot.',
'Laura carefully leafs through the old notebook on the table while Rosario sits beside her. Close-up of hands and worn pages, faces naturally visible, calm reflective mood.',
'Laura seriously discusses the guesthouse idea with Rosario at the kitchen table, an old notebook nearby. Her neighbor listens with understanding. Natural cinematic two-shot.',
'Rosario answers Laura with a friendly smile; Laura sits at the table with an open notebook. A mature practical conversation about the future, medium shot.',
'Mateo alone at a workbench in his carpentry workshop, surrounded by old doors and wooden frames. He thoughtfully draws a house plan on paper. Light through tall windows, wide shot.',
'Mateo unfolds his grandmother’s final folded letter on a wooden workbench. His face shows anxiety before reading it. Tools and old wooden pieces in the background, medium close-up.',
'Mateo reads his grandmother’s letter seated at the workbench. The camera shows his face and the sheet in his hands; the writing is illegible. Silence, restrained pain, soft side light.',
'Mateo rereads the letter in the workshop. He lowers the sheet toward the workbench, his gaze tense and lost. Close portrait with blurred carpentry tools in the background.',
'Mateo remains alone beside a tall workshop window, motionless with the letter in his hands, struggling with a family secret. Restrained emotion, quiet medium shot.',
'Mateo meets Rosario near a small village shop. He asks about Laura, and the neighbor answers frankly; a sad smile on his face. Daylight, medium two-shot.',
'Rosario looks intently at Mateo as she asks a difficult question; he remains silent and looks away. The same street by the shop, natural gestures, emotional two-shot.',
'Late evening. Laura reads Teresa’s old notes at a table, opens her own notebook and starts writing a new idea. Warm desk-lamp light, medium shot.',
'Laura underlines an entry in her notebook and considers her financial plan. Rain starts outside the window, papers on the table, warm interior light, close-up of hands and thoughtful face.',
'Laura stops in the safe part of a corridor in front of a barrier. A thin stream of water emerges from under a closed door in the distance. She holds a phone, a bucket nearby; rainy evening, anxious medium shot.',
'Laura in the safe part of the corridor looks through a technical report folder while a nearby bucket fills with water. Wet traces on the floor in the distance, muted evening light, composed anxiety.',
'Laura stands alone in the corridor beside a bucket, looking at the water, holding her phone lowered without calling Mateo. Weariness and inner resolve, intimate final shot, soft rainy light.'
]
assert len(PLAN)==len(EN)==22
TABLE={norm(ru+' '+STYLE_RU):en+' '+STYLE_EN for (_,ru),en in zip(PLAN,EN)}
def translate(prompt):
    p=norm(prompt); continuity=p.endswith(' '+CONT_RU)
    if continuity:p=p[:-len(CONT_RU)-1].rstrip()
    if p in TABLE:en=TABLE[p]
    elif not re.search('[А-Яа-яЁё]',p):en=p
    else:
        # Optional locally installed translator only; no external service or silent stale translation.
        try:
            from argostranslate import translate as ar
            en=ar.translate(p,'ru','en')
        except Exception:
            raise ValueError('Русский промпт изменён или не входит в план главы 07. Для него нужен локальный переводчик Argos RU→EN либо английский текст. Генерация не отправлена.') from None
        if not en.strip() or re.search('[А-Яа-яЁё]',en):raise ValueError('Локальный перевод не завершён. Генерация не отправлена.')
    return en+(' '+CONT_EN if continuity else '')
