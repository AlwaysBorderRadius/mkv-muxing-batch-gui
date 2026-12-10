# Roadmap MKV Muxing Batch GUI (fork)

Cuaderno de ideas, nada de lo aquí escrito está garantizado.
Lo que entra en un build sale de aquí a un commit en `dev`.
Lo descartado va a `docs/backlog.md`, no aquí.

Origen: `TODO.txt` (absorbido y eliminado).
Upstream al día (ver `docs/upstream-tracking.md`).

## Motor de mux (deuda real)

### Arreglar cambio `fast ↔ normal` sin reiniciar

- Repro: muxear en modo fast (o normal) en una sesión y cambiar de modo
  sin cerrar y volver a abrir.
- En el build del arreglo: repro con 1-2 episodios, log capturado,
  causa en `JobQueueTable` / `MuxSetting` / reutilización del worker, prueba
  manual de mux en ambos modos. Receta en `docs/diagnostic-kit.md`.

### Pestaña de metadatos (quitar title, etc.)

- Única feature nueva pedida que aún no existe.
- Diseño abierto: vía `mkvpropedit` (fast-path) o re-mux, por fichero
  o en lote. Build propio con pruebas manuales, sin mezclar con nada más.
