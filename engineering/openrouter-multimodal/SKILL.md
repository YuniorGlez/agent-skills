---
name: openrouter-multimodal
description: Use when OpenRouter handles image, audio, video or Jev.
---

# Una clave, cinco superficies

Texto, mirar una imagen, generar una imagen, voz, transcripción, vídeo y decisiones. Todas con la misma
clave (`OPENROUTER_API_KEY`) y todas desde el servidor. Lo que rompe proyectos no es la clave: es dar
por hecho que **todos los endpoints son iguales**. No lo son, y el que se equivoca recibe un 200 con
basura o un 404 que parece un fallo de red.

## Cuándo se usa

- La app ya hace texto con OpenRouter y hay que añadir imagen, voz o vídeo.
- Hay que **elegir modelo** y no se quiere ir al más caro por defecto.
- Hay que decidir entre opciones con un modelo de decisión (clasificar, filtrar, puntuar) en vez de
  generar texto.

## La regla que no se salta

**Una clave, siempre en el servidor.** La variable de entorno del proyecto; la llamada, desde una función
`/api/...`. Y una segunda: **cada superficie se cobra distinto** —tokens, por imagen, por segundo— así
que el coste se lee del `usage` de *esa* respuesta, nunca de una tabla copiada.

## Mapa de endpoints (comprobado hoy, 28-oct-2026)

Verificado contra `openrouter.ai` sin clave: una ruta que existe responde 401 (o 400 si el cuerpo no
vale) y una que no existe responde 404.

| Superficie | Petición | Respuesta |
|---|---|---|
| Texto | `POST /api/v1/chat/completions` | JSON con `choices[0].message.content` y `usage` |
| Mirar una imagen | `POST /api/v1/chat/completions`, parte `image_url` en `content` | igual que texto |
| Generar imagen | `POST /api/v1/images` — **no** es chat/completions | `data[0].b64_json`, `media_type`, `usage.cost` |
| Voz (texto a audio) | `POST /api/v1/audio/speech` | **bytes de audio**, no JSON |
| Transcribir audio | `POST /api/v1/audio/transcriptions` | JSON con el texto y `usage` |
| Vídeo (generar) | `POST /api/v1/videos` → `GET /api/v1/videos/{id}` → `GET /api/v1/videos/{id}/content` | trabajo asíncrono: enviar, sondear, descargar |
| Decisiones | `POST /api/alpha/decisions` — **sin `v1`** | JSON con `answers` |
| Catálogo | `GET /api/v1/models`, `GET /api/v1/images/models`, `GET /api/v1/videos/models`, `GET /api/v1/generation?id=…`, `GET /api/v1/credits` | JSON |

`/api/v1/alpha/decisions` devuelve **404**: la ruta vive en `/api/alpha/decisions`. Está comprobado hoy
comparando ambas.

Sobre la imagen: la ruta documentada hoy es `/api/v1/images` con `model`, `prompt` y, opcional,
`aspect_ratio`, `resolution`, `quality`, `output_format` (`png`, `jpeg`, `webp`, `svg`) y `n` para varias
imágenes. `modalities` sigue existiendo en el esquema de `chat/completions`, pero **la vía documentada
hoy para generar una imagen es `/api/v1/images`**; si un tutorial manda `modalities`, se cambia a la ruta
nueva. NO VERIFICADO que la forma antigua funcione igual.

## Qué modelo para qué (precios leídos hoy del catálogo)

**Regla de vigencia:** esta tabla es una foto; antes de recomendar o fijar un modelo, ejecuta
`GET https://openrouter.ai/api/v1/models` y mira `pricing` y `architecture.input_modalities` (o los filtros
`?input_modalities=image|audio|video` y `/api/v1/images/models`). El knowledge cutoff no es el catálogo:
comprobado, `deepseek/deepseek-v4.1-flash-1214` acepta texto+imagen, 1.048.576 de contexto y
cuesta 0,15/0,60 $/M, más barato y capaz que `google/gemini-3.5-flash-lite` (0,30/2,50 $/M);
`deepseek/deepseek-v4-flash-vision-exp` queda en 0,216/0,647 $/M. Si la tabla y el catálogo vivo discrepan,
manda el catálogo y actualiza la tabla.

