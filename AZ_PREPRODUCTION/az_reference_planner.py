"""Universal scene-grounded reference planning for Atlas Zero.

A plan is a proposal, never an approval. The module makes no API calls on import.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime, timezone

_GROUPS = (("Персонажи", "characters"), ("Локации", "locations"), ("Реквизит", "props"))
_ID = re.compile(r"^[a-zA-Z0-9_-]{1,90}$")


def entries(project):
    concept = project.state.get("results", {}).get("concept", {})
    result = []
    for label, key in _GROUPS:
        for obj in concept.get(key, []):
            if isinstance(obj, dict) and _ID.fullmatch(str(obj.get("id", ""))):
                result.append((label, obj))
    return result


def plan_path(project, object_id):
    if not _ID.fullmatch(str(object_id)):
        raise ValueError("Invalid object ID")
    return project.folder / "REFERENCES" / "PLANS" / (str(object_id) + ".json")


def load_plan(project, object_id):
    path = plan_path(project, object_id)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("object_id") != object_id or not isinstance(data.get("slots"), list):
        raise ValueError("Invalid reference plan for " + object_id)
    return data


def _script(project):
    from az_script_approval import approval_status
    if approval_status(project) != "approved":
        raise ValueError("Reference planning requires an approved, unchanged screenplay")
    folder = project.folder / "CHAPTERS_RU"
    parts = []
    for file in sorted(folder.glob("RU_CH*.txt")):
        parts.append((file.stem, file.read_text(encoding="utf-8-sig")))
    if not parts:
        raw = project.folder / "FULL_SCRIPT_DRAFT_RU.txt"
        if raw.is_file():
            parts.append(("FULL", raw.read_text(encoding="utf-8-sig")))
    if not parts:
        raise ValueError("Cannot plan references: approved screenplay text not found")
    return parts


def _context(parts, obj, group, budget=4500):
    name = str(obj.get("name") or obj.get("description") or "")
    if group == "Персонажи":
        words = [w.lower() for w in re.findall(r"[\w-]{4,}", name, re.UNICODE)[:3]]
    else:
        words = [w.lower() for w in re.findall(r"[\w-]{5,}", name, re.UNICODE)[:4] if w.lower() not in {"тот", "доме", "таже", "same", "scene", "после"}]
    excerpts=[]
    for chapter, content in parts:
        paragraphs = re.split(r"\n\s*\n", content)
        for i, p in enumerate(paragraphs):
            if words and any(w in p.lower() for w in words):
                around = " ".join(paragraphs[max(0,i-1):min(len(paragraphs),i+2)])
                excerpt = f"[{chapter}] " + around[:650]
                if excerpt not in excerpts:
                    excerpts.append(excerpt)
                if sum(len(x) for x in excerpts) >= budget:
                    return "\n".join(excerpts)[:budget]
    # Even if the character does not speak, its concept description remains in the input.
    return "\n".join(excerpts)[:budget]


def _location_family(obj):
    return re.sub(r"_V\d+$", "", str(obj.get("id", "")), flags=re.I)


def _compact_record(project, item, parts):
    group, obj = item
    record = {
        "object_id": obj["id"],
        "group": {"Персонажи":"character", "Локации":"location", "Реквизит":"prop"}[group],
        "name": str(obj.get("name") or "")[:180],
        "description": str(obj.get("description") or "")[:450],
        "appearance": str(obj.get("appearance") or "")[:300] if group == "Персонажи" else "",
        "continuity": str(obj.get("continuity") or "")[:340],
        "location_family": _location_family(obj) if group == "Локации" else "",
        "screenplay_excerpts": _context(parts, obj, group),
    }
    return record


def batches(pending, batch_size=3):
    return [pending[i:i+batch_size] for i in range(0, len(pending), batch_size)]


def planned_batches(project, selected_id=None):
    all_items = entries(project)
    if selected_id is not None:
        all_items = [item for item in all_items if item[1]["id"] == selected_id]
        if not all_items:
            raise ValueError("Object is absent from the screenplay concept")
        return batches(all_items, 1)
    pending = [item for item in all_items if load_plan(project, item[1]["id"]) is None]
    return batches(pending, 3)


def _response_text(data):
    texts=[]
    for output in data.get("output", []):
        for part in output.get("content", []):
            if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                texts.append(part["text"])
    return "\n".join(texts)


def _create_response(project, payload, *, model):
    from az_reference_studio import _key
    key = _key(Path(project.repo)) if hasattr(project, "repo") else _key(project.folder.parent.parent)
    if not key:
        raise ValueError("OPENAI_API_KEY is not configured")
    data = json.dumps({
        "model": model,
        "instructions": _INSTRUCTIONS,
        "input": json.dumps(payload, ensure_ascii=False),
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": 6500,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses", data=data,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=240) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read(800).decode("utf-8", "replace")
        raise RuntimeError(f"OpenAI HTTP {exc.code}: {detail}") from None
    raw = _response_text(body)
    if not raw:
        raise ValueError("OpenAI returned no usable text; the plan was not saved")
    return json.loads(raw)


_INSTRUCTIONS = """You are a universal film production reference planner.
Return ONLY valid JSON with root object {"objects":[{"object_id":"ID","slots":[{"slot":"slug","label":"Russian label","prompt":"English image prompt","reason":"short Russian explanation"}]}]}.
Each requested object must appear exactly once and have only the necessary slots.
Read the given story excerpts to infer WHAT appears onscreen, not to retell the story.
For characters, always include portrait and fullbody, then ONLY outfits justified by on-screen events. Do not create wedding clothes for doctors, clergy, deceased characters unless explicitly portrayed that way. Clothing slots must start with "costume_", short lowercase ASCII letters/numbers/underscores, and be unique per character.
For location and prop objects, use exactly ONE slot: "location" or "prop" respectively; distinct weather/time variations already have different object IDs. Recognize location_family as the shared physical place. For location variant prompts explicitly say 'EDIT THE SUPPLIED APPROVED MASTER IMAGE', lock room geometry/windows/doors/furniture as appropriate, and permit only the change specified by that variant, including removed movable objects when the story describes it.
For architectural reference prompts: absolutely no people, characters, silhouettes, faces, or human figures. Describe only architecture, layout, material, props and relevant atmosphere. NEVER include story exposition, character biography, abstract theme, plot, the film title, or unnecessary history in image prompts.
For prop references: isolate the object, no people.
For character references: one person only. Detailed visual character traits, pose, clothes and framing, no collage.
Prompts must be practical, visually concrete, grounded in the object's description and its era/setting, about 55-110 English words, with no invented plot developments.
Use the supplied setting short label only for era/location/style, never paste the screenplay into the prompt.
"""


def _validate_objects(items, response):
    received = response.get("objects")
    if not isinstance(received, list):
        raise ValueError("Invalid JSON: objects list missing")
    expected = {obj["id"]:group for group,obj in items}
    got = {}
    for item in received:
        oid = item.get("object_id")
        if oid not in expected or oid in got:
            raise ValueError("Unexpected or duplicated reference: " + str(oid))
        group = expected[oid]
        slots = item.get("slots")
        if not isinstance(slots, list) or not slots or len(slots) > 12:
            raise ValueError("Invalid slot list for " + oid)
        mapped = []
        seen=set()
        for s in slots:
            slot = s.get("slot", "")
            if not _ID.fullmatch(str(slot)) or slot in seen:
                raise ValueError("Invalid or duplicate slot " + str(slot))
            seen.add(slot)
            prompt = s.get("prompt", "")
            label = s.get("label", "")
            if not isinstance(prompt, str) or not (60 <= len(prompt) <= 1800) or not isinstance(label, str) or not label.strip():
                raise ValueError("Missing or excessive prompt for " + oid + ":" + slot)
            if any(bad in prompt.lower() for bad in ("story setting:", "film visual style:", "эмилия вынуждена", "основные темы:")):
                raise ValueError("Narrative contamination in prompt for " + oid)
            if group == "Локации" and slot != "location":
                raise ValueError("Location must have only location slot")
            if group == "Реквизит" and slot != "prop":
                raise ValueError("Prop must have only prop slot")
            if group == "Персонажи" and slot not in ("portrait","fullbody") and not slot.startswith("costume_"):
                raise ValueError("Unexpected character slot")
            mapped.append({"slot":slot, "label":label[:90], "prompt":prompt.strip(), "reason":str(s.get("reason", ""))[:200]})
        if group == "Персонажи" and not {"portrait", "fullbody"}.issubset(seen):
            raise ValueError("Character must have portrait and fullbody")
        got[oid] = mapped
    if got.keys() != expected.keys():
        raise ValueError("AI response omitted objects: " + ",".join(set(expected)-set(got)))
    return got


def _atomic_json(path, payload):
    from az_reference_studio import _atomic
    _atomic(path, payload)


def _replace_unsafe_generated_prompts(project, object_id, plan):
    """Replace only recognizable legacy auto-generated prompts, never approved slot prompts."""
    replaced=0
    for slot in plan["slots"]:
        directory = project.folder / "REFERENCES" / object_id / "SLOTS" / slot["slot"]
        p = directory / "prompt.txt"
        if (directory / "approved.json").exists():
            continue
        if not p.is_file():
            continue
        old = p.read_text(encoding="utf-8-sig")
        if "Story setting:" not in old and "Film visual style:" not in old:
            continue
        backup = p.with_suffix(".legacy.txt")
        if not backup.exists():
            backup.write_text(old, encoding="utf-8")
        p.write_text(slot["prompt"], encoding="utf-8")
        replaced += 1
    return replaced


def generate_plans(project, groups, *, model, progress=None):
    """Network action; caller must explicitly confirm paid call count first."""
    parts = _script(project)
    brief=project.state.get("brief", {})
    count=0
    for index, chunk in enumerate(groups,1):
        records = [_compact_record(project, item, parts) for item in chunk]
        payload={
            "task":"JSON plan of necessary visual reference images",
            "production_style":str(brief.get("kind", "Film"))[:90],
            "project_setting":str(brief.get("idea", ""))[:160],
            "objects":records,
        }
        if progress:progress(f"Planning batch {index}/{len(groups)} ({len(chunk)} objects)")
        response=_create_response(project,payload,model=model)
        result=_validate_objects(chunk,response)
        for group, obj in chunk:
            oid=obj["id"]
            path=plan_path(project,oid)
            if path.exists():
                backup=path.with_suffix(".previous.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
            data={"schema":1,"object_id":oid,"group":group,"slots":result[oid],
                  "model":model,"generated_at":datetime.now(timezone.utc).isoformat(),
                  "review_status":"pending_human_review"}
            _atomic_json(path,data)
            _replace_unsafe_generated_prompts(project, oid, data)
            count += 1
        if progress:progress(f"Saved {count} object plans; images not generated")
    return count


def fallback_prompt(group,obj,slot,project,variant=False):
    setting = str(project.state.get("brief",{}).get("kind", ""))[:45]
    name = str(obj.get("name") or obj.get("description") or "")[:280]
    appearance = str(obj.get("appearance") or "")[:240]
    if group == "Локации":
        desc=str(obj.get("description") or name)[:350]
        prefix=("EDIT THE SUPPLIED APPROVED MASTER IMAGE. Preserve the original structural layout; change only the described variant. " if variant else "")
        return ("One photorealistic wide architectural reference image, empty place, absolutely NO PEOPLE, no faces, "
                "no silhouettes, no characters. " + prefix + desc + ". Preserve geometry, windows, doors, materials and furniture continuity. "
                "No collage, no text, no watermark.")
    if group == "Реквизит":
        return "Photorealistic standalone prop reference, one object only: " + name + ". No people, no collage, no labels, no watermark."
    framing = "Close-up portrait, shoulders visible." if slot == "portrait" else "Full-body standing figure, head to toe."
    return ("Photorealistic standalone film character reference. Exactly one person. " + framing +
            " Subject: " + str(obj.get("name") or "")[:100] + ". Appearance: " + appearance +
            ". Consistent facial identity with the approved reference when provided. Realistic attire appropriate to the scene, "
            "no collage, no text, no watermark.")
