---
description: Vista previa del changelog ES para la proxima release (sin empaquetar ni subir)
agent: releaser
---
Genera el preview del changelog ES en modo sin efectos (sin crear nada en GitHub).
Las notas son la FUENTE ÚNICA de la sección ES: redáctalas ya como texto
final del cuerpo (no como borrador), porque el body las reutiliza verbatim
y el README ES deriva de ellas.

Base del rango: el tag del ultimo release PUBLICADO (ver con `gh release list -R
AlwaysBorderRadius/mkv-muxing-batch-gui`; los tags legacy sin `v` no se repiten).
No hardcodees la base: determinala con
`git tag --list "v*" --sort=version:refname` (o `gh release list -R ...fork` para el ultimo
PUBLICADO, no el ultimo tag git). Si el usuario indica otra base en el mensaje, usa esa;
si el LOG de abajo no cubre el rango pedido, pide el log correcto en vez de inventar.

Datos:
!`git tag --list "v*" --sort=version:refname`
!`git log --no-merges --grep="^docs sync:" --invert-grep <base>..HEAD --oneline`

FINAL_VERSION = `VERSION + RELEASE_SUFFIX` (`packages/Startup/Version.py`; debe coincidir
con `pyproject.toml:version`). FULL_NAME = `mkv-muxing-batch-gui-vFINAL_VERSION-win64.zip`.
Artefacto final en `.dist/vFINAL_VERSION/` (gitignored).

El agente principal guarda tu salida en `.dist/vFINAL_VERSION-notes.md` para usarla de chuleta
del README ES. No ejecutes nada, no toques GitHub.
