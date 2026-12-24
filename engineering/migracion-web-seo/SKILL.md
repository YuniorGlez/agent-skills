---
name: migracion-web-seo
description: "Use when una web nueva sustituye a una existente, o hay que mejorar su SEO, su presencia en IA y agentes o sus notas de Lighthouse."
version: 1.1.0
author: Hermes + el operador
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [seo, aeo, geo, migracion, redirects, search-console, ga4, lanzamiento, lighthouse, agentes]
    related_skills: [idioma-interfaz-web, accesibilidad-wcag]
---

# Web nueva sin perder el posicionamiento (protocolo de migración)

Protocolo para toda web nueva que **sustituye** a la de un cliente. Sirve a un dev que no sabe SEO:
el agente le pregunta el contexto, decide con los datos y ejecuta el gate. Nació de una migración real
en la que la web nueva se publicó sin sitemap, sin Analytics y sin recrear las URLs antiguas:
49 URLs con 404 y unas 200 impresiones perdidas en un mes. El contenido recortado sin permiso del
cliente fue el cuarto fallo, y el más caro de explicar.

## Mejorar una web (con o sin migración)

Para SEO, AEO, GEO, agentes (is-agentic.com, isitagentready.com), DNS-AID y Lighthouse, sigue
[`references/posicionamiento-agentico.md`](references/posicionamiento-agentico.md). Si además la web sustituye a
otra, se aplican las reglas duras y el gate de este documento, que mandan sobre la referencia.
Para dar la mejora por terminada, `scripts/puerta.py` tiene que acabar en `PASA`; no sustituye al gate de la fase 5.

## When to Use

- Se va a publicar una web nueva en un dominio que **ya tenía web** (rediseño, migración, cambio de stack).
- Una web existente se parte en otra, se agrupan páginas o cambian los slugs.
- Hay que «mantener el posicionamiento» que el cliente ya tenía, o dejarle configurados Search Console y GA4.
- El protocolo de migración no aplica a webs de una sola página sin posicionamiento previo ni a landings en un
  dominio virgen; la referencia de posicionamiento sí.

## Reglas duras (no se negocian ni las decide el agente)

1. **Ninguna URL con impresiones o clics desaparece sin destino.** Se recrea con su URL o se 301 a la más
   cercana. Agrupar seis páginas de servicio en una pierde posicionamiento aunque la página nueva sea mejor.
2. **El contenido es del cliente.** No se reduce ni se reescribe texto antiguo sin que el cliente lo decida.
   La IA tiende a inventar texto que parece plausible: no sustituye a un export del sitio viejo.
3. **El sitemap sale de la fuente de contenido**, no se escribe a mano. Si nunca hubo sitemap, se crea antes de
   lanzar y se envía a Search Console.
4. **Analytics y Search Console se reconcilian antes de lanzar**, no después: en qué cuenta está la propiedad,
   quién tiene acceso, si el GA4 existente es de la agencia anterior.
5. **Los datos deciden la prioridad, no la corazonada ni lo que pide el cliente.** Impresiones/clics de Search
   Console mandan; el interés comercial se suma después, con los datos delante.
6. **No se promete al cliente una frecuencia que no se va a cumplir** (revisión mensual, no semanal).
7. **Canonical, hreflang y sitemap apuntan al dominio final** aunque se construya y se enseñe en un preview.
   Un preview con `noindex` y `robots: Disallow` está bien; con canonical al `.vercel.app`, no.

## Fase 0 — Entrevista al dev (antes de escribir código)

El agente **pregunta** y deja las respuestas escritas en `docs/seo-migracion.md` del repo. Si el dev no sabe
algo, se anota como `PENDIENTE` con dueño y fecha, no se supone. Bloques:

