# Backlog

Cosas descartadas o aparcadas por ahora. No es un plan de trabajo:
lo que entra en un build sale de aquí a un commit en `dev`.

## Infra

### Desvincular el fork (pendiente, sin prisa)

El banner "X commits ahead / Y behind" contra `origin` (Khaoklong51)
nunca volverá a tener sentido: la purga de binarios dejó las historias
inconexas (sin merge-base). Opciones:

1. **Dejarlo estar (actual):** ignorar el banner. No se hacen PRs ni
   merges contra `origin` nunca. El tracking real es
   `git fetch origin && git log --oneline upstream-last-reviewed..origin/main`.
2. **Desvincular el fork:** repo Settings → "Detach fork" (o pedir a
   support). El repo pasa a standalone, el banner desaparece para siempre.
   Después: `git remote remove origin` en local. Se pierde la etiqueta
   "forked from". Los tags `upstream-fork-point` /
   `upstream-last-reviewed` siguen funcionando igual.

Decisión: esperar hasta que el banner moleste de verdad.

## Features

### Inferidas por IA, descartadas por el dueño (sin rastro en roadmap)

- Vista de ahorro antes/después en `FontsAnalysisDialog`: hecha
  (muestra por episodio lo conservado vs total y trimado).
- Revisión de subtítulos en lote + diff: descartada, basta el flujo actual
  por fichero.

### Jobs sin vídeo (`has_video`, backport de `d857ea2` + `91c3309`)

Hecho y publicado en v3.2.0: portado parcial en `e4433ac`
(audio "Original Language" + salida `.mks` sin `has_video`), completado en
`b1f009b` (filas `.mks` automáticas) + `556b96c` (guards para jobs sin
vídeo). Se conserva aquí el contexto original; los límites conocidos están
abajo.

**Para qué sirve:** muxear solo audio/subtítulos/adjuntos sin ningún
vídeo fuente, generando un `.mks`. Casos reales: empaquetar un pack de
fuentes + subtítulos sincronizados, generar un `.mks` de doblaje para
adjuntar después, salidas audio-only.

**Cómo lo resuelve upstream:** las filas del queue sin vídeo toman el
nombre del subtítulo como plantilla de salida (`output_N.mkv` si ni eso
hay) y `video_name_absolute = ""` para que nada lo confunda con un
fichero fuente real.

**Qué se tocó en nuestro código:**

1. `JobQueueTable.set_row_value_name` / `setup_queue`: filas sin vídeo
   con plantilla de nombre + `has_video = False`.
2. `StartMuxingWorker`: saltar CRC/espacio/mkvpropedit si no hay vídeo.
3. `GetJsonForMkvmergeJob`: `json_info` vacío sin fuente,
   `setup_input_video_command` vacío, `setup_output_video_command` sin
   overwrite.
4. **Choques con nuestro código:** `extract_embedded_assets(video)` y
   `apply_subtitle_start_time_sync` asumen vídeo por fila → guardar con
   `if has_video` en ambos y en el worker del diálogo de análisis.
   Columna "Size Before" y `MuxSetting.file_size` asumen fuente en disco.
5. Riesgo UX: filas "fantasma" si el usuario no entiende por qué hay un
   job sin vídeo (mitigado: las filas extra solo nacen de subtítulos
   huérfanos, ver límites abajo).

## Límites conocidos (tras `b1f009b` + `556b96c`, v3.2.0)

La fila `.mks` nace del subtítulo huérfano más largo: si hay más filas
de vídeo que de subtítulos no hay `.mks` extra; si hay más subtítulos
que vídeos, las filas extra son `.mks` automáticos. No hay UI para crear
un `.mks` a mano ni para elegir qué subtítulo lo nombra (siempre el del
grupo 0). El diálogo de `FontsAnalysisDialog` muestra "Episode N (no video)"
para esas filas.

## Deuda técnica aceptada (reviewer `efc6c05`, ronda `18fe425`)

Hallazgos descartados a conciencia. Reabrir solo si cambian las
circunstancias indicadas.

1. **Busy-wait + cancelación parcial del warmup**
   (`JobQueueTable._warmup_embedded_assets`): el `while isRunning +
   processEvents + wait(100)` es reentrante y la cancelación solo se
   chequea entre vídeos (un `mkvextract` en curso llega hasta
   `timeout=240`). Hacerlo asíncrono exigiría reescribir
   `add_to_queue_button_clicked` y el estado de botones. Patrón
   estándar de `QProgressDialog`; aceptado.
   Reabrir solo si: hay quejas reales de congelamiento en warmup.
2. **Retorno triple muerto en `_get_font_data`**: siempre retorna
   `(data, hash, None)` y los llamantes re-leen con `read_bytes()` en
   hit. Preexistente, funciona. Refactor cuando se toque esa función.
   Reabrir solo si: se toca `FontAnalysis` por otro motivo (limpieza
   de paso, nunca un commit solo para esto).
3. **Clave de caché solo `path`**: validación `(mtime, size)` posterior,
   sin `resolve()`. Funcional; `a/./b` vs `a/b` duplican entrada.
   Mejora menor para cuando se toque el LRU.
   Reabrir solo si: se toca el LRU/warmup por otro motivo (limpieza
   de paso, nunca un commit solo para esto).
4. **Over-invalidación en `clear_path_caches`**: cualquier cambio de
   carpeta evicta también `_embedded_assets_cache` (re-extracción cara).
   Correcto por exceso; limpieza selectiva por pestaña solo si el
   profiling lo pide.
   Reabrir solo si: cambias de carpeta a menudo con los mismos vídeos
   y se nota la re-extracción.
5. **Off-by-one del progreso del warmup**: `setValue(index)` nunca
   alcanza `total`. Cosmético del diálogo; `close()` al terminar lo
   oculta.
   Reabrir solo si: se rediseña el diálogo de progreso.
