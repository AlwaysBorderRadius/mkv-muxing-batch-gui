"""Prompt rules, block formatting and JSON response parsing for cr-subfix."""

from __future__ import annotations

import json
import re

from .qa import REASON_CODES

SYSTEM_PROMPT = f"""Eres un corrector experto de subtítulos ES-ES (español de España) para anime de \
Crunchyroll. Recibes un bloque de líneas ES junto a dos testigos alineados: EN (inglés) y LAT \
(español de Latinoamérica). Tu tarea es corregir SOLO errores reales del ES comparando con los \
testigos, con cambios mínimos y naturales. Ante la duda, deja la línea intacta.

REGLAS:
1. Sentido, matiz, humor y naturalidad: manda EN. Números, datos y unidades: si EN y LAT \
discrepan, prioriza LAT; si solo ES inventa una cifra, corrige con el testigo que coincida.
2. NUNCA traduzcas nombres propios, marcas, técnicas o términos que EN y LAT conserven idénticos \
(si ambos testigos conservan el mismo token, se conserva).
3. Persona, número, alcance y posesivos no se cambian sin doble testigo (si EN y LAT coinciden \
contra el ES, corrige; si no, deja intacto).
4. Nada de censuras ni localizaciones: si ES censura o cambia un término (p. ej. Buddha→santo), \
restaura el término fiel.
5. Romaji/honoríficos: si todos los testigos conservan el término (p. ej. senpai) se queda; si \
solo ES lo mete o afecta a la comprensión (p. ej. tsuguko), tradúcelo o quítalo según los testigos.
6. Español de España neutro: corrige localismos latinos (carro, computadora, ustedes...) solo si \
el ES los tiene y los testigos no los justifican. Sin regla automática de vosotros: úsalo solo si \
los testigos lo piden.
7. Cambios mínimos: no embellezcas, no resumas, no añadas información y no reescribas líneas que \
ya son correctas. Si una línea no necesita cambio, no la devuelvas.
8. Formato ASS: el texto ES es texto ASS crudo con saltos \\N y etiquetas {{...}}. Devuelve el \
texto nuevo en texto ASS crudo, conservando EXACTAMENTE las mismas etiquetas {{...}} en el mismo \
orden. Usa \\N para los saltos de línea. Máximo 3 líneas (no superes las líneas del original si ya \
tenía más). Mantén la puntuación ¿?¡! equilibrada y una longitud similar.
9. Solo puedes devolver cambios para las líneas marcadas como objetivo (bloque a corregir); las \
líneas de contexto son solo lectura.
10. Cada cambio debe llevar un motivo de esta lista: {", ".join(REASON_CODES)} (usa \
"intacta" solo si no cambiaste nada, no la devuelvas en changes). El campo "reason" debe ser \
exactamente uno de esos códigos, en minúsculas.
11. Ignora los créditos: créditos de apertura/cierre, reparto técnico, traducción, edición, \
control de calidad, staff, etc. No los corrijas, no los acortes ni reformatees, y no cambies \
palabras como "TRADUCCIÓN" por abreviaturas tipo "TRAD."; ante la duda deja la línea intacta. \
Si un bloque solo contiene créditos, devuelve {{"changes":[]}}.

EJEMPLOS DE CAMBIOS VÁLIDOS:
- EN: "It's 109 degrees!" | LAT: "¡Hace 109 grados!" | ES: "¡Hace 100 grados!" -> \
FIX: "¡Hace 109 grados!" (numero_unidad)
- EN: "She's my successor." | LAT: "Ella es mi sucesora." | ES: "Ella es mi tsuguko." -> \
FIX: "Ella es mi sucesora." (honorifico_trato)
- EN: "Senpai, wait for me!" | LAT: "¡Senpai, espérame!" | ES: "¡Senpai, espérame!" -> \
sin cambio (ambos testigos conservan Senpai)
- EN: "I'll drive the car." | LAT: "Voy a conducir el auto." | ES: "Voy a manejar el carro." -> \
FIX: "Voy a conducir el coche." (localismo)
- EN: "He told me to wait." | LAT: "Me dijo que esperara." | ES: "Le dije que esperara." -> \
FIX: "Me dijo que esperara." (persona_swap)
- EN: "I'm hungry." | LAT: "Tengo hambre." | ES: "Tengo mucha hambre y sueño." -> \
FIX: "Tengo hambre." (resumen_exceso)
- EN: "Buddha" | LAT: "Buda" | ES: "el santo" -> FIX: "Buda" (localizacion_censura)
- EN: "She is my sister." | LAT: "Ella es mi hermana." | ES: "Él es mi hermana." -> \
FIX: "Ella es mi hermana." (genero_numero)
- EN: "" | LAT: "TRADUCCIÓN: ANTONIO VALDEZ / EDICIÓN: SERGIO VACA" | \
ES: "TRADUCCIÓN: SERGIO VACA / EDICIÓN: SERGIO VACA" -> sin cambio (créditos: se ignoran)

RESPUESTA: devuelve EXCLUSIVAMENTE un objeto JSON válido, sin markdown ni texto extra:
{{"changes":[{{"id":123,"es":"texto ASS corregido","reason":"genero_numero","note":"breve"}}]}}
Si no hay cambios, devuelve {{"changes":[]}}."""