**A. El sitio actual**
1. URL exacta que está en producción (y si hay `www` o variantes, `http://`, index.php…).
2. ¿Qué tecnología era (WordPress, PHP propio, Squarespace, Wix)? ¿Quién la llevaba?
3. ¿Hay sitemap? Si no, ¿se puede listar el contenido viejo sacándolo del menú, de Search Console o de Wayback?
4. ¿Tiene fichas o catálogo (coches, productos, inmuebles, servicios)? ¿Cuántas y con qué patrón de URL?
5. ¿Está en varios idiomas? ¿Son reales o auto-traducción?
6. ¿Se ha vendido el SEO como parte del proyecto? ¿Qué se prometió por escrito al cliente?

**B. Accesos**
7. ¿Tenemos Search Console del dominio? ¿En qué cuenta de Google? ¿Quién es el propietario y quién más es propietario
   o usuario (agencia anterior)?
8. ¿Existe GA4? ¿De quién es la cuenta (la nuestra, la del cliente, la de agencia anterior)?
9. ¿Dónde está el DNS (Vercel, Ionos, otro)? ¿Lo tocamos nosotros?
10. ¿Nos dan acceso o hay que pedírselo al cliente / a la agencia anterior? (fecha solicitada y quién lo pidió).

**C. Contenido y negocio**
11. ¿Qué páginas o servicios son los que traen clientes? ¿Lo sabe el cliente o hay que sacarlo de los datos?
12. ¿Qué contenido se puede tocar y qué no (textos legales, fichas, precios, fotos)?
13. ¿Quién del cliente aprueba contenido y en qué plazo?
14. ¿Qué es una conversión para este negocio (llamada, WhatsApp, formulario, cita, compra, financiación)?
15. ¿Hay otras webs/subdominios del mismo cliente que no se tocan pero comparten marca?

**D. Lanzamiento**
16. Fecha objetivo y quién puede decir «no se publica».
17. ¿Se puede bajar a staging sin tocar el dominio de producción? ¿Cómo se enseña al cliente el preview?
18. ¿Dominio final con `www` o sin `www`? ¿Hay correos o apps apuntando al dominio (no romper MX/A)?

## Fase 1 — Inventario del sitio actual (con datos reales)

No se planifica de memoria. Antes de diseñar el mapa de URLs (desde la carpeta de esta skill):

```bash
python3 scripts/seo_migracion_check.py inventario https://dominio.com --guardar docs/seo/urls-antes.txt
```

- **Search Console** (Render/Exportar): páginas con impresiones y clics de los últimos 16 meses. Es la lista de
  URLs que de verdad importan. Guardarla en `docs/seo/gsc-paginas.csv`. Si aún no tenemos acceso, pedirlo
  (Fase 4) y continuar con el sitemap viejo y Wayback.
- **Sitemap(s) viejo**: descargar con `inventario` y guardar en `docs/seo/urls-antes.txt`. Contar por tipo de URL.
- **Wayback**: `https://web.archive.org/cdx/search/cdx?url=dominio.com&matchType=domain&output=json&filter=statuscode:200`
  para confirmar la lista de URLs y recuperar el texto de las que no existan en ningún otro sitio.
- **GA4**: comprobar si el HTML servido lleva `G-XXXXXXX` y de quién es esa propiedad.

## Fase 2 — Mapa de URLs (el documento que decide)

Una tabla en `docs/seo-migracion.md`: URL vieja → URL nueva → método (200 / 301 / 410) → impresiones GSC →
estado. Reglas:

- Prioridad = impresiones, de más a menos. Las URL con 0 impresiones también entran, pero al final.
- Página que se mantiene con otro slug → **301** a la nueva.
- Varias páginas que se agrupan en una → cada una **301** a la página que las contiene (no 404, no 302).
- Fichas (vehículos, productos) → si el sitio nuevo tiene detalle con otra URL, 301 individual por 301.
  Si son miles, se genera la regla por patrón y se comprueba una muestra de 30 con
  `scripts/seo_migracion_check.py check-urls --base https://preview... --file docs/seo/urls-antes.txt`.
