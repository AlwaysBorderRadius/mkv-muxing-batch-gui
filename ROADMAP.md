# Roadmap MKV Muxing Batch GUI (fork)

Cuaderno de ideas, nada de lo aquí escrito está garantizado.
Lo que entra en un build sale de aquí a un commit en `dev`.
Lo descartado va a `docs/backlog.md`, no aquí.

Origen: `TODO.txt` (absorbido y eliminado).
Upstream al día (ver `docs/upstream-tracking.md`).

## Motor de mux (deuda real)

### Pestaña de metadatos (quitar title, etc.)

- File Title implementado en una fila de **Mux Setting**: modos
  `Keep existing` / `Custom text` / `Filename` / `Remove title`, aplicado
  en lote con mkvmerge y fast-path mkvpropedit, persistido en `setting.json`.
- Pendiente: otros metadatos (p. ej. cover u otros tags) cuando se pidan;
  ahí tendría sentido valorar una pestaña propia.
