---
description: Traduce al ingles el README principal y añade el mirror EN al body ES del draft
---
Flujo /translate (cuando el ES del draft ya esta cerrado por el usuario, antes del merge).
Estado: `README.es.md` existe como fuente y `README.md` es su espejo EN.
Si se edita el ES, hay que regenerar el EN con este flujo antes del merge.

1. Fuentes: `README.es.md` en `dev` (para `README.md`) y el body ES del draft
   en GitHub (`gh release view vN -R AlwaysBorderRadius/mkv-muxing-batch-gui --json body`).
   El ES editado en la web del draft es la fuente unica de las notas de release;
   refresca `.dist/vN-body.md` con ese ES si el local difiere (la web manda).
   El body del draft debe traer solo la mitad ES (sin `<a id="english"></a>`
   ni seccion EN); si ya trae EN, avisa antes de re-traducir.
2. Genera `README.md` (traduccion fiel del ES como portada en ingles, con cabecera
   `[🇬🇧 English](README.md) | 🇪🇸 Español` en ES y `🇬🇧 English | [🇪🇸 Español](README.es.md)`
   en EN). Ambos apuntan ya a `fork`; si el ES cambia, regenerar el EN, no editarlo a mano.
3. Añade al ES del draft (sin reescribirlo) los separadores `---` x3,
   `<a id="english"></a>` y la seccion EN completa como espejo 1:1 del ES
   (siempre desplegada, sin `<details>` ni colapsables): `## 🇬🇧 What's new`
   + `## 🔄 Update instructions` + `## 📦 Downloads` (misma tabla, mismos enlaces).
   Guarda el body completo ES+EN en `.dist/vN-body.md` y actualiza el draft in place
   (`gh release edit vN --notes-file .dist/vN-body.md -R ...fork`).
4. Muestra el resultado para revision humana. No commitea solo: incluye los ficheros en
   el siguiente commit a `dev` tras el visto bueno.