| Tarea | Modelo | $/M entrada | $/M salida | Contexto |
|---|---|---|---|---|
| Resumir, clasificar, etiquetar | `deepseek/deepseek-v4.1-flash-1214` | 0,034 | 0,46 | 1.048.576 |
| Alternativa con audio y vídeo de entrada | `google/gemini-3.1-flash-lite` | 0,25 | 1,50 | 1.048.576 |
| Mirar imágenes barato | `anthropic/claude-haiku-5.5` | 0,10 | 0,50 | 1.000.000 |
| Redactar (aquí sí merece pagar) | `anthropic/claude-sonnet-5.5` | 2,00 | 10,00 | 1.000.000 |
| Alternativa de redacción | `openai/gpt-6.1-sol` | 2,00 | 10,00 | 1.050.000 (por encima de 272.000 tokens de prompt: 4,00 / 15,00) |
| Generar imagen | `google/gemini-3.1-flash-image` | 0,50 | 3,00 | 131.072 (además, por imagen de salida: 0,00006 $/token) |

Regla: **el modelo caro solo para redactar**. Para etiquetar o resumir, uno pequeño; para decidir, uno
de decisión. Y ojo con `deepseek/deepseek-v4.1-flash` sin sufijo: es otro snapshot (`…-20260910`), con
  otro precio (0,13 / 0,59). El campo `model` de la respuesta dice cuál respondió.

Cómo se comprueba el catálogo y quién sirve cada superficie:

```bash
curl -s 'https://openrouter.ai/api/v1/models?output_modalities=image' | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data']))"
# esperado hoy: 63 modelos que generan imagen

curl -s 'https://openrouter.ai/api/v1/models?input_modalities=image' | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data']))"
# esperado hoy: 309 modelos que aceptan imagen

curl -s https://openrouter.ai/api/v1/images/models | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data']))"
# esperado hoy: 61 modelos en la API de imagen
```

Los mismos filtros existen como `output_modalities=video` y `input_modalities=audio` / `video`. Un
identificador que no sale de esas listas no existe y no se inventa.

## Texto y mirar una imagen

```js
// api/mirar.js
const r = await fetch('https://openrouter.ai/api/v1/chat/completions', {
  method: 'POST',
  headers: { Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({
    model: 'anthropic/claude-haiku-5.5',
    messages: [{
      role: 'user',
      content: [
        { type: 'text', text: '¿Está el logo arriba a la izquierda? Responde sí o no y por qué.' },
        { type: 'image_url', image_url: { url: 'data:image/png;base64,...' } },  // o una URL https
      ],
    }],
  }),
});
const j = await r.json();
const salida = j.choices?.[0]?.message?.content;
const coste = j.usage?.cost;   // importe real de esta llamada
```

Una imagen grande cuesta más que la pregunta: se reduce antes de enviarla, no después.

## Generar una imagen

```js
const r = await fetch('https://openrouter.ai/api/v1/images', {
  method: 'POST',
  headers: { Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({
    model: 'google/gemini-3.1-flash-image',
    prompt: 'Ilustración plana de una carpeta abierta con documentos, fondo blanco',
    aspect_ratio: '16:9',
    resolution: '1K',
  }),
});
const j = await r.json();
const png = Buffer.from(j.data[0].b64_json, 'base64');   // j.data[0].media_type dice el formato
const coste = j.usage?.cost;
```

No todas las imágenes salen en PNG: `media_type` puede ser `image/jpeg`, `image/webp` o `image/svg+xml`.
Se usa ese campo para nombrar el fichero, no una extensión fija.

