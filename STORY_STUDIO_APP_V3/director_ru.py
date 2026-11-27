# -*- coding: utf-8 -*-
"""Offline, reviewed STORY05 CH07 plan; no LLM or network."""
import re
from pathlib import Path
import studio_core as c

# Each beat follows the exact existing 22-scene draft; visual subjects are not merely names mentioned in narration.
PLAN = [
('Laura,kitchen,Naranjo','Утро в кухне старого испанского дома. Лаура прислушивается к привычным звукам, рыжий кот Наранхо касается лапой дверцы кухонного шкафа. Мягкий свет из окна, тихая повседневность, общий план.'),
('Laura,house interior','Лаура одна измеряет помещение рулеткой, рядом блокнот и бумаги с расчётами. В глубине видна пустая лестница. Сдержанная грусть и собранность, дневной свет, средний план.'),
('Laura,house interior','Лаура осматривает деревянные потолочные балки внутри старого дома, в руках блокнот с планом ремонта. Сосредоточенность и решимость сделать дом безопасным, реалистичная обстановка ремонта, средний план.'),
('Laura,house interior','Лаура читает сообщение на телефоне возле рабочего стола с планами будущего дома. Она ненадолго отвлеклась от работы, выражение лица напряжённое, экран нечитабелен, средний крупный план.'),
('Laura,Naranjo,kitchen','Лаура откладывает телефон и возвращается к своим записям. Поблизости мирно спит рыжий кот Наранхо. Тихая решимость, естественный свет, средний план.'),
('Laura,Rosario,kitchen','Росарио принесла суп и сидит за кухонным столом напротив Лауры. Лаура остановилась с ложкой над тарелкой, соседка смотрит на неё с доброй иронией. Тёплая бытовая атмосфера, общий план.'),
('Laura,Rosario,kitchen','Росарио достаёт из сумки тонкую старую тетрадь и показывает её Лауре за кухонным столом. Обе женщины сосредоточены на находке, мягкий дневной свет, средний план.'),
('Laura,Rosario,kitchen','Лаура внимательно листает старую тетрадь на столе, Росарио сидит рядом. Крупный план рук и потрёпанных страниц, лица видны в естественном ракурсе, спокойное задумчивое настроение.'),
('Laura,Rosario,kitchen','Лаура серьёзно обсуждает с Росарио идею гостевого дома за кухонным столом, рядом старый блокнот. Соседка слушает с пониманием. Естественный двухплановый кадр.'),
('Laura,Rosario,kitchen','Росарио с дружеской усмешкой отвечает Лауре, которая сидит за столом с раскрытым блокнотом. Взрослый практичный разговор о будущем, средний план.'),
('Mateo,workshop','Матео один в столярной мастерской за верстаком, вокруг старые двери и деревянные рамы. Он задумчиво чертит план дома на бумаге, свет сквозь высокие окна, широкий план.'),
('Mateo,workshop','Матео разворачивает последнее сложенное письмо бабушки на деревянном верстаке. На лице тревога перед чтением. Инструменты и старые деревянные детали в глубине, средний крупный план.'),
('Mateo,workshop','Матео читает письмо бабушки, сидя у верстака. Камера показывает его лицо и лист в руках, текст письма не читается. Тишина, сдержанная боль, мягкий боковой свет.'),
('Mateo,workshop','Матео перечитывает письмо в мастерской. Он опускает лист к верстаку, взгляд напряжённый и потерянный. Крупный портрет с размытыми столярными инструментами на заднем плане.'),
('Mateo,workshop','Матео остаётся один возле высокого окна мастерской, неподвижно держит письмо, тяжело переживая семейную тайну. Сдержанная эмоция, спокойный средний план.'),
('Mateo,Rosario,village street','Матео встречает Росарио рядом с небольшой деревенской лавкой. Он спрашивает о Лауре, соседка отвечает прямо, на его лице печальная улыбка. Дневной свет, средний план двух собеседников.'),
('Mateo,Rosario,village street','Росарио внимательно смотрит на Матео, задавая непростой вопрос; он молчит, отвёл взгляд. Та же улица у лавки, естественные жесты, эмоциональный двухплановый кадр.'),
('Laura,house interior','Поздний вечер. Лаура за столом читает старые записи Тересы, рядом открывает собственный блокнот и начинает записывать новую идею. Тёплый свет настольной лампы, средний план.'),
('Laura,house interior','Лаура подчеркивает запись в блокноте и обдумывает финансовый план. За окном начинается дождь, на столе бумаги, тёплый свет внутри, крупный план рук и задумчивого лица.'),
('Laura,house interior','Лаура остановилась в безопасной части коридора перед ограждением. Из-под закрытой двери вдали течёт тонкая струйка воды. Она держит телефон, рядом ведро, дождливый вечер, тревожный средний план.'),
('Laura,house interior','Лаура в безопасной части коридора смотрит в папку с техническим отчётом, рядом ведро наполняется водой. Мокрые следы на полу вдали, приглушённый вечерний свет, собранная тревога.'),
('Laura,house interior','Лаура одна стоит в коридоре рядом с ведром, смотрит на воду и держит телефон опущенным, не звонит Матео. Усталость и внутренняя решимость, интимный финальный кадр, мягкий дождливый свет.')]
ALIASES={
 'Laura':['laura','лаура'], 'Mateo':['mateo','матео'], 'Rosario':['rosario','росарио'], 'Naranjo':['naranjo','наранхо','cat','gato','кот'], 'Ines':['ines','инес','инэс'],
 'kitchen':['kitchen','кухня','cocina'], 'living room':['living room','гостиная','salon'], 'house interior':['house interior','interior','интерьер','interior de la casa','hallway','коридор'], 'house':['house','дом','casa'], 'workshop':['workshop','мастерская','taller'], 'village street':['village street','street','улица','calle','tienda'], 'garden':['garden','сад','jardin']}

