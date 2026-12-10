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
3. Genera la seccion EN del cuerpo (rellena `TODO-EN` en `## 🇬🇧 What's new` completa +
   `TODO-EN-INSTRUCTIONS` en `## 🔄 Update instructions` +
   `TODO-EN-TABLE` en `## 📦 Downloads` espejo con los mismos enlaces) para pegar en el draft.
   No toques el ES. Preserva tal cual nav con anclas, `<a id>`, wrapper `<details>` y emojis de headings.
   No toques el ES.
4. Muestra el resultado para revision humana. No commitea solo: incluye los ficheros en
   el siguiente commit a `dev` tras el visto bueno.