**Trampas medidas al generar en lote (10-nov-2026, 44 imágenes con `openai/gpt-image-2.6-sunburst`):**

- **Coste y ritmo:** 16:9 con `quality: high` = **0,033 $/imagen** y **35–60 s**. Sirve para presupuestar antes
  de lanzar 20.
- **`403 Forbidden` intermitente con 4 peticiones simultáneas**, sin mensaje ni `usage`. A **2 concurrentes** no
  falló ninguna: el lote va a 2 y las caídas se reintentan solas (`--only` con el id completo, no el prefijo).
- **Inventa nombres propios** en listas (colegios, ciudades, escuelas). Si el rótulo importa, se le pasa la lista
  exacta entre comillas; con 4 nombres reales acertó tildes y grafías. Un nombre inventado en un entregable al
  cliente es un fallo, no un rasgo del boceto.
- **Verificar con OCR tiene falsos negativos:** un modelo de visión no lee pies de página de 10 px y marca
  «falta texto» donde sí está. Se abre el PNG marcado antes de regenerar.
- **`modalities` en `chat/completions` no es la vía**; sigue siendo `/api/v1/images` con `aspect_ratio`,
  `quality`, `output_format`.

## Voz y transcripción

```js
// texto -> audio: la respuesta son bytes, no JSON
const r = await fetch('https://openrouter.ai/api/v1/audio/speech', {
  method: 'POST',
  headers: { Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({ model: '<modelo con salida de audio>', input: 'Bienvenido al curso.', voice: '<voz>', response_format: 'mp3' }),
});
const audio = Buffer.from(await r.arrayBuffer());   // se guarda o se devuelve con content-type audio/mpeg
```

La ruta es compatible con la API de audio de OpenAI (`input`, `voice`, `response_format`), así que sirve
un cliente de OpenAI apuntando a `https://openrouter.ai/api/v1`. Los nombres exactos de voz y de modelo
dependen del proveedor: se leen del catálogo, no se escriben de memoria.

Para transcribir, `POST /api/v1/audio/transcriptions`. Acepta tres formas: el audio en **base64** dentro
del JSON, `multipart/form-data` con el fichero en el campo `file`, o una `source_url` con el audio ya
alojado. La de base64 es la que menos depende de permisos sobre el fichero remoto.

## Vídeo: asíncrono, sin atajos

```bash
# 1. enviar el trabajo
curl -s -X POST https://openrouter.ai/api/v1/videos \
  -H "Authorization: Bearer $OPENROUTER_API_KEY" -H 'content-type: application/json' \
  -d '{"model":"<modelo de vídeo>","prompt":"<descripción>","duration":5,"aspect_ratio":"16:9"}'

# 2. sondear hasta completed (el id lo devuelve el paso 1)
curl -s https://openrouter.ai/api/v1/videos/<id> -H "Authorization: Bearer $OPENROUTER_API_KEY"

# 3. descargar el fichero
curl -s -o salida.mp4 https://openrouter.ai/api/v1/videos/<id>/content -H "Authorization: Bearer $OPENROUTER_API_KEY"
```

Un vídeo tarda minutos y no se cobra igual que un texto: se enseña el estado en pantalla y no se bloquea
la interfaz esperando.

## Decisiones: lo que está y lo que no

La ruta existe (`POST /api/alpha/decisions`, 401 sin clave, hoy). Es otra cosa que generar texto: **elige**
entre opciones y devuelve probabilidades, en milisegundos.

**Comprobado el 29-oct-2026 con llamadas reales**, no con el catálogo: la ruta es
`POST https://openrouter.ai/api/v1/systemone` y devuelve `answers` y `usage.cost` en décimas de segundo.

