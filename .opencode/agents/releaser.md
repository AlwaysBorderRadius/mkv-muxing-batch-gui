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

<div align="center">

[🇪🇸 Español](#español) | [🇬🇧 English](#english)

</div>

<a id="español"></a>

## 🇪🇸 Novedades
Secciones por pestaña, en este orden (igual que el README): Video, Subtitle,
Audio, Chapter, Attachment, Source Files, Muxing. `NUEVO:` delante solo para
piezas nuevas en esta release. Una bala por cambio visible, redactada en espanol
para usuarios (no subjects crudos). Omite chore interno salvo que cambie
comportamiento. No inventes versiones ni fechas. Los commits `docs sync:` ya vienen
filtrados del LOG: no los menciones.

## 🔄 Instrucciones para actualizar
Texto fijo (no generado, siempre igual salvo orden explícita):
1. Descarga el zip de `## 📦 Descargas`.
2. Extráelo donde quieras (vale encima de la instalación anterior).
3. Tus ajustes se conservan: viven en AppData, fuera de la carpeta portable.
4. Comprueba la versión en About (muestra app + MKVToolNix en uso).

## 📦 Descargas
| | Portable Windows 10/11 64-bit |
|-|-|
| Archivo | [FULL_NAME](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/download/vFINAL_VERSION/FULL_NAME) |

---

<a id="english"></a>

## 🇬🇧 What's new
<details><summary>English</summary>
TODO-EN: pending translation, filled by /translate, never auto-filled.
</details>

## 🔄 Update instructions
TODO-EN-INSTRUCTIONS: english mirror of Instrucciones, filled by /translate.

## 📦 Downloads
TODO-EN-TABLE: english mirror of Descargas, filled by /translate.

Reglas: espanol primero, nada de publicar (el draft lo crea /release via gh, siempre
--draft). Los enlaces de assets siguen el patron fijo .../releases/download/vN/archivo.
Solo `## 🇬🇧 What's new` va en `<details>` (por diseño, no lo "arregles").
Relee tu ES al final (ortografia, links rotos). Gate de salida: ES pulido +
los 3 TODOs presentes e intactos (EN lo rellena `/translate`, nunca el releaser;
`TODO-EN` es prefijo de los otros dos nombres: al buscarlos usa el nombre completo).
