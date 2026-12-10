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
