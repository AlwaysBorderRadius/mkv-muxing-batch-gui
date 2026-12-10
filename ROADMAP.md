# Roadmap MKV Muxing Batch GUI (fork)

Cuaderno de ideas, nada de lo aquí escrito está garantizado.
Lo que entra en un build sale de aquí a un commit en `dev`.
Lo descartado va a `docs/backlog.md`, no aquí.

Orígenes: `TODO.txt` (absorbido y eliminado: bug + pestaña de metadatos),
`docs/upstream-tracking.md` (rango upstream pendiente),
`docs/backlog.md` (aparcado, no es plan activo).

## Motor de mux (deuda real)

### Arreglar cambio `fast ↔ normal` sin reiniciar

- **Origen:** `TODO.txt` absorbido (bug conocido).
- Repro: muxear en modo fast (o normal) en una sesión y cambiar de modo
  sin cerrar y volver a abrir.
- En el build del arreglo: repro con 1-2 episodios, log capturado,
  causa en `JobQueueTable` / `MuxSetting` / reutilización del worker, prueba
  manual de mux en ambos modos. Receta en `docs/diagnostic-kit.md`.

### Pestaña de metadatos (quitar title, etc.)

- **Origen:** `TODO.txt` absorbido (única feature nueva pedida que aún
  no existe).
- Diseño abierto: vía `mkvpropedit` (fast-path) o re-mux, por fichero
  o en lote. Build propio con pruebas manuales, sin mezclar con nada más.

## Upstream pendiente (un solo upstream, sin marcadores)

### `72335d9` + `f9d677b`: fiabilidad de arranque, MKVToolNix junto al exe

- **Origen:** fila `Pendiente` de `docs/upstream-tracking.md`.
- Comparar contra `packages/Startup/GlobalFiles.py` actual
  (`MKVMERGE_PATH` / `MKVPROPEDIT_PATH` / `MKVEXTRACT_PATH`,
  orden PATH → Program Files → `Resources/Tools/<sistema>/`).
- Portar adaptado, nunca cherry-pick (historial purgado, sin merge-base;
  `JobQueueTable` / `GetJsonForMkvmergeJob` divergieron). La fila va a
  la tabla de decisiones en el mismo commit y el tag
  `upstream-last-reviewed` avanza.
- Nunca PRs ni merges contra `origin` (`origin` = Khaoklong51 solo lectura,
  `fork` = trabajo). Ver `docs/workflow.md` y `docs/upstream-tracking.md`.

### `has_video` / jobs sin vídeo: NO es roadmap, sigue aparcado

- Seguimiento en `docs/backlog.md` (`has_video`, backport parcial de
  `d857ea2` en `e4433ac`). Solo sube a roadmap cuando se active,
  en su propio build con pruebas manuales.

## Infra / releases

- Fuente única de versión: `packages/Startup/Version.py:VERSION` manda,
  `pyproject.toml:version` la refleja. Tags siempre `vN`
  (`1.0.4` sin `v` es legado, no repetir). Auditoría en el paso 0
  de `/release`.
- Empaquetado: `setup.py` (cx-Freeze) se mantiene; los zips finales van a
  `.dist/` (gitignored), `build/` queda como scratch local de cx-Freeze
  (gitignored). `Prepare Exe.rar` era pyinstaller legado (2021, superado por
  `setup.py` + `Resources/Icons/App.ico`) y se eliminó del repo.
- Docs bilingües: `README.es.md` = fuente, `README.md` = espejo EN vía
  `/translate`. Flujo `/changelog-preview` (ES en `dev`) →
  README ES → `/translate` → compilado de prueba en `dev` →
  merge `[vN]` + tag lockstep → `/release` (solo `--draft`, publish manual).
  Ver `docs/workflow.md`.
- Antes de publicar una versión: compilar y probar el `.exe`
  (`python setup.py build_exe`, smoke del compilado + mux manual de 1-2
  episodios). Sin esto no hay merge a `main`. Ver gate en
  `docs/workflow.md`.
- Mantener `docs/diagnostic-kit.md` vivo (recetas, no volcado de logs).

## Inferida por la IA (no pedida, descartable sin romper nada)

Las ideas de abajo NO se pidieron en `TODO.txt`, `backlog.md` ni
`upstream-tracking.md`. Son huecos que inferí del código y del historial:

### Attachment: vista de ahorro antes/después (trim/filter)

- Hecho ya: recálculo de total sin acumular por toggles
  (`46c93da`), stats de únicos usados (`6fd2b4f`), `MuxSetting.file_size`
  (+10 MB aprox), columna Size en `VideoTable`.
- Falta (inferido): vista de cuánto ahorra filtrar/trimear
  por fila y en total antes de encolar. Descartar si no interesa.

### Revisión de subtítulos: aplicar en lote + diff visible

- Hecho ya: diálogo de revisión transaccional por pestaña
  (`SubtitleStartReviewDialog.py`,
  `GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES`, `4b840d8`).
- Falta (inferido): aplicar overrides a N ficheros a la vez y mostrar
  el diff de delays antes de encolar
  (`JobQueueTable.apply_subtitle_start_time_sync`).
  Descartar si el flujo actual por fichero basta.
