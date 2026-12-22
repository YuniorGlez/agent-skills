# Chat propio con dossier de dominio (PWA + función serverless)

Receta para un asistente que responde sobre **un dominio cerrado** (un plan personal, un catálogo, un
producto) y que el usuario abre desde el móvil. Todo lo de aquí está medido en producción.

## 1. El contexto: un fichero, secciones, y una regla dura

- **Un único módulo exporta el system prompt** (`buildSystemPrompt({today, state})`) y es la *única* fuente
de verdad. Si el dato no está ahí, el asistente no lo afirma. Nada de instrucciones repartidas entre el
cliente y el servidor.
- **Un bloque por tema**, en este orden: identidad y datos medidos → productos con los datos de su etiqueta
→ rutina y horarios → alimentación → evidencia con cifras → conocimiento extendido → **respuestas ya
decididas** → seguridad → comportamiento → datos vivos.
- **«Respuestas ya decididas» es el bloque que más rendimiento da**: las preguntas que se repiten (las diez
o veinte de siempre) se resuelven ahí, por escrito, para que el modelo no improvise cada vez. El resto del
conocimiento es contexto; esto es política.
- **Datos vivos al final**: fecha y hora reales con su zona horaria, y el estado de ese día en la app (lo
que ya está marcado, últimos registros). Un asistente que no sabe qué hora es contesta «ya cerraste la
ventana» a las 07:00.
- **Reglas de comportamiento explícitas**: aterrizar en acción + hora; decir «no tengo ese dato» en vez de
inventar; derivar a un profesional en lo médico; una sola pregunta de vuelta y solo si sin ella la
respuesta sería incorrecta; lista de frases prohibidas (la arenga vacía, el «como modelo de lenguaje»).
- Tamaño medido de un dossier de este tipo: **23,7k caracteres ≈ 6,6k tokens, 17 bloques** → $0,0003 de
entrada por turno. Crece con *material nuevo*, no repitiendo el mismo en más palabras.

## 2. El endpoint: dos pasadas y SSE

Función serverless Node, CommonJS, sin dependencias (usa `fetch` nativo).

- **Dos claves**: la del proveedor solo en el entorno del despliegue; una **clave de aplicación** que el
cliente manda en una cabecera (`x-prime-key`) y la función compara antes de nada → `401` si no coincide.
- **`GET` de salud** (`{ok, model, jev}`): verifica el despliegue sin gastar un token. Es lo primero que se
prueba tras desplegar; si da 404, el problema es el despliegue de `api/`, no el código.
- **Reenvía solo** `model`, `messages`, `tools`, `temperature`. Un proxy que pasa el body entero deja al
cliente elegir modelo, temperatura y hasta el system prompt.
- **Paso 1 sin `stream` y con `tools`** → si hay `tool_calls`, ejecutar la herramienta y **paso 2 en
streaming** con el resultado ya en `messages`. Si no hay herramienta, el texto ya está completo: se emite
troceado. Ensamblar `tool_calls` a través de chunks de stream es trabajo inútil.
- **SSE**: `Content-Type: text/event-stream`, `Cache-Control: no-cache, no-transform`, `flushHeaders()`, un
`data: {...}\n\n` por evento y cierre con `{done:true, usage}`. Los errores van **por el stream**
(`{error:…}`) para que el cliente pueda mostrarlos en la burbuja.

## 3. Cliente

- `fetch` + `res.body.getReader()`: acumula en un buffer y **parte por `\n\n`**. Partir por `\n` corta los
eventos por la mitad y pierdes deltas.
- Pinta el delta en cuanto llega el primero y **quita ahí** el indicador de escritura (si esperas al final,
el usuario cree que no responde).
- Historial en `localStorage` (últimos ~24) e ítem aparte para la clave de aplicación.
- **Imagen: redimensiónala en el cliente** con canvas a 1.200 px y JPEG 0.82 antes de mandarla; sube el
base64 de MB a decenas de KB y el turno pasa de >10 s a ~3 s.
- Manda el **estado del día** como campo aparte del body (lo marcado, últimos registros): el servidor lo
inyecta como bloque vivo y las respuestas dejan de ser genéricas.

## 4. Jev como herramienta (`jev_decide`)

- Herramienta con dos parámetros (`situacion`, `pregunta`). En el system prompt di **cuándo** usarla
(decisiones binarias con riesgo o duda reales), no solo que existe: si no, no la llama.
- **Estado corto para Jev**: cinco líneas del perfil, no el dossier — su coste escala con el estado.
- Tres preguntas en una llamada: `noul` «¿conviene?», `score` de riesgo 0-4 **descrito con situaciones**, y
`choice` «¿el contexto alcanza?» (`suficiente`/`parcial`/`insuficiente`).
- **Timeout propio (~3,5 s) y degradación silenciosa**: si falla, el mensaje de la herramienta devuelve
`{error}` y el modelo sigue con el dossier diciendo que la evidencia es limitada. La capa de decisión nunca
es el camino crítico.
- **Devuelve las cifras al cliente y píntalas** (una etiqueta discreta bajo la respuesta: probabilidad,
riesgo, contexto). El usuario ve por qué el asistente dudó, y eso genera confianza.
- Coste medido: 0,3-0,5 s y $0,00002-$0,00015 por decisión; el turno con herramienta pasa de ~2 s a ~10-13 s
(segunda llamada al modelo). Merece la pena solo en preguntas de decisión.

## 5. Verificación que no se salta

1. `GET /api/chat` → 200 con el modelo esperado.
2. `POST` con clave mala → **401**; con la buena → respuesta.
3. Una **foto con un dato comprobable** (una cifra escrita) y contrastar que la lee. Preguntar «¿la ves?» no
prueba nada.
4. Playwright de la UI: meter la clave → lanzar una pregunta → comprobar que aparece la burbuja con texto;
repetir con una imagen adjunta y en modo oscuro.
5. Subir la versión de la caché del service worker en cada cambio de assets; el endpoint **nunca** se cachea.

## 6. Trampas de diseño que cuestan una revisión

- **Botones y burbujas rellenos**: blanco sobre coral `#E85D3A` = **3,47:1**, no pasa AA. Usa un token
`--fill` distinto del color de acento: `#CE4626` con blanco (4,64:1) en claro y `#FF9375` con tinta oscura
(7,54:1) en oscuro.
- **Una vista de chat a pantalla completa necesita fondo opaco propio**: sin él, la cabecera de la página se
transparenta detrás y parece texto encimado.
- **Re-comprueba la clave al entrar en la pestaña**, no solo al cargar la app: si no, el formulario sigue
pidiéndola después de guardarla y parece que no se guardó.
- **Un `state` que envías en cada turno debe ir acotado** (`slice(0,800)`); un cliente comprometido puede
inflar el prompt y el coste.
