---
description: Genera la mitad española del cuerpo del draft de release (changelog ES agrupado + tablas)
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

Devuelve SOLO la mitad española del cuerpo del draft, lista para subir tal cual
como body inicial (espejo 1:1 del último changelog publicado; el espejo EN lo
añade `/translate` después sobre el ES editado en la web):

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
`docs sync:` ya vienen filtrados del LOG: no los menciones. Incluye cualquier
cambio visible que el invocador te indique aunque no salga en los commits
(p. ej. tools portables actualizadas).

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

Reglas: español primero y único; NO añadas separadores `---`, ni
`<a id="english"></a>`, ni sección EN, ni marcadores de pendiente. El EN lo
añade `/translate` después como espejo 1:1 del ES editado en la web. Nada de
publicar (el draft lo crea /release via gh, siempre --draft). Los enlaces de
assets siguen el patrón fijo .../releases/download/vN/archivo. Relee tu ES al
final (ortografía, links rotos).
