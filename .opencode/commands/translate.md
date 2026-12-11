---
description: Traduce al ingles el README principal y la seccion EN del draft desde el ES congelado
---
Flujo /translate (ultimo paso antes del merge, solo con el ES ya cerrado).
Estado: `README.es.md` existe como fuente y `README.md` es su espejo EN.
Si se edita el ES, hay que regenerar el EN con este flujo antes del merge.

1. Fuentes congeladas pre-merge: `README.es.md` en `dev` + notas del preview
   (`.dist/vN-notes.md` de `/changelog-preview`). Si el draft ya existe y su cuerpo ES
   esta mas pulido (via `gh release view vN -R AlwaysBorderRadius/mkv-muxing-batch-gui --json body`, ese manda; si discrepan,
   pregunta.
2. Genera `README.md` (traduccion fiel del ES como portada en ingles, con cabecera
   `[🇬🇧 English](README.md) | 🇪🇸 Español` en ES y `🇬🇧 English | [🇪🇸 Español](README.es.md)`
   en EN). Ambos apuntan ya a `fork`; si el ES cambia, regenerar el EN, no editarlo a mano.
3. Genera la seccion EN completa del cuerpo como espejo 1:1 del ES (siempre
   desplegada, sin `<details>` ni colapsables): `What's new` + `Update
   instructions` + `Downloads` (misma tabla, mismos enlaces).
   Reconcilia antes el local desde el draft: `gh release view vN --json body`;
   si el ES web discrepa de lo local, pregunta. Actualiza el draft in place
   (`gh release edit vN --notes-file .dist/vN-body.md -R ...fork`) y refresca
   la copia local `.dist/vN-body.md` para que no diverjan.
4. Muestra el resultado para revision humana. No commitea solo: incluye los ficheros en
   el siguiente commit a `dev` tras el visto bueno.