```bash
curl -s -X POST https://openrouter.ai/api/v1/systemone \
  -H "Authorization: Bearer $OPENROUTER_API_KEY" -H 'content-type: application/json' \
  -d '{"model":"typesafe/jev-1.13","state":"La empresa abre sede en Lisboa.",
       "questions":{"positiva":{"type":"noul","instructions":"¿Es una noticia positiva?",
       "criteria":{"true":"Buena noticia.","false":"No lo es."}}}}' | python3 -m json.tool
```

Respuesta real (0,32 s, 0,0000133 $):

```json
{ "answers": { "positiva": { "type": "noul", "noul": 0.95 } },
  "usage": { "input_tokens": 320, "output_tokens": 21, "cost": 1.3272e-05 } }
```

`typesafe/jev-1.14` responde igual (0,45 s y el mismo coste). Tres tropiezos que ya están pisados:

- **`POST /api/alpha/decisions` con `typesafe/jev-router` da 400 «Model typesafe/jev-router does not
  exist».** El del catálogo no es el bueno: se usa `/api/v1/systemone`.
- **`chat/completions` con un modelo de decisiones da 400** con *«… is a decisions model and cannot be
  used with the chat/completions endpoint»*. No es un fallo de clave ni de permisos.
- En `GET /api/v1/models` estos modelos **no aparecen**: que no estén en el listado no significa que no
  existan. Se prueba con una llamada antes de descartarlos.

Un `noul` es una **probabilidad de 0 a 1**, no un booleano. Un `score` sin su `legend` guardada no
significa nada una semana después. Un `choice` trae `confidence`, que no es lo mismo que la probabilidad
máxima: si importa, se guardan las dos.

## Comprobar que funcionó

| Superficie | Qué se mira | Salida esperada |
|---|---|---|
| Texto | `usage.cost` y `choices[0].message.content` | coste > 0 y texto no vacío |
| Imagen (mirar) | `usage.prompt_tokens` | sube de forma visible respecto a una llamada sin imagen |
| Imagen (generar) | `data[0].b64_json` y `media_type` | base64 largo, `image/png` o el formato real |
| Voz | bytes y `content-type` | `audio/mpeg`, primer byte de un MP3 válido, tamaño > 0 |
| Transcripción | el campo de texto | texto legible, `usage` presente |
| Vídeo | estado del trabajo | `completed`, y el `/content` devuelve un MP4 que se abre |
| Decisiones | `answers` | una clave por pregunta enviada |

Y la comprobación que vale para todas: `grep -c 'sk-or-'` sobre el HTML publicado debe dar **0**, y en
la pestaña Network del navegador no puede haber ninguna llamada a `openrouter.ai`.

## Errores típicos

| Código o síntoma | Causa | Qué hacer |
|---|---|---|
| 401 | clave ausente o despliegue anterior a la variable | revisar la variable y **redesplegar** |
| 402 | sin saldo | avisar; no reintentar en bucle |
| 404 en `/api/v1/alpha/decisions` | ruta equivocada | usar `/api/alpha/decisions` |
| 404 en `/api/v1/images` | proyecto o ruta antigua | comprobar que la ruta existe hoy con `curl -o /dev/null -w '%{http_code}'` |
| 400 «model is a decisions model» | se llamó a chat/completions con un modelo de decisión | cambiar de endpoint |
| 200 con imagen ignorada | la imagen iba en un campo que no es `content` | ponerla como parte `image_url` del mensaje |
| Audio que no se reproduce | se intentó leer como JSON | la respuesta son bytes: `arrayBuffer()` |
| 429 | demasiadas peticiones | esperar; subir el intervalo del sondeo de vídeo |
| Todas las decisiones salen iguales | pregunta demasiado genérica | meter contexto en `state` y escribir la pregunta en la dirección que se quiere medir |

## Lo que NO se hace

