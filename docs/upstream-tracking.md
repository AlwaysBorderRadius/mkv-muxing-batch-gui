# Upstream tracking

Este fork reescribió su historial (purga de binarios `Resources/Tools/`),
así que **no hay merge-base con `origin/main`** y el contador ahead/behind
de GitHub no es significativo. El tracking de upstream se hace por rango
de commits, no por comparación de ramas.

`upstream-last-reviewed` = último commit de `origin` **revisado**
(mirado y decidido: portar / descartar / pendiente). Revisado no
implica porteado; para eso está la tabla.

## Rango vigilado

- Fork-point: `3d65acf` (2025-10-20, "change readme format").
- Last-reviewed: `ab065e5` (2026-10-01, "add STOP_AFTER_VIDEO_TRACK_END debug").

## Workflow

```powershell
git fetch origin
git log --oneline upstream-last-reviewed..origin/main   # pendiente
# ... revisar, portar lo útil adaptado (no cherry-pick: los hashes
# locales cambiaron con la purga y JobQueueTable/GetJsonForMkvmergeJob
# divergieron) ...
git tag -f -a upstream-last-reviewed -m "<fecha SHA>: <asunto>" <nuevo-SHA>
git push fork upstream-last-reviewed --force
# ... y añadir las filas correspondientes a la tabla en el mismo commit
```

No se hacen PRs ni merges contra `origin` nunca: solo merges locales
directos de `dev` a `main`.

Este documento solo contiene SHAs/fechas de commits upstream y decisiones
tomadas. No contiene contadores ni fechas de trabajo local.

## Decisiones

| Upstream | Contenido | Decisión |
|---|---|---|
| `44d340c` + `afaea6c` | Fix leak icono overlay taskbar (`WindowsTaskBar.py`) | Portado: `0f3a6ad` |
| `875e2b0` | Chapter delay (`ChapterDelayDoubleSpinBox` + delay en job) | Portado: `fac9570` |
| `71566c8` | Múltiples default/forced (issue #2) | Portado: `611a67a` |
| `d857ea2` + `91c3309` | Audio "Original Language" (`--original-flag`), salida `.mks`, jobs sin vídeo (`has_video`) | Portado: `e4433ac` + `b1f009b` + guards `556b96c` (límites en `docs/backlog.md`) |
| `8bd7d1c` | Recuerda posición de ventana (`MyMainWindow.py` + `Options`) | Portado: `0741342` como opción `Remember_Window_Placement` |
| `72335d9` + `f9d677b` | Fiabilidad arranque, MKVToolNix junto al exe | Portado: `dbd6cb2` (custom/nearby paths, sin shell, cleanup seguro) |
| `d18b8b4` | `normal_round` con `Decimal` | Descartado (sync ya redondea) |
| `9a767db`, `339ca39`, `9b8515a` | Compat PySide6, Python 3.12/3.13 | Descartado (ya en 3.14) |
| resto hasta `ab065e5` | Reverts, merges testing, debug, CI, `uv.lock`, TODO, README, formateo | Descartado |