- Lo que no tiene equivalente y no tenía tráfico → 410 explícito, nunca «borrado sin más».
- Las 301 se mantienen **al menos 12 meses** (idealmente para siempre). No se borran al «limpiar».

El agente hace el mapa y lo presenta al dev antes de implementar. Sin mapa aprobado no se toca el deploy.

## Fase 3 — Construcción con SEO técnico desde el inicio

- Una URL por pieza de contenido (servicio, ficha, entrada). Si se abre en modal, la URL cambia igualmente.
- Metadata por página desde la fuente de contenido: `title`, `description` (≤ 158 caracteres, cortada en palabra),
  `alternates.canonical` absoluto al dominio final, Open Graph.
- `sitemap.ts` / sitemap generado desde los mismos arrays de contenido. `robots.ts` / robots.txt con la URL del sitemap.
- `noindex` y `Disallow: /` **solo** cuando el host es preview (`VERCEL_ENV !== 'production'` o equivalente),
  nunca escritos a mano en el HTML final.
- `hreflang` solo de idiomas reales y con contenido traducido. Auto-traducción de relleno = contenido duplicado.
- JSON-LD del tipo que toque (LocalBusiness, Product, Organization, FAQPage) en un solo `@graph`.
- Formularios y botones de contacto con evento de conversión (`generate_lead` o clic a WhatsApp).
- Nada de texto clave dentro de canvas o cargadores de cliente que impidan el HTML servido.

## Fase 4 — Search Console, GA4 y accesos

Antes de crear nada, **auditar en qué cuenta está la propiedad**: abrir
`https://search.google.com/search-console/index?resource_id=sc-domain%3Adominio.com` con cada cuenta de
Google logueada (o `https://search.google.com/u/<N>/...` para la cuenta N) y ver si redirige a `not-verified`.
Comparar además con `dig +short TXT dominio.com` (¿hay `google-site-verification`?) y con el HTML de la home.
Casos:

| Situación | Qué se hace |
|---|---|
| Propiedad GSC con nuestra cuenta verificada | Nada, se usa. Anotar propietarios actuales y no borrarlos. |
| Propiedad de la agencia anterior o del cliente | Pedir acceso como propietario (email al cliente / agencia). No crear una nueva huérfana para no tener dos. |
| Sin propiedad | Crear de tipo **dominio**, verificar por TXT en el DNS, enviar sitemap. |
| GA4 no existe o es de la agencia anterior | Crear propiedad en la cuenta de la agencia o del cliente (decidir con el cliente), moneda EUR, país correcto. |
| No hay acceso al DNS | Pedir el TXT al que lo tenga; no crear propiedad de prefijo URL como parche. |

Email al cliente/agencia (en inglés o español, adaptar nombre):

```
Asunto: Acceso a Search Console y Analytics de <dominio>

Hola <nombre>:

Para no perder el posicionamiento que la web ya tiene, necesitamos acceso de lectura a
Search Console y a Google Analytics de <dominio> antes de publicar la web nueva.
Concretamente:

- Search Console: añadir a <correo@agencia.com> como propietario (o como usuario)
  en la propiedad del dominio <dominio>.
- Google Analytics: añadir el acceso con rol lector en la propiedad existente,
  y decirnos si tiene alguna métrica o conversión configurada que haya que mantener.

Si la propiedad está a nombre de otra agencia, ¿puedes pedirles que nos añadan hoy?
Nosotros nos encargamos de todo lo demás.
```

## Fase 5 — Gate de pre-lanzamiento (ejecutable, bloqueante)

El gate se pasa sobre la URL que se va a publicar, no sobre el dominio viejo. **Si falla, no se publica.**