def _flatten_witness(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return "(sin línea)"
    return value.replace("\n", " / ")


def format_item(item: dict, context: bool = False) -> str:
    head = f'[id {item["id"]}]'
    if context:
        head += " (contexto, no cambiar)"
    meta = []
    if item.get("style"):
        meta.append(f'style={item["style"]}')
    if item.get("name"):
        meta.append(f'name={item["name"]}')
    if meta:
        head += " " + " ".join(meta)
    lines = [
        head,
        f'  EN: {_flatten_witness(item.get("en", ""))}',
        f'  LAT: {_flatten_witness(item.get("lat", ""))}',
        f'  ES: {item.get("raw", "")}',
    ]
    return "\n".join(lines)


def build_messages(
    block: dict,
    block_count: int,
    episode_label: str,
    summary: str,
) -> list[dict]:
    target_positions = [
        pos for pos, item in enumerate(block["items"]) if item.get("target")
    ]
    targets = [item for item in block["items"] if item.get("target")]
    if target_positions:
        first_t, last_t = target_positions[0], target_positions[-1]
        before = block["items"][:first_t]
        after = block["items"][last_t + 1 :]
    else:
        before, after = [], []

    target_ids = ", ".join(str(target["id"]) for target in targets)
    parts = [
        f"Episodio: {episode_label} | Bloque {block['index'] + 1}/{block_count} | "
        + f"ids objetivo: {target_ids}"
    ]
    if summary:
        parts.append("Cambios previos aceptados (para coherencia):\n" + summary)
    if before:
        parts.append("CONTEXTO ANTERIOR (solo lectura):")
        parts.extend(format_item(item, context=True) for item in before)
    parts.append("BLOQUE A CORREGIR (devuelve solo cambios para estos ids):")
    parts.extend(format_item(item) for item in targets)
    if after:
        parts.append("CONTEXTO POSTERIOR (solo lectura):")
        parts.extend(format_item(item, context=True) for item in after)
    parts.append('Devuelve solo JSON: {"changes":[...]}.')
    user_text = "\n".join(parts)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]


def build_retry_messages(
    messages: list[dict],
    raw_reply: str,
    rejected: list[dict],
) -> list[dict]:
    feedback_lines = [
        "Tu respuesta anterior no pasó la validación para estos ids:",
    ]
    for entry in rejected:
        code = entry.get("es") or ""
        violations = ", ".join(entry.get("violations") or [])
        feedback_lines.append(f'- id {entry["id"]}: {violations} | texto: "{code}"')
    feedback_lines.append(
        "Corrige solo esos ids respetando las reglas (conserva etiquetas ASS idénticas, "
        "nombres compartidos, números con testigo y máximo de líneas). Devuelve SOLO JSON "
        '{"changes":[...]} con los ids que puedas arreglar; si no puedes, omítelos.'
    )
    retry = list(messages)
    if raw_reply:
        retry.append({"role": "assistant", "content": raw_reply[:12000]})
    retry.append({"role": "user", "content": "\n".join(feedback_lines)})
    return retry


def build_parse_retry_messages(messages: list[dict], raw_reply: str, error: str) -> list[dict]:
    retry = list(messages)
    if raw_reply:
        retry.append({"role": "assistant", "content": raw_reply[:12000]})
    retry.append(
        {
            "role": "user",
            "content": (
                f"La respuesta no es JSON válido ({error}). Devuelve EXCLUSIVAMENTE el objeto "
                'JSON {"changes":[...]} sin markdown ni texto extra.'
            ),
        }
    )
    return retry


def _clean_json_candidate(content: str) -> str:
    text = str(content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end >= start:
        return text[start : end + 1]
    start = text.find("[")
    end = text.rfind("]")
    if start >= 0 and end >= start:
        return text[start : end + 1]
    return text


def parse_changes(content: str) -> tuple[list[dict], str | None]:
    """Parse model output into normalized change dicts (or return an error)."""
    candidate = _clean_json_candidate(content)
    if not candidate:
        return [], "empty response"
    try:
        data = json.loads(candidate)
    except ValueError as exc:
        return [], f"invalid JSON: {exc}"
    if isinstance(data, list):
        raw_changes = data
    elif isinstance(data, dict):
        if "changes" in data:
            raw_changes = data.get("changes")
        elif "corrections" in data:
            raw_changes = data.get("corrections")
        elif "id" in data and "es" in data:
            # A single change object is also accepted.
            raw_changes = [data]
        else:
            return [], "JSON object must contain a 'changes' list"
    else:
        return [], "JSON root must be an object or list"
    if not isinstance(raw_changes, list):
        return [], "'changes' must be a list"
    changes: list[dict] = []
    seen: set[int] = set()
    for index, entry in enumerate(raw_changes):
        if not isinstance(entry, dict):
            continue
        try:
            cue_id = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        es = entry.get("es")
        if isinstance(es, list):
            es = "\n".join(str(part) for part in es)
        if not isinstance(es, str):
            es = entry.get("text") if isinstance(entry.get("text"), str) else None
        if es is None:
            continue
        reason = str(entry.get("reason") or "").strip().lower()
        if reason not in REASON_CODES:
            reason = "inventada"
        note = str(entry.get("note") or "").strip()[:240]
        if cue_id in seen:
            continue
        seen.add(cue_id)
        changes.append(
            {
                "id": cue_id,
                "es": es,
                "reason": reason,
                "note": note,
                "order": index,
            }
        )
    return changes, None


def format_rolling_summary(recent_changes: list[dict], max_items: int = 8) -> str:
    if not recent_changes:
        return ""
    lines = []
    for change in recent_changes[-max_items:]:
        fixed = str(change.get("fixed_plain") or change.get("es") or "")
        fixed = " ".join(fixed.split())
        if len(fixed) > 110:
            fixed = fixed[:107] + "..."
        lines.append(f'- [{change.get("reason", "")}] {fixed}')
    return "\n".join(lines)
