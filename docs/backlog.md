# Backlog

Cosas descartadas o aparcadas por ahora. No es un plan de trabajo:
lo que entra en un build sale de aquí a un commit en `dev`.

## Infra

### Desvincular el fork (aparcado, sin prisa)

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

## Límites conocidos del `.mks` (comportamiento actual, no pendiente; tras `e4433ac` + `b1f009b` + `556b96c`, v3.2.0)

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

## Deuda técnica aceptada (ciclo fast↔normal sin reinicio, `804e404`)

Verificado con casos B (fast→normal) y C (quitar/re-añadir + subtítulo):
terminal limpia, log híbrido en su sitio. Lo de abajo se deja a
conciencia; reabrir solo si cambian las circunstancias indicadas.

6. **Tipos `Path`/`str` mezclados en nombres de output**
   (`JobQueueTable.get_output_file_name_absolute` y
   `get_output_file_name_folder_path_absolute`): devuelven `Path` en
   la rama normal y `str` (`os.path.join`/`dirname`) en la rama
   fast/overwrite. Funciona porque los llamantes solo lo usan para
   mostrar tamaño y renombrar. Unificar a un solo tipo de extremo a
   extremo cuando se toque esa zona.
   Reabrir solo si: se toca el nombrado de output por otro motivo
   (limpieza de paso, nunca un commit solo para esto).
7. **`check_if_want_to_keep_log_file` largo**
   (`MuxSetting`): la resolución del destino (fast-only → carpeta
   source; resto → destino + fallback al lineEdit) duplica lógica
   parecida a `get_output_file_name_folder_path_absolute`. Se deja
   como está porque cada rama tiene su diálogo de error propio y los
   tests manuales pasan.
   Reabrir solo si: se añade un tercer destino o se cambia la
   política de copia (extraer entonces `_resolve_destination_folder()`
   común).
8. **Señal CRC sin índice** (`CalculateCRCProcessWorker.crc_progress_signal:
   `Signal(int)`, reenviada tal cual por `StartMuxingWorker`): el slot
   de la tabla atribuye por `current_status_job_index` + flag
   `is_crc_calculating_required`. Orden Qt preservado mediante
   resultado, así que un pintado cruzado solo sería un flash
   inofensivo. Retipar la señal con índice es churn en 3 workers.
   Reabrir solo si: se ve un "CRC: …" pintado en el job equivocado.
9. **Log fast multi-carpeta va al destino (decisión, no bug)**:
   sesión solo-fast con fuentes en carpetas distintas copia un único
   log combinado a la carpeta de destino en vez de uno por fuente.
   Partir el log por job sería cambio mayor para un caso borde (lo
   normal es una temporada por carpeta).
   Reabrir solo si: hay quejas reales de batch multi-carpeta solo-fast.