- Poner la clave en el HTML, en el `.zip` o en una captura.
- Escribir un identificador, precio o modalidad de modelo de memoria (ni del knowledge cutoff): se lee del catálogo vivo, con su fecha.
- Usar el modelo grande para clasificar o etiquetar.
- Mandar un documento entero cuando solo hace falta el titular.
- Leer un `noul` como booleano, o guardar un `score` sin su `legend`.
- Dar por buena una superficie porque el código sea 200: se mira la respuesta.
- Presentar como cierto un precio, un límite o un modelo que no se ha comprobado en esta sesión.

---

# Anexo: Jev sobre imagen, proxy y coste (medido 8-dic-2026)

## 4. Jev sobre una imagen (decisión tipada, no prosa)

El contrato de `assets` **no está en la doc pública** y rechaza la forma que uno supone. Verificado a base
 de 400s:

```jsonc
POST https://openrouter.ai/api/v1/systemone      // model: "typesafe/jev-1.14"
{ "model": "typesafe/jev-1.14",
  "state": "El usuario manda una etiqueta en la imagen img_1 y pregunta qué es.",
  "questions": { "tipo": { "type": "choice", "instructions": "¿Qué muestra la imagen img_1?",
      "criteria": { "creatina": "bolsa de creatina en polvo", "otro": "ninguna de las anteriores" } } },
  "assets": { "img_1": { "data_base64": "<B64>", "format": "png" } } }
```

Las cuatro trampas, en el orden en que aparecen:

1. **`assets` es un RECORD `{id: {...}}`, no un array.** Un array da
   `400 expected record, received array`.
2. **El campo es `data_base64`, no `data`**, y `format` va aparte. `media_type` da `unrecognized_keys`.
3. **`format` solo acepta `png`, `jpg` o `jpeg`** (enum). Un `image/png` ahí da `invalid_value`.
4. **El id del asset tiene que aparecer en `state`, en las `instructions` o en las `criteria`.** Si no,
   `400 Asset "img_1" is not referenced in state, instructions, or criteria`. Escríbelo en el texto
   («mira img_1»); adjuntarlo no basta.

Medido con eso resuelto: **200**, `model: typesafe/jev-1.14-20261014`, 0,36-0,49 s, **3.602 tokens de
entrada**, $0,00015 por decisión, `confidence: 1` y `noul: 0.99` sobre una etiqueta legible. La cabecera
`TypeSafe-Danger-Zone-Images: true` **no hizo falta** (200 con y sin ella).

**Para qué sirve Jev aquí y para qué no**: vale para una etiqueta cerrada sobre la imagen (¿qué producto
 es? ¿coincide con lo que dice el usuario? ¿la foto es legible?), tipado y barato. **No** sirve para
describir ni razonar sobre la imagen: eso es generación (modo de fallo nº 9 de la skill jev-decision-model).

## 5. La clave nunca va al cliente

Un navegador con `sk-or-` en el bundle es una clave pública. La forma corta que funciona: una función
serverless que **relee** la petición y reenvía con su propia clave.

- Guarda `OPENROUTER_API_KEY` en el entorno del despliegue, jamás en el repo ni en el JS del cliente.
- Pon una **segunda clave de aplicación** que el cliente mande en una cabecera y la función compare. Sin
  ella, la URL es un grifo abierto de saldo ajeno a ti.
- Reenvía **solo** lo que el modelo necesita (`messages`, `model`, `tools`): un proxy que pasa el body
  entero deja al cliente elegir modelo, temperatura y hasta el system prompt.
- Devuelve `usage` al cliente si quieres mostrar coste; llega calculado (`usage.cost`).

### Desplegar el proxy y probarlo sin desplegar

- **En Vercel, `api/chat.js` + `api/dossier.js` en un proyecto estático funcionan sin build**: se suben como
  ficheros más del deployment y se convierten en Serverless Functions. Un `vercel.json` con
  `{"functions": {"api/chat.js": {"maxDuration": 60}}}` es **obligatorio con streaming**: el límite por
  defecto corta la respuesta a mitad y el cliente ve un SSE truncado sin error.
