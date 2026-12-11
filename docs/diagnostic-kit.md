# Kit de diagnóstico (mux / extracción / fuentes / sync)

Kit reutilizable: cómo depurar una clase de fallo la próxima vez,
no un volcado de logs. Cada sección: síntoma, firmas que buscar,
repro mínima, qué se sabe vs qué está abierto, contención y estado
final. Los tripwires retirados van abajo para que no se acumulen en
el código.

## 1. Incidente cerrado: cambio `fast ↔ normal` exigía reinicio

- **Origen:** `ROADMAP.md` (bug absorbido de `TODO.txt`, ya eliminado).
  Cerrado y verificado en `dev` (`9439fc3` → `4cd1bc9` → `804e404`);
  la entrada sale de `ROADMAP.md` y la deuda residual queda en
  `docs/backlog.md` (puntos 6-9).
- Síntoma (reportado): muxear en modo fast o normal en una
  sesión, y al cambiar de modo sin cerrar + relanzar fallaba.
- Causas encontradas: flag `USE_MKVPROPEDIT` pegado entre muxes (el
  diálogo fast no aparecía y el subtítulo quedaba fuera); lo mismo
  para `OVERWRITE_SOURCE_FILES` (un overwrite previo suprimía la
  copia del keep-log); `DESTINATION_FOLDER_PATH` vacío en fast (ese
  modo salta `check_destination_path`); progreso tardío pintando
  sobre la celda de estado ya reemplazada (`QLabel already deleted`).
- Fixes: reset de ambos flags al iniciar cada mux; fallback al texto
  del lineEdit + log híbrido (solo-fast → carpeta source, resto →
  destino); guard por fila (`current_status_job_index` +
  `isinstance(cell, StatusWidget)`), lo tardío se ignora en silencio.
- Verificación: casos B (fast→normal) y C (quitar/re-añadir +
  subtítulo) con output, log en su sitio y terminal limpia.
- Cómo re-armar el kit si regresa:
  - Arranque limpio → muxear 1 episodio en fast → cambiar a normal →
    capturar log completo (`main.py`, nivel DEBUG en `GlobalFiles.py`).
  - Buscar `mode`, `worker`, `mkvmerge` y excepciones en
    `JobQueueTable` / `MuxSetting`.
  - Bisectar en árbol limpio (`git bisect` o un worktree aparte, o un
    commit temporal; nunca `git stash` en árbol sucio: riesgo de perder
    trabajo sin commitear) sobre cambios de `JobQueueTable` /
    `MuxSetting` / worker; probar ambas direcciones (fast→normal, normal→fast).
  - Contención esperada: receta reproducible aquí + fix en su propio
    build con prueba manual de mux en ambos modos (ver
    verificación en `docs/workflow.md`).

## 2. Fallos de `mkvmerge -J` / `mkvextract` (herramientas ausentes)

- Síntoma: el job falla al analizar o al extraer, o aviso
  de filtrado desactivado.
- Firmas que buscar: código de salida de `mkvmerge` / `mkvextract`,
  `WarningDialog` de extracción, fallback "sin filtrar pero
  avisando" (ver `AGENTS.md`: nunca `except: pass` silencioso en
  ruta de mux/extracción).
- Repro: renombrar `Resources/Tools/<sistema>/mkvmerge*` y ejecutar
  solo con PATH / Program Files disponibles; comprobar el orden de
  resolución en `packages/Startup/GlobalFiles.py` (`MKVMERGE_PATH`,
  `MKVPROPEDIT_PATH`, `MKVEXTRACT_PATH`).
- Sabido: el fallback es seguro (no filtrar) pero debe avisar. Una
  herramienta ausente nunca se omite en silencio.

## 3. Fuentes: filtro erróneo / subset que rompe karaoke

- Síntoma: fuente marcada como no usada por error, o subset que rompe
  subs con estilo (karaoke, rótulos).
- Firmas: fichero + hash + familia en los logs de `FontAnalysis.py`
  (familias por hash, dedupe por identidad PostScript,
  `extract_embedded_assets`). Parseo de etiquetas de subtítulos en dos
  pasadas (`bd077c6`, `9ab9326` palabras karaoke de casos reales).
- Repro: 1-2 episodios con fuentes embebidas + ASS con karaoke;
  comparar la vista previa de `FontsAnalysisDialog` por episodio con el
  resultado encolado; mantener claves de caché `(path, mtime, size)`
  (nunca solo `path`).
- Sabido: `filter_and_trim_attachments` y
  `SingleJobData.attachments_absolute_path` deben mantener un único
  tipo `Path` vs `str` de extremo a extremo. Trabajo pesado
  (`mkvmerge -J`, `mkvextract`, subset) fuera del hilo GUI (`QThread` /
  `QThreadPool` con cancelación al cerrar el diálogo).

## 4. Sync de inicio de subtítulos: delay erróneo

- Síntoma: tanda sincronizada al tiempo de inicio erróneo, u override perdido.
- Firmas: `get_subtitle_cues` /
  `compute_start_time_sync_delays` en
  `packages/Startup/SubtitleStartTimeSync.py` (SRT/ASS/SSA/VTT/SUB),
  overrides por fichero en
  `GlobalSetting.SUBTITLE_SYNC_START_OVERRIDES`, revisión
  transaccional (`4b840d8`, `SubtitleStartReviewDialog.py`),
  `JobQueueTable.apply_subtitle_start_time_sync`.
- Repro: tanda de referencia (tiempos correctos) + tanda desplazada, 1-2
  episodios; aislar el parser (lista de cues) del cálculo del delay, y
  comprobar el mapa de overrides por `tab_index`.
- Sabido: el sync ya redondea, se descartó `Decimal normal_round`
  de upstream (`upstream-tracking.md`).

## 5. Congelamientos de la GUI (hilos)

- Síntoma: la UI se cuelga al analizar / encolar / muxear.
- Checklist: trabajo pesado fuera del hilo GUI; no mantener locks
  durante subprocesos; señales cross-thread con mutex/cola, nunca flag
  plano compartido; workers cancelables al cerrar el diálogo. Ver
  convenciones en `AGENTS.md`.

## 6. Retirado (diagnóstico cumplido o vetado)

- Nada retirado aún. Este kit empieza abierto: las secciones 1-5 son
  recetas vivas. Mover aquí los tripwires cuando su incidente se cierre
  o el dueño los vete, con los commits necesarios para re-armarlos.
