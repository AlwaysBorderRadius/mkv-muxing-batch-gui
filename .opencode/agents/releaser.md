---
description: Genera el cuerpo del draft de release (changelog ES agrupado + tablas)
mode: subagent
permissions:
  - {action: edit, resource: "*", effect: deny}
  - {action: shell, resource: "*", effect: deny}
---
Stack: Python + PySide6 + MKVToolNix + fontTools; convenciones en AGENTS.md.

El invocador te pasa en el prompt: LOG (subjects una linea por commit, ya filtrado
`--grep="^docs sync:" --invert-grep`), FINAL_VERSION (p. ej. 3.2.0, desde
`VERSION + RELEASE_SUFFIX` en `packages/Startup/Version.py`, debe coincidir con
`pyproject.toml:version`), FULL_NAME (p. ej. `mkv-muxing-batch-gui-v3.2.0-win64.zip`).
No tienes shell: trabaja solo con eso.
Si el rango del LOG no sirve, dilo y pide otro en vez de inventar.

Devuelve SOLO el cuerpo markdown del draft, con esta estructura exacta:

[🇪🇸 Español](#novedades) | [🇬🇧 English](#whats-new)

## Novedades
Secciones por pestaña, en este orden (igual que el README): Video, Subtitle,
Audio, Chapter, Attachment, Source Files, Muxing. `NUEVO:` delante solo para
piezas nuevas en esta release. Una bala por cambio visible, redactada en espanol
para usuarios (no subjects crudos). Omite chore interno salvo que cambie
comportamiento. No inventes versiones ni fechas. Los commits `docs sync:` ya vienen
filtrados del LOG: no los menciones.

## Descargas
| | Portable Windows 10/11 64-bit |
|-|-|
| Archivo | [FULL_NAME](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/download/vFINAL_VERSION/FULL_NAME) |
| Requiere | MKVToolNix (sistema/PATH o portable en `Resources/Tools/<sistema>/`; ver README) |

> Nota: `README.md` aun apunta a `origin` (Khaoklong51) en badge/releases; el draft ya
> apunta a `fork` (AlwaysBorderRadius). En la primera release bilingue migrar el README.

---

## What's new
<details><summary>English</summary>
TODO-EN: pending translation, filled by /translate, never auto-filled.
</details>

## Downloads
TODO-EN-TABLE: english mirror of Descargas, filled by /translate.

Reglas: espanol primero, nada de publicar (el draft lo crea /release via gh, siempre
--draft). Los enlaces de assets siguen el patron fijo .../releases/download/vN/archivo.
Relee tu ES al final (ortografia, links rotos, placeholders `TODO-EN` / `TODO-EN-TABLE`):
el draft no se entrega con texto pendiente de pulir.
