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

Devuelve SOLO el cuerpo markdown del draft, con esta estructura exacta
(espejo 1:1 del último changelog publicado, p. ej. `.dist/v3.2.0-body.md`):

<div align="center">

[🇪🇸 Español](#español) | [🇬🇧 English](#english)

</div>

<a id="español"></a>

## 🇪🇸 Novedades
Secciones `### Opciones de ...` solo para las áreas con cambios, en orden
README (vídeo, subtítulos, audio, capítulos, adjuntos, archivos fuente,
muxado; `General` vale para lo transversal). `NUEVO:` delante solo para
piezas nuevas en esta release. Una bala por cambio visible, redactada en
español para usuarios (no subjects crudos). Omite chore interno salvo que
cambie comportamiento. No inventes versiones ni fechas. Los commits
`docs sync:` ya vienen filtrados del LOG: no los menciones.
REGLA DE FUENTE ÚNICA: la sección ES se reutiliza verbatim de las notas del
preview (`.dist/vN-notes.md`), ya cerradas. No la regeneres ni re-redactes;
si discrepan, pregunta en vez de inventar.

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
---
---

<a id="english"></a>

## 🇬🇧 What's new

### <Area> Options
Espejo 1:1 del ES, siempre desplegado (sin `<details>` ni colapsables).

## 🔄 Update instructions
Espejo fijo del ES:
1. Download the zip from `## 📦 Downloads`.
2. Extract it anywhere (over your previous install is fine).
3. Your settings are kept: they live in AppData, outside the portable folder.
4. Check the version in About (shows app + MKVToolNix in use).

## 📦 Downloads
| | Portable Windows 10/11 64-bit |
|-|-|
| File | [FULL_NAME](https://github.com/AlwaysBorderRadius/mkv-muxing-batch-gui/releases/download/vFINAL_VERSION/FULL_NAME) |

Reglas: español primero, inglés espejo completo (el EN lo traduce `/translate`
del ES ya cerrado; nunca auto-rellenar ni dejar TODOs en el flujo normal),
nada de publicar (el draft lo crea /release via gh, siempre --draft). Los
enlaces de assets siguen el patrón fijo .../releases/download/vN/archivo.
Relee tu ES al final (ortografía, links rotos). Gate de salida: ES idéntico
a las notas + EN espejo completo.
