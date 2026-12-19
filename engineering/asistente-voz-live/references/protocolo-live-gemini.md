# Protocolo Live: contrato de cable

Detalle ejecutable de la capa de transporte. Todo lo marcado **[verificado]** se comprobó
contra la API real; lo marcado **[vigente]** depende de la versión del proveedor y debes
revalidarlo.

> Los nombres de modelo y de endpoint cambian. El **patrón** no: token efímero en servidor,
> setup bloqueado en el token, endpoint específico para tokens, setup mínimo del cliente,
> audio crudo con remuestreo.

---

## 1. Piezas y responsabilidades

| Pieza | Dónde vive | Qué sabe | Qué NO debe saber |
|---|---|---|---|
| Mint del token | Servidor | API key, modelo, voz, system instruction, tools | — |
| Config pública | Módulo *client-safe* | Modelo, voz, tasas de audio, URL del WS, endpoint interno | Instrucciones, esquemas de tools |
| Cliente de sesión | Navegador | Token efímero, URL, PCM, eventos | API key, prompts, SQL |
| Endpoint de tools | Servidor | Repositorio real, esquemas, validación | — |

Regla práctica: si un módulo importa el dominio o el repositorio, **no** puede acabar en el
bundle de cliente. Fíjalo con un test que compruebe que el módulo de instrucciones no es
importable desde el cliente.

---

## 2. El token efímero

### 2.1 Acuñado (servidor → proveedor)

`POST /v1beta/auth_tokens` con la API key en cabecera (`x-goog-api-key`). Cuerpo:

```jsonc
{
  "uses": 1,                                  // un solo uso: limita reutilización, no gasto
  "expireTime": "<ISO, p. ej. +30 min>",
  "newSessionExpireTime": "<ISO, p. ej. +60 s>", // margen para INICIAR sesión
  "bidiGenerateContentSetup": {               // ← el setup BLOQUEADO
    "model": "models/<modelo-live>",
    "generationConfig": {
      "responseModalities": ["AUDIO"],
      "speechConfig": { "voiceConfig": { "prebuiltVoiceConfig": { "voiceName": "<voz>" } } }
    },
    "systemInstruction": { "parts": [{ "text": "<instrucciones>" }] },
    "tools": [{ "functionDeclarations": [ /* … */ ] }],
    "inputAudioTranscription": {},             // activa transcripción de entrada
    "outputAudioTranscription": {},            // activa transcripción de salida
    "realtimeInputConfig": {
      "automaticActivityDetection": {
        "startOfSpeechSensitivity": "START_SENSITIVITY_HIGH",
        "endOfSpeechSensitivity": "END_SENSITIVITY_HIGH",
        "prefixPaddingMs": 100,
        "silenceDurationMs": 700
      }
    }
  }
}
```

Notas **[verificado]**:

- `liveConnectConstraints` **no existía** en la versión de API probada (`400 Unknown name`).
  Lo que sí acepta (HTTP 200) es `bidiGenerateContentSetup` en el cuerpo del mint.
- El modelo, la voz, las modalidades, el system instruction y la lista de tools **fijados aquí
  tienen precedencia** sobre lo que envíe el cliente.
- `sessionResumption` y `contextWindowCompression` se aceptan dentro de ese setup.

### 2.2 Respuesta del mint

El proveedor devuelve al menos `name` (y habitualmente `expireTime`). Lo único que cruza al
navegador es:

```jsonc
{ "token": "auth_tokens/<id>", "url": "wss://…", "expireTime": "<ISO>" }
```

Nunca devuelvas la respuesta completa del proveedor: puede incluir más de lo que quieres
exponer. Construye un payload estricto.

### 2.3 Endpoint del WebSocket **[vigente]**

El endpoint **no** es el genérico. En la versión probada:

```
wss://<host>/ws/<api>.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token=<token.name>
```

- `access_token` lleva el **nombre completo** del token, con su prefijo (lo que devuelve el
  mint). El id pelado falla.
- Resultados observados con el endpoint genérico y/o el id pelado:
  `1008 unregistered callers`, `1007 API key not valid`.

---

## 3. Mensajes cliente → servidor

### 3.1 Setup (primero y único)

Obligatorio como **primer** mensaje. Un setup mínimo basta porque el resto está en el token.
Enviar `{}` devuelve `1007 setup must be the first message and only the first`.

```jsonc
{ "setup": { "model": "models/<modelo-live>", "generationConfig": { "responseModalities": ["AUDIO"] } } }
```

### 3.2 Audio

```jsonc
{ "realtimeInput": { "audio": { "data": "<base64 PCM16 LE mono>", "mimeType": "audio/pcm;rate=16000" } } }
```

