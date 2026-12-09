# Upstream tracking

Este fork reescribió su historial (purga de binarios `Resources/Tools/`),
así que **no hay merge-base con `origin/main`** y el contador ahead/behind
de GitHub no es significativo. El tracking de upstream se hace por rango
de commits, no por comparación de ramas.

## Puntos fijos

- `upstream-fork-point` → `3d65acf` ("change readme format"): commit de
  `origin/main` del que partió este fork (merge-base pre-purga). Inmutable.
- `upstream-last-reviewed` → último commit de `origin/main` revisado.
  Avanza cada vez que se revisan/portan cambios upstream.

## Workflow

```powershell
git fetch origin
git log --oneline upstream-last-reviewed..origin/main   # pendiente
# ... revisar, portar lo útil adaptado (no cherry-pick: los hashes
# locales cambiaron con la purga y JobQueueTable/GetJsonForMkvmergeJob
# divergieron) ...
git tag -f -a upstream-last-reviewed -m "..." <nuevo-SHA>
git push fork upstream-last-reviewed --force
```

No se hacen PRs ni merges contra `origin` nunca: solo merges locales
directos de `dev` a `main`.

## Backports pendientes (desde 3d65acf, 25 commits)

| Upstream | Contenido | Estado |
|---|---|---|
| `44d340c` + `afaea6c` | Fix leak icono overlay taskbar (`WindowsTaskBar.py`) | Hecho: `0f3a6ad` |
| `875e2b0` | Chapter delay (`ChapterDelayDoubleSpinBox` + delay en job) | Hecho: `fac9570` |
| `71566c8` | Múltiples default/forced (issue #2) | Hecho: `611a67a` |
| `d857ea2` + `91c3309` | Audio "Original Language" (`--original-flag`), salida `.mks` | Hecho: `e4433ac` (sin `has_video`, ver ideas) |
| `8bd7d1c` | Recuerda posición de ventana (`MyMainWindow.py` + `Options`) | Hecho: `0741342` como opción `Remember_Window_Placement` |
| `72335d9` + `f9d677b` | Fiabilidad arranque, MKVToolNix junto al exe | Revisar contra `GlobalFiles.py` actual |
| `d18b8b4` | `normal_round` con `Decimal` | Descartado (sync ya redondea) |
| `9a767db`, `339ca39`, `9b8515a` | Compat PySide6, Python 3.12/3.13 | Descartado (ya en 3.14) |
| resto | Reverts, merges testing, debug, CI, `uv.lock`, TODO, README, formateo | Descartado |

## Historial

- 2026-12-09: tags creados en `3d65acf`. Restauradas
  `DEFAULT_SUBTITLE_KARAOKE_STYLE_KEYWORDS` originales (casos reales).