```bash
# Preview (con noindex correcto) que se prepara para el dominio final:
python3 scripts/seo_migracion_check.py gate \
  https://preview.ejemplo.vercel.app --final https://ejemplo.com --preview

# Producción, después de lanzar:
python3 scripts/seo_migracion_check.py gate https://ejemplo.com

# ¿Qué pasa con las URLs viejas?
python3 scripts/seo_migracion_check.py check-urls \
  --base https://ejemplo.com --file docs/seo/urls-antes.txt
```

Comprueba: `robots.txt` (bloqueo solo en preview), `meta robots` (noindex solo en preview), `canonical` y
`hreflang` al dominio final, `sitemap.xml` con el host final y sus URLs, títulos/descripciones vacíos,
presencia de GA4 (`--exigir-ga4` para que sea error). `check-urls` devuelve OK / redirigida / 404 por cada
URL vieja. Sale con código 1 si hay errores: sirve para un `predeploy`.

## Fase 6 — Lanzamiento

1. Bajar el TTL del DNS unas horas antes.
2. Publicar y pasar `gate` **sin** `--preview` en el dominio final.
3. En Search Console: enviar el sitemap y usar la «Inspección de URLs» en la home y en 3-5 páginas clave.
4. Pasar `check-urls` sobre `https://` y `www.` (ambos).
5. Probar que las 301 no encadenan más de un salto y que los enlaces internos apuntan a la URL final.
6. Avisar al cliente en lenguaje no técnico.

## Fase 7 — Primeros 7 y 30 días

- Comparar en GSC, por página, impresiones y clics contra el periodo anterior a la migración de la misma
  longitud (no contra la semana previa si hay estacionalidad).
- Listar las 404 nuevas (Search Console → Páginas → «No encontrada (404)») y dictaminar cada una: falta el 301
  o es ruido.
- Reindexación: las URL con 301 tardan semanas en trasladar el tráfico. No «arreglar» nada en 48 h.
- Revisión con el cliente con periodicidad **mensual**.

## Qué queda escrito en el repo

- `docs/seo-migracion.md` — respuestas de la Fase 0, propietarios y accesos, fecha de lanzamiento.
- `docs/seo/urls-antes.txt`, `docs/seo/gsc-paginas.csv` — inventario y datos de partida.
- La tabla de mapa de URLs.

## Pitfalls (de la migración que los produjo)

- **Faltó sitemap durante años.** Ni la agencia anterior ni la nueva lo subieron: Google adivinaba las URLs.
  Un sitemap no es opcional al entregar.
- **Se agruparon seis páginas en una sin recrear las URLs antiguas**: 49 404 y ~200 impresiones perdidas en un mes.
- **Páginas del footer en blanco y con `noindex`** (aviso legal, privacidad, cookies, sobre nosotros): se
  heredó el noindex de la plantilla. Revisar las legales también.
- **Footer con dos páginas de cookies** duplicadas: uno de los dos enlaces cae en un 404 o en una página vacía.
- **Analytics mal instalado y en la cuenta de la agencia anterior**: nadie sabía quién tenía la propiedad.
  Se resuelve en Fase 0/4, antes de publicar.
- **Se recortó contenido sin consultar al cliente.** Aunque la IA diga que sobra, el texto es del cliente.
- **Verificar la propiedad días después del lanzamiento** deja un hueco de datos sin vuelta atrás. Si no hay
  acceso antes, se pide antes.
- **No decir «ya está» sin `curl` al dominio final.** El preview no cuenta.
- **Un sitemap puede apuntar al dominio final y el HTML del preview llevar el canonical al `.vercel.app`.**
  Las dos cosas se comprueban por separado con `gate`.

## Ver también

- Cómo crear y verificar Search Console por TXT en DNS y GA4 desde cero: documentar los IDs (`G-XXXX`) y
  usar el consentimiento de cookies antes de cargar la etiqueta.
- Cómo estructurar las páginas y su JSON-LD: una URL por pieza, respuesta corta al principio, FAQ real.
- Contrato de eventos de conversión (un solo `generate_lead` por solicitud confirmada).