def contains(text,word): return bool(re.search(r'(?<!\w)'+re.escape(c.fold(word))+r'(?!\w)',c.fold(text)))
def match(r,role):
    return any(contains(' '.join(r.get('tags',[])), a) for a in ALIASES.get(role,[role]))
def resolve(roles,refs):
    ids=[];missing=[];notes=[]
    for role in roles:
        candidates=[r for r in refs if r.get('status')=='APPROVED' and match(r,role) and Path(r['file']).is_file() and c.digest(r['file'])==r['sha256']]
        # Generic house interior may use a room as a provisional architecture reference, never silently as a precise corridor.
        if not candidates and role=='house interior':
            candidates=[r for r in refs if r.get('status')=='APPROVED' and (match(r,'living room') or match(r,'kitchen')) and Path(r['file']).is_file() and c.digest(r['file'])==r['sha256']]
            if candidates:notes.append('Интерьер: предложен референс комнаты; проверьте нужный ракурс, особенно коридор.')
        if not candidates:missing.append(role);continue
        candidates.sort(key=lambda r: (not any(contains(' '.join(r.get('tags',[])), x) for x in ('face','лицо','portrait')) if role in ('Laura','Mateo','Rosario','Ines') else False, r['id']))
        ids.append(candidates[0]['id'])
        if len(candidates)>1:notes.append(role+': предложен один из '+str(len(candidates))+' вариантов; проверьте одежду/ракурс.')
    return list(dict.fromkeys(ids)),missing,notes

def apply_plan(script,rows,refs,canonical):
    if c.norm(script)!=c.norm(canonical):raise ValueError('Сценарий отличается от утверждённой главы 07. Автоматическая подмена запрещена.')
    base=c.draft(canonical,22)
    if len(rows)!=22 or any(c.norm(r['anchor'])!=c.norm(b['anchor']) for r,b in zip(rows,base)):raise ValueError('Карта отличается от исходных 22 сцен. Не перезаписываем правки. Для новой карты используйте исходный черновик 22 сцен.')
    out=[]
    for i,(r,(roles,description)) in enumerate(zip(rows,PLAN),1):
        roles=roles.split(',');ids,missing,notes=resolve(roles,refs)
        prompt=description+' Сохранить утверждённую внешность видимых персонажей, их одежду по контексту и архитектуру локации по прикреплённым референсам. Один кинематографичный фотореалистичный кадр, 16:9, естественная анатомия, средиземноморская цветовая гамма, без наложенных надписей.'
        out.append({**r,'prompt':prompt,'refs':ids,'refs_confirmed':False,'director_roles':roles,'director_missing':missing,'director_notes':notes})
    return out