- Chunks de 20–100 ms. No acumules ~1 s.
- Cierre explícito del stream (si gestionas el VAD a mano):
  `{ "realtimeInput": { "audioStreamEnd": true } }`

### 3.3 Respuesta a un tool call

```jsonc
{
  "toolResponse": {
    "functionResponses": [
      { "id": "<id del toolCall>", "name": "<tool>", "response": { /* … */ }, "scheduling": "WHEN_IDLE" }
    ]
  }
}
```

- **Correlaciona siempre por `id`.** Es lo que evita respuestas aplicadas al turno equivocado.
- `scheduling`: `WHEN_IDLE` para datos que deban hablarse, `SILENT` para sincronización muda,
  `INTERRUPT` solo si de verdad quieres pisar la locución (evítalo).
- Si la tool falla, **responde igualmente** (`{ ok: false, error }`): dejar el `toolCall` sin
  responder cuelga la sesión.

---

## 4. Mensajes servidor → cliente

Normaliza tolerando `camelCase` y `snake_case`, porque la API real mezcla ambos. Ignora los
heartbeats `{}`.

| Forma observada | Evento interno | Acción del cliente |
|---|---|---|
| `{setupComplete:{}}` | `setup-complete` | Marcar streaming activo; estado "escuchando" |
| `{serverContent:{modelTurn:{parts:[{inlineData:{data,mimeType}}]}}}` | `audio` | Encolar reproducción |
| `{serverContent:{outputTranscription:{text,languageCode}}}` | `output-transcript` | Acumular (evidencia de audio nativo) |
| `{serverContent:{inputTranscription:{text}}}` | `input-transcript` (final) | Acumular el turno del usuario |
| `{serverContent:{interimInputTranscription:{text}}}` | `input-transcript` (interino) | Mostrar, **no** consolidar |
| `{serverContent:{interrupted:true}}` | `interrupted` | **Flush real** de la reproducción |
| `{serverContent:{generationComplete:true}}` | `generation-complete` | Cerrar métricas de turno |
| `{serverContent:{turnComplete:true}}` | `turn-complete` | Cerrar turno; red de seguridad de despacho |
| `{toolCall:{functionCalls:[{id,name,args}]}}` | `tool-call` | Ejecutar en servidor y responder |
| `{toolCallCancellation:{ids:[…]}}` | `tool-call-cancellation` | Descartar resultados en vuelo |
| `{goAway:{timeLeft}}` | `go-away` | Preparar reconexión / avisar |
| `{sessionResumptionUpdate:{newHandle,resumable}}` | `session-resumption` | Guardar handle **en servidor** |
| `{usageMetadata:{…}}` | `usage` | Coste y consumo |
| `{error:{code,message}}` | `error` | Estado de error visible |
| `{}` | — | Ignorar |
| `{serverContent:{}}` | — | Ignorar (no es error) |

Detalles que importan:

- Un mismo mensaje puede traer **varios** eventos (audio + transcripción). Devuélvelos en
  orden determinista como lista, no como evento único.
- Las **transcripciones no llegan ordenadas** y un fragmento no es una frase cerrada.
- `interimInputTranscription` no debe disparar el pipeline de UI: solo el fragmento final.

---

## 5. Declaración de tools derivada del catálogo real

No reescribas los esquemas a mano: derívalos de la **misma fábrica** que los ejecuta, para que
no puedan divergir.

```
esquema de la tool (p. ej. zod)
   └─ z.toJSONSchema(schema, { io: "input", unrepresentable: "any" })
        └─ traducir a la forma que acepta el proveedor (subconjunto de OpenAPI 3.0)
             └─ inyectar valores válidos reales en los enums de filtros categóricos
```

Campos que se descartan a propósito al traducir JSON Schema → esquema del proveedor:

| Clave | Por qué se descarta |
|---|---|
| `$schema`, `title`, `additionalProperties` | No existen en el dialecto |
| `default` | Lo aplica el validador en servidor, no el modelo |
| `minLength`/`maxLength`/`minItems`/`maxItems`/`minimum`/`maximum`/`pattern` | Cotas que valida el servidor; el modelo solo necesita la forma |
| `prefixItems` (tuplas) | Se degrada a array + pista de aridad en la descripción |

**Inyecta los dominios enum reales.** Si un filtro declara `string` libre, el modelo inventará
traducciones (caso real medido: envió `"Automatic"` cuando la base de datos almacena
`"Automático"`, y la tool lo rechazó). Añade a la descripción del filtro la lista de valores
exactos admitidos, tomada de la misma fuente que valida la tool.

Declara `behavior: "NON_BLOCKING"` de forma explícita si tu versión lo admite: en modelos
recientes es el modo por defecto y conviene dejarlo escrito.

---

## 6. Ciclo de vida y reconexión