- **Las variables de entorno se dan de alta por API**, no con la CLI (bloqueada en este arnés):
  `POST /v10/projects/<nombre>/env` con `{key, value, type:"encrypted", target:["production"]}`; si ya existe
  devuelve conflicto y hay que listar (`GET /v9/projects/<nombre>/env`), buscar el `id` de esa clave y hacer
  `PATCH /v9/projects/<nombre>/env/<id>`. **Las env no aplican al deployment anterior**: hay que redesplegar.
- **Verificación mínima tras desplegar, en este orden**: `GET /api/chat` → 200 con el modelo y el dossier
  cargado (prueba que el runtime arrancó y que las env llegaron); `POST` con una clave de aplicación falsa →
  **401** (prueba que la puerta no está abierta); `POST` real → `text/event-stream` con decenas de eventos y
  `usage.cost`. Un 200 en la web con la función en 500 no se nota mirando la página.
- **Prueba local antes de gastar un deployment**: un `http.createServer` que sirve los estáticos del proyecto y
  pasa `/api/chat` al handler con un shim de `req`/`res` (`status`, `setHeader`, `flushHeaders`, `write`,
  `json`, `end`) y las claves leídas de `~/.hermes/.env`. Plantilla lista: `templates/serve-local-function.js`.
  Depurar el streaming contra este arnés cuesta segundos; contra producción, un deploy por intento.
- **Prueba de UI con Playwright**: la clave de aplicación se mete una vez en `localStorage`; al cambiar de
  pestaña hay que **volver a comprobar** si existe, o el campo de clave sigue visible en una sesión ya
  autenticada y parece que no se guardó.

## 6. Coste: haz la cuenta antes de prometer «contexto enorme»

- Entrada barata, **salida cara**: en `deepseek-v4.1-flash-1214` la entrada es $0,034/Mtok y la salida
  $0,46/Mtok (13,5x; leído del catálogo el 22-dic-2026). Un dossier de 15k tokens cuesta $0,0005; una respuesta de 1k tokens, $0,0011.
- **Repetir el dossier en cada turno es barato pero no gratis**: deja el contexto **estable al principio**
  del array de mensajes para que la caché de prefijo (`cached_tokens`) lo coja.
- 300k tokens por turno multiplican por 20 el coste de 15k y **no mejoran** la respuesta si el material es
  el mismo: se paga lo que se envía, no lo que se sabe.
- Mira `usage.cost` en cada respuesta real, no una estimación.

## 7. Chat de dominio propio (dossier + Jev como herramienta)

Cuando el producto es un asistente que responde sobre un corpus cerrado y el usuario lo abre desde el móvil,
las cuatro decisiones que lo hacen funcionar son: **un único fichero de contexto** que exporta el system
prompt (con bloques temáticos y uno de «respuestas ya decididas»), **datos vivos al final** (fecha/hora real
y estado del día), **proxy serverless con doble clave** (proveedor + aplicación) y **Jev solo como
herramienta para decisiones dudosas**, con timeout y degradación silenciosa. Receta completa, código de las
dos pasadas + SSE, redimensionado de imagen en cliente y la verificación mínima: **`references/chat-con-dossier.md`**.

Dos números que evitan una discusión de tamaño: un dossier de 17 bloques son ~6,6k tokens ($0,0003 de
entrada por turno) y un contexto 20x mayor no mejora la respuesta si el material es el mismo.

## Checklist

- [ ] Modalidad confirmada en `/api/v1/models` (no supuesta por el nombre del modelo).
- [ ] Imagen redimensionada y mime coherente con los bytes.
- [ ] Probado con una imagen de dato comprobable, no con «¿la ves?».
- [ ] Tool calling: `arguments` parseado como JSON.
- [ ] Jev: `assets` record con `data_base64` + `format`, e id citado en el state.
- [ ] Clave solo en el servidor y segunda clave para el cliente.
- [ ] `usage.cost` mirado en la última respuesta real.