Límites **[vigente]**, observados en la versión probada: sesión de solo audio en torno a
15 min, conexión en torno a 10 min. Existe `goAway` como aviso previo.

**Hallazgo no obvio [verificado]:**

| Acción | Resultado |
|---|---|
| Reanudar pasando el handle en el setup del **cliente** | ✗ El contexto **no** se recupera |
| Reanudar pasando el handle en el setup del **token** | ✓ El contexto se recupera |
| Dos turnos en la misma conexión (control) | ✓ Recuerda (el método de prueba es válido) |

Consecuencia de diseño: **el cliente no puede reconectar por su cuenta.** Como el setup del
token tiene precedencia, un handle enviado desde el cliente se ignora. Cada reconexión exige
que el **servidor acuñe un token nuevo** con el handle dentro del setup.

Consecuencia práctica: si el asistente se usa en sesiones largas, diseña la máquina de estados
antes de la demo (estados explícitos, un solo punto de reconexión, sin duplicar turnos). Si las
sesiones son cortas, documenta el límite en lugar de fingir que no existe.

---

## 7. Audio

| Dirección | Formato |
|---|---|
| Entrada | PCM 16 bits little-endian, mono, 16 kHz (según declare el proveedor) |
| Salida | PCM 16 bits little-endian, mono, 24 kHz **[vigente]** |

- **Lee la frecuencia real del `AudioContext` de captura.** Pedir 16 kHz no garantiza 16 kHz:
  en la verificación real el dispositivo entregaba **48 kHz**. Remuestrea con estado.
- La reproducción también puede pedir 24 kHz; si el navegador no lo respeta, remuestrea en JS.
- **No bufferices ~1 s** antes de enviar: trocea en 20–100 ms.
- El VAD es automático. Silencios de 100–200 ms fragmentan el audio y degradan la calidad; el
  rango recomendado es 500–800 ms (700 ms funcionó bien en el prototipo).
- `interrupted` significa cancela y descarta: vacía la cola **y** el audio ya programado.

---

## 8. Esqueleto del mint (servidor)

```ts
export const runtime = "nodejs"; // el SDK/fetch server-side; nunca en el cliente

const GEMINI_API_KEY = process.env.GEMINI_API_KEY ?? ""; // donde tu proyecto guarde secretos
const MINT_ENDPOINT = "https://<host>/v1beta/auth_tokens";

export async function POST(req: Request) {
  if (!GEMINI_API_KEY) {
    return Response.json({ error: "Voz no configurada." }, { status: 503 });
  }
  // 1) gate: valida la cookie/token de acceso del proyecto
  if (!verifyGate(req)) return Response.json({ error: "Acceso protegido." }, { status: 401 });
  // 2) rate limit con la identidad del cliente
  if (!rateLimiter.consume(resolveClientKey(req)).allowed) {
    return Response.json({ error: "Demasiadas peticiones." }, { status: 429 });
  }
  // 3) mint
  const res = await fetch(MINT_ENDPOINT, {
    method: "POST",
    headers: { "Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY },
    body: JSON.stringify(buildMintBody()),
    cache: "no-store",
  });
  const mint = await res.json();
  if (!res.ok || !mint.name) {
    // loguea estado y mensaje del proveedor; NUNCA el token ni la key
    return Response.json({ error: "No se pudo crear el token de voz." }, { status: 502 });
  }
  // 4) payload estricto
  return Response.json(
    { token: mint.name, url: buildWebSocketUrl(mint.name), expireTime: mint.expireTime ?? null },
    { headers: { "Cache-Control": "no-store" } }
  );
}
```

Testea `buildMintBody()` como función pura: fija `now` inyectable y comprueba que el setup
lleva modelo, voz, modalidad, instrucciones y tools. Es donde vive la seguridad, así que debe
tener test propio.

---

## 9. Cómo comprobar el aislamiento del token (prueba negativa)

Sin esta prueba, el bloqueo del setup es una suposición. Ataca el token desde cuatro
direcciones y exige que **gane las cuatro**:

1. El cliente envía `responseModalities: ["TEXT"]` **y** un system instruction rival con un
   marcador distinguible.
2. El cliente pide otro modelo.
3. El cliente declara una tool extra que no está en el token.
4. Control: setup mínimo.

Criterios de éxito: sigue llegando **audio**, la respuesta lleva el marcador y la persona
**del token**, y ante la tool rival el modelo responde que la suya es la única disponible.

**Límite honesto que debes escribir en el ADR:** esto demuestra que un cliente modificado no
puede sobrescribir modelo, instrucciones, modalidades ni lista de tools. **No** demuestra que
el modelo no pueda *revelar* el texto del prompt en una respuesta generada; ningún diseño de
token evita eso. No afirmes lo contrario.
