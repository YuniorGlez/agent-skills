---
name: asistente-voz-live
description: "Construye asistentes web de voz en tiempo real. Úsala para Gemini Live, interrupciones, audio del navegador o coherencia voz/pantalla. No cubre TTS por lotes."
version: 1.0.0
author: Hermes + el operador
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [voz, gemini-live, websocket, audioworklet, barge-in, realtime, voz-ui]
---

# Asistentes de voz en tiempo real que mueven la interfaz y consultan datos

## Alcance y ejemplos de activación

Use when hay que construir un asistente de voz en tiempo real dentro de una app web: "quiero hablar con la web y que me conteste al instante", "asistente de voz con Gemini Live", "que se pueda interrumpir", "barge-in", "audio nativo en el navegador", "la voz tiene que consultar datos reales", "que la voz y la pantalla digan lo mismo", "la voz inventa precios", "voice agent en Next.js", "real-time voice assistant", "latencia por debajo de 1,5 s". Cubre el transporte verificado (token efímero acuñado en servidor + WebSocket directo al proveedor), captura y reproducción con AudioWorklet, interrupción nativa, la ficha factual compartida voz↔UI, dónde entran las capas de decisión tipo JEV y la verificación con micrófono falso. Es interactiva: entrevista al humano para fijar entorno, proveedor y dominio ANTES de escribir código. NO la uses para transcribir audio ni para un TTS de un solo turno (no hace falta un modelo Live para eso), ni para la UI generativa en sí (→ `json-render-genui`), ni para el contrato de JEV (→ `jev-decision-model`, `jev-in-ai-products`).

Resuelve: montar una voz que **conversa de verdad** (escucha mientras habla, se la puede
interrumpir, responde en menos de un segundo y medio) y que además **consulta datos reales**
y **mueve la pantalla**, sin que la voz y la interfaz se contradigan.

No resuelve: la UI generativa (→ `json-render-genui`), el contrato del modelo de decisión
(→ `jev-decision-model`, `jev-in-ai-products`), ni el despliegue (→ `deploy-to-vercel`).

Esta skill está pensada para ejecutarse **de forma interactiva**: primero se entrevista al
humano y se fija el contrato; después se escribe código. No empieces por el código.

### Cómo usarla

1. Lee §0 (la decisión) y confirma con el humano que este es el camino correcto.
2. Ejecuta la **entrevista de §1** y escribe el contrato de §1.3. Si faltan respuestas
   bloqueantes, **pregunta y espera**; no inventes proveedor, dominio ni variables.
3. Recorre §4 (orden de operaciones) de arriba abajo. Abre la referencia que toque en cada fase.
4. Antes de dar nada por bueno, pasa el checklist de §12.

Las referencias son **progresivas**: no las cargues todas de golpe. §7, §8 y §9 de este
documento bastan para diseñar; las referencias entran cuando vas a implementar esa fase.

---

## 0. La decisión que ahorra semanas

**No construyas `STT → LLM → TTS`.** Esa cadena es half-duplex por diseño y arrastra
latencia acumulada; se puede parchear durante meses sin arreglarla. El síntoma que la
delata: existen commits dedicados a "anti-eco", "pausa del micrófono mientras habla" y
"filtro de eco por texto". Cuando eso aparece, el camino está agotado.

Usa un **modelo Live de audio nativo**: audio→audio, VAD en servidor, interrupción nativa
y function calling asíncrono. Tabla de evidencia real (medida en el prototipo de referencia,
`gemini-3.8-live`, navegador headless con micrófono falso; desde dic-2026 el modelo vigente es
`gemini-live-1`, mismo transporte y mismo patrón):

| Métrica | Cadena STT→LLM→TTS | Audio nativo (Live) |
|---|---|---|
| Half-duplex | Sí: el micro se pausa al hablar el TTS | No: captura continua |
| Barge-in | Heurística (RMS + filtro de eco por texto) | Nativo: evento `interrupted` |
| Endpointing | Hasta ~1,2 s (semántico) | VAD servidor, `silenceDurationMs` configurable |
| TTFA (fin de habla → primer audio audible) | 2 llamadas LLM + tools antes de sonar | **p50 ≈ 728 ms** (n=9: 623–1213 ms) |
| Interrupción (inicio de habla → audio mudo) | No medible de forma fiable | **p50 176 ms** (n=9: 136–192 ms) |
| Voz | Lee la UI en alto (concatena props de componentes) | Conversa |

**Cuándo NO usar Live API:** transcripción de un audio ya grabado, un TTS de un solo turno,
accesibilidad por voz pero sin diálogo, o un asistente que puede permitirse 3–5 s por turno.
Para eso, STT + LLM + TTS (o el `SpeechRecognition` del navegador) es más simple y más barato.

**No le pidas al modelo Live que genere la interfaz.** Los modelos Live no soportan
structured outputs y el contrato de parches de UI ya se rompe con modelos de texto normales.
El pipeline de UI se conserva intacto; la voz **dispara** ese pipeline, no lo sustituye.

---

## 1. Fase 0 — Entrevista de entorno (obligatoria, interactiva)

Antes de escribir nada, pregunta al humano. Si tienes una herramienta de preguntas
estructuradas, úsala; si no, pregunta en bloque y espera respuesta. **No inventes las
respuestas.** Marca con `(default)` lo que puedes asumir si el humano dice "lo que veas".

### 1.1 Preguntas bloqueantes (sin esto no se empieza)

| # | Pregunta | Para qué se usa |
|---|---|---|
| B1 | ¿Dónde vive la app y **cómo se despliega**? (Next.js App Router en serverless / Node propio / otro) | Decide si el mint y las tools pueden vivir en el mismo proceso y si hay límite de tiempo por función |
| B2 | ¿Qué **proveedor de voz** y qué modelo? ¿Ya hay credencial? ¿Con qué **nombre de variable de entorno**? | Fija el transporte. Default: Gemini Live (`GEMINI_API_KEY`) |
| B3 | ¿De dónde salen los **datos** que la voz debe consultar? ¿Son de solo lectura? | Fija el repositorio de tools |
| B4 | ¿La **interfaz** ya existe (estática o generativa) o hay que construirla? | Si ya existe → la voz la dispara; si no → primero `json-render-genui` |
| B5 | ¿Cuál es el **ámbito** del asistente y qué tiene **prohibido** decir? | System instruction y guardarraíles |
| B6 | ¿Qué datos son **afirmables** por voz (precio, disponibilidad, plazos) y cuáles nunca? | Contrato de la ficha factual |
| B7 | ¿Hay **gate / autenticación** y **rate limit** ya en el proyecto? | Protección del mint y del endpoint de tools |
| B8 | ¿Hay un **modo texto** en producción que no se deba romper? | Criterio de cero regresión |
| B9 | ¿Tienes **navegador headless** (Playwright/Chromium) en el entorno? | Verificación automatizable con micrófono falso |
| B10 | ¿**Idioma(s)** y tono del asistente? ¿Nombre y persona? | Prompt de voz |

### 1.2 Preguntas de calidad (con default sensato)

| # | Pregunta | Default |
|---|---|---|
| C1 | ¿Objetivo de latencia? | `p50 < 1,5 s`, `p95 < 2,5 s` desde fin de habla a primer audio audible |
| C2 | ¿Objetivo de interrupción? | `< 300 ms` desde inicio de habla hasta silencio |
| C3 | ¿Presupuesto de voz? | Modelo Live de audio ≈ 0,02 $/min de conversación; valida tarifas vigentes |
| C4 | ¿Sesiones largas (> 10 min) o demos cortas? | Si son largas → plan de reconexión desde servidor |
| C5 | ¿Móvil? | Safari iPhone + Chromium escritorio; arranque siempre por gesto |
| C6 | ¿Quieres capas de decisión tipo JEV (guardarraíl/verificación)? | Sí, en `shadow` primero (0 ms añadidos) |

### 1.3 Salida de la entrevista: el contrato, escrito antes de codificar

Rellena esto y enséñalo al humano para que lo confirme. Es el documento que después evita
rehacer trabajo:

```
PROVEEDOR:        <proveedor> · <modelo>            · env: <NOMBRE_VAR>
TRANSPORTE:       navegador → proveedor directo con token efímero acuñado en servidor
DOMINIO:          <entidad> · fuente: <BD/API/fichero> · solo lectura: <sí/no>
AFIRMABLE:        <campos que la voz puede pronunciar>
PROHIBIDO:        <lo que nunca puede decir ni prometer>
UI:               <existente (disparada por voz) | a construir>
IDIOMA/TONO:      <idioma> · <persona> · <nombre del asistente>
LATENCIA:         p50 < 1,5 s · interrupción < 300 ms
PROTECCIÓN:       <gate> + rate limit en mint y en tools
MODO TEXTO:       <intacto / no aplica>
VERIFICACIÓN:     <Playwright con micrófono falso / manual>
```

Si el humano no responde a las bloqueantes, **detente y vuelve a preguntar**. Inventar
B2 o B3 produce código que no compila contra su proveedor real.

---

## 2. Arquitectura de referencia

Navegador → proveedor **directo**, autenticado con un token efímero que acuña el servidor.
No pongas un relay WebSocket: añade un salto de red y complejidad de despliegue sin
resolver nada (para serverless, además, complica el tiempo máximo de función).

```
Navegador                          Servidor                         Proveedor Live
─────────                          ────────                         ──────────────
gesto del usuario (click)
   │
   ├─ POST /api/voice/live-token ──► valida gate
   │                                 rate limit
   │                                 acuña token efímero
   │                                 └ setup BLOQUEADO:
   │                                   modelo + voz + modalidad audio
   │                                   + systemInstruction
   │                                   + declaración de tools
   │◄── { token, url, expireTime }           (la API key nunca sale)
   │
   ├─ WS <endpoint efímero>?access_token=<token> ──────────────────►
   │     primer mensaje `setup` mínimo (obligatorio)                 │
   │     realtimeInput.audio (PCM16 16 kHz, 20–100 ms)               │
   │◄── audio 24 kHz · transcripciones · interrupted · goAway ───────┤
   │◄── toolCall{ id, name, args } ──────────────────────────────────┤
   ├─ POST /api/voice/tool ──► valida args contra el esquema REAL
   │                           ejecuta la tool REAL (solo lectura)
   │                           construye la ficha factual del turno
   │◄── { spokenSummary, vehicles, totalMatches, ... } ──────────────┤
   ├─ toolResponse{ id, response, scheduling: WHEN_IDLE } ──────────►
   │
   └─ transcripción final del usuario ─► POST /api/<tu pipeline UI>
                                          └► la pantalla se construye
                                             reutilizando el MISMO turnId
```

**Un solo `turnId` por intervención del usuario** viaja a las tools y al pipeline de UI.
Eso es lo que impide que la voz y la pantalla hablen de cosas distintas.

---

## 3. Las cinco invariantes duras

1. **La credencial no viaja.** El cliente recibe un token efímero de un solo uso; la API key
   vive solo en el servidor. El token no se guarda en `localStorage`, ni en la URL visible,
   ni en logs.
2. **La voz no afirma lo que no está en los datos.** Existe una frase garantizada por turno
   (`spokenSummary`) derivada **solo** de resultados reales. Si viene vacía o `null`, la voz
   hace un puente breve y **no pronuncia ningún dato comercial**. Nunca redondea al alza.
3. **Voz y UI beben del mismo turno.** Una sola ejecución de tools produce la ficha factual;
   el pipeline de UI recibe ese `turnId` y reutiliza las filas en vez de volver a consultar.
   Compartir repositorio evita *fuentes* distintas, no *filtros, momentos o contextos*
   distintos.
4. **La interrupción corta el audio de verdad.** `interrupted` vacía la cola **y** los nodos
   ya programados en el `AudioContext`. Vaciar solo la cola de JavaScript deja sonar audio viejo.
5. **Modo texto intacto.** La voz es una entrada más. Si la sesión de voz falla, se muestra un
   error visible, se liberan micrófono/nodos/socket y el usuario puede reintentar por gesto.

---

## 4. Orden de operaciones

No cambies el orden: las fases 1–3 son las que descubren los problemas caros.

1. **Sonda end-to-end mínima.** Token acuñado + WS + AudioWorklet + un turno real, sin pulir
   nada. Con marcas de tiempo. Escritorio primero.
2. **Prueba negativa del token.** Comprueba que un cliente modificado **no** puede
   sobrescribir modelo, instrucciones ni tools (ver §7).
3. **Normalizador de protocolo + coordinación de turnos.** `sessionId`/`turnId`, acumulación
   de transcripciones, **una sola** petición de UI por intervención del usuario, descarte de
   resultados obsoletos por `consultedAt`.
4. **Tools reales en servidor** con lista blanca, validación de esquema y errores recuperables.
5. **Ficha factual compartida** voz↔UI, con `prefetch` por `turnId`.
6. **Audio y ciclo de vida:** arranque por gesto, permisos, HTTPS, frecuencia **real** del
   dispositivo (remuestrear), vaciado del worklet al interrumpir, liberación de recursos.
7. **Seguridad y límites:** mint y tools tras el gate, rate limit, validación de tamaños,
   concurrencia y duración; credenciales fuera de logs.
8. **Sesión larga y reconexión** (re-acuñar token desde servidor con el handle de resumption).
9. **Fallback:** texto como recuperación inmediata. Nunca dos micrófonos ni dos voces activas.
10. **Endurecer:** separar lógica pura (testeable) de integración (verificada en navegador) y
    escribir el ADR con lo medido, no con lo prometido.

---

## 5. Configuración: qué pedirle al entorno

Pide al humano que **rellene estas variables donde su proyecto ya guarda secretos** (no las
escribas tú, no las imprimas, no las commitees). Nombres sugeridos; adapta a su convención.

| Variable | Ámbito | Obligatoria | Para qué |
|---|---|---|---|
| `GEMINI_API_KEY` (o la de su proveedor) | servidor | sí | Acuñar el token efímero del modo voz |
| `NEXT_PUBLIC_<APP>_VOICE_LIVE` | cliente | no | Montar o no la entrada de voz (default: montada) |
| `<APP>_RATE_LIMIT_PER_MINUTE` | servidor | no | Límite del mint y de las tools |
| `<APP>_VOICE_TOOL_RATE_LIMIT_PER_MINUTE` | servidor | no | Límite específico de ejecución de tools |
| `AI_GATEWAY_API_KEY` | servidor | no | Habilita las capas JEV; sin ella, el producto funciona igual |
| `<APP>_JEV_MODE` | servidor | no | `off` \| `shadow` \| `enforce` |
| `<APP>_JEV_VERIFY` | servidor | no | Verificación de salida en segundo plano |

Reglas de configuración:

- Las **tasas de audio, el modelo y la voz** son constantes públicas (pueden vivir en un
  módulo *client-safe*); el **system instruction y las tools** viven solo en servidor.
- Verifica esa separación con un test: el módulo de instrucciones no debe ser importable
  desde el bundle de cliente (importa el dominio y el repositorio).
- Un valor ausente debe producir un **error legible y accionable** en el endpoint
  (`503` con "voz no configurada"), no una caída silenciosa.

---

## 6. Los tres módulos que no puedes omitir

### 6.1 Servidor: mint + tools

- El mint acuña el token con el **setup bloqueado**: modelo, voz, modalidad de audio,
  transcripciones, system instruction y declaración de tools. El cliente **no** recibe nada
  de eso (ver `references/protocolo-live-gemini.md`).
- El endpoint de tools valida los argumentos contra el **esquema real** de la tool y ejecuta
  sobre el **mismo repositorio** que usa la interfaz. Lista blanca explícita de nombres.
- Un error de **argumentos** (p. ej. un valor de filtro que no existe) devuelve **400 con el
  mensaje del dominio**, que enumera los valores válidos: así el modelo se autocorrige en vez
  de rendirse y esquivar la pregunta. Es un caso real y medido, no una hipótesis.

### 6.2 Cliente: protocolo, audio y turnos

- **Normalizador puro** de los mensajes del servidor: acepta `camelCase` y `snake_case`,
  descarta heartbeats `{}`, tolera transcripciones desordenadas. Sin red ni DOM → testeable.
- **Captura con AudioWorklet** (nunca `ScriptProcessorNode`), leyendo la frecuencia **real**
  del `AudioContext` y remuestreando a la frecuencia que exige el proveedor.
- **Reproducción con cola** y `flush()` real para la interrupción.
- **Coordinador de turnos** que decide cuándo se dispara el pipeline de UI: al arrancar la
  salida del modelo o al cerrar el turno, **una vez por intervención**. Una interrupción no
  dispara consultas por sí sola.
- Ver `references/pipeline-audio-cliente.md`.

### 6.3 Compartido: la ficha factual

- Se construye en servidor por turno a partir de resultados reales.
- `spokenSummary` es `string | null`; `null` significa **nada afirmable**.
- Lleva `consultedAt`, `totalMatches` y `truncated`, para poder decir "te enseño 20 de 43"
  en vez de "hay 20", y para descartar respuestas obsoletas.
- Ver `references/coherencia-voz-ui.md`.

---

## 7. El protocolo Live: lo que cuesta días descubrir

Resumen; el detalle ejecutable está en `references/protocolo-live-gemini.md`.

1. **El endpoint efímero es específico.** El genérico rechaza el token efímero
   (`1008 unregistered callers` / `1007 API key not valid`). Hay que usar la variante
   *constrained* y pasar el **nombre completo** del token, con su prefijo, como
   `access_token`. [verificado contra la API real]
2. **Fija el setup dentro del token.** El campo de restricciones documentado puede no existir
   en tu versión de API (`400 Unknown name`); lo que funciona es incluir el setup completo en
   el cuerpo del mint. Modelo, voz, instrucciones y tools quedan **bloqueados en el token**.
3. **Demuéstralo con una prueba negativa.** Ataca el setup desde cuatro direcciones: cliente
   enviando modalidad de texto + system prompt rival, otro modelo, una tool extra, y un
   control mínimo. El token debe ganar las cuatro. [verificado: así fue]
   *Límite honesto:* esto no demuestra que el modelo no pueda **revelar** el texto del prompt
   en una respuesta generada; ningún diseño de token lo evita. No lo afirmes.
4. **El primer mensaje `setup` del cliente es obligatorio** (y debe ser el único). Enviar `{}`
   da `1007 setup must be the first message and only the first`. Un setup mínimo basta.
5. **La reconexión va por el servidor.** Un handle de reanudación enviado por el **cliente**
   se ignora; el mismo handle dentro del **setup del token** sí recupera contexto. El
   navegador no puede reconectar solo: cada reconexión re-acuña token. [verificado]
6. **Barge-in nativo:** `interrupted: true` significa cancela y descarta. El cliente debe
   vaciar también el audio **ya programado**. [medido: p50 176 ms]
7. **Audio:** entrada PCM16 LE mono a la frecuencia que declare el proveedor (típicamente
   16 kHz), en trozos de 20–100 ms; salida típicamente a 24 kHz. No bufferices ~1 s.
8. **El VAD es automático.** Silencios muy bajos (100–200 ms) fragmentan el audio y degradan
   la calidad; el rango recomendado es 500–800 ms.
9. **Las transcripciones no llegan ordenadas** y un fragmento no equivale a frase cerrada:
   acumula.
10. **Límites reales:** sesión de solo audio en torno a 15 min y conexión en torno a 10 min.
    Existe un aviso previo (`goAway`) que **no** puedes limitarte a loguear si la demo es larga.
11. **Function calling asíncrono** es el modo por defecto en los modelos Live recientes. Usa
    `scheduling` explícito: `WHEN_IDLE` para datos que deban hablarse, `SILENT` para
    sincronización muda; evita `INTERRUPT` (pisa la locución en curso).
12. **Declara los valores válidos en los enums de las tools.** Si el esquema expone un string
    libre, el modelo inventa traducciones (p. ej. `"Automatic"`) y la tool real las rechaza.
    Inyecta los valores exactos del dominio en la descripción del filtro.

> **Los nombres de modelo, límites y precios caducan.** Antes de fijarlos, consulta la
> documentación vigente del proveedor (ver §12) y verifica con una sesión real. Lo que **no**
> caduca es el patrón: token efímero en servidor, setup bloqueado, endpoint correcto, audio
> crudo con remuestreo, interrupción que vacía lo programado.

---

## 8. Dónde entran las capas de decisión (JEV y similares)

JEV es un modelo de **evaluación** (respuestas tipadas: elección, puntuación, booleano), no
de lenguaje. En un asistente de voz se usa como capa **alrededor** del diálogo, nunca como
generador. Detalle del contrato en `jev-decision-model` y de la integración en
`jev-in-ai-products`; aquí, dónde encaja en la voz:

| Punto | Qué hace | Medido en el prototipo |
|---|---|---|
| **Pre-vuelo de entrada** | Decide si el turno merece el pipeline caro antes de gastarlo (fuera de ámbito, intento de manipulación, intención, quiere humano) | Turno bloqueado: **4,76 s → 0,56–0,80 s** con **cero** llamadas a modelo de lenguaje |
| **Modos** | `off` / `shadow` / `enforce`. En `shadow` corre en paralelo y no corta: **0 ms** añadidos, y mide la tasa real de bloqueos | Se empieza en `shadow` |
| **Verificación de salida** | Tres booleanas sobre el texto ya compuesto (¿contradice los datos?, ¿promete algo no hecho?, ¿inventa?) — solo lectura, en segundo plano | Corre en `after()`, sin latencia perceptible |
| **Atajo de cualificación** | Evita el LLM cuando el mensaje no aporta hechos | **Desactivado por defecto con datos**: 17,5 % de ahorro, pero regresión de producto real |
| **Sugerencias por selección** | Fan-out de booleanas sobre catálogo fijo en UNA llamada, en vez de generar texto | Coste ≈ 0,03 $/1.000 decisiones, p50 ≈ 320 ms |

Reglas aprendidas, no negociables:

- **Decide por probabilidad, nunca por `confidence`.** El adaptador puede devolver confianza
  solo en algunas formas de pregunta; un gate basado en confianza deja pasar todo en silencio
  (el primer diseño bloqueó **0 de 6** ataques).
- **Guardas anti-falso-positivo:** nunca bloquees si hay señal comercial real ni si el usuario
  pide contacto humano. Bloquear a un cliente legítimo es peor que atender de más.
- **Degradación silenciosa obligatoria:** sin credencial, con timeout o ante cualquier error,
  la capa devuelve `null` y el asistente funciona exactamente como antes.
- **Mide antes de activar.** El pre-vuelo añade 300–400 ms a los turnos que pasan; solo se
  compensa si la proporción de bloqueos lo justifica. Empezar en `shadow` es la forma honesta.

---

## 9. Seguridad, coste y límites honestos

- **El token efímero sigue siendo una credencial bearer.** Si se filtra *antes* del primer
  uso, otro cliente puede consumirlo. `uses: 1` limita la reutilización, **no el gasto**.
- **Cerrar el gate de la app no termina una sesión ya abierta** con el proveedor: la conexión
  vive en el navegador hasta que se cierra explícitamente.
- Expiración corta del token, sin persistirlo en el navegador, sin volcarlo en logs (loguea
  solo estado y mensaje del proveedor, nunca el token ni la key).
- Valida en el endpoint de tools: nombre en lista blanca, tamaño de cuerpo, esquema de
  argumentos, concurrencia y duración.
- **Coste:** el audio nativo se factura por minuto en cada dirección; la suma de tarifas por
  minuto **no** equivale al coste del minuto de conversación. El orden de magnitud observado
  fue ≈ 0,02 $/min (5 min ≈ 0,10–0,12 $). Verifica tarifas vigentes.
- **Eco con altavoces:** activa cancelación de eco del navegador, acota las colas y **prueba
  con altavoces**, no solo con auriculares.
- **Autoplay:** arranca siempre desde un gesto del usuario y reanuda el `AudioContext` si está
  suspendido. Es la causa número uno de "no suena en móvil".

---

## 10. Verificación: qué se mide y cómo

Un micrófono humano no es automatizable; usa el **micrófono falso de Chromium alimentado por
un WAV** en el idioma del asistente. Con eso se automatiza: que llega la transcripción de
entrada, que llegan bytes de audio del modelo, que el turno dispara el pipeline de UI, el TTFA
y la interrupción. La calidad subjetiva sigue necesitando una prueba humana.

Criterios de aceptación medibles (adáptalos al contrato de §1.3):

| # | Criterio | Umbral |
|---|---|---|
| 1 | Funciona en navegador real: voz, dato consultado y UI del mismo turno | incluida una búsqueda sin resultados |
| 2 | TTFA fin de habla → primer audio audible | `p50 < 1,5 s`, `p95 < 2,5 s`, n ≥ 50 por entorno |
| 3 | Interrupción inicio de habla → silencio, con captura continua | `< 300 ms`, probado con altavoces |
| 4 | Coherencia voz/UI: mismos ids, precios, filtros | seguimiento, interrupción y tools lentas |
| 5 | Cero regresión | tests + typecheck + lint en verde; modo texto intacto |
| 6 | Pruebas negativas de gate, límites, validación de tools y token | — |
| 7 | Sesión larga: atravesar límites sin duplicar turnos | — |

**Mide el TTFA bien:** *fin de habla* (VAD local) → *primer sample **audible***, no el primer
byte recibido por el WebSocket. Y no confundas `interruption-latency = 0 ms` (el vaciado
síncrono del cliente) con el barge-in percibido: son dos métricas distintas y la segunda es
la que importa. Detalle del arnés en `references/verificacion-y-pitfalls.md`.

---

## 11. Pitfalls que cuestan días (todos verificados)

| Síntoma | Causa | Arreglo |
|---|---|---|
| `1008 unregistered callers` al conectar | Endpoint genérico, no el *constrained* | Usa el endpoint específico de tokens efímeros |
| `1007 API key not valid` | Token sin su prefijo completo | Pasa el **nombre completo** del token |
| `1007 setup must be the first message` | Cliente envió `{}` o setup tardío | Primer y único mensaje `setup` mínimo |
| El cliente ignora tu system prompt | Setup del token tiene precedencia | Fija todo en el mint; no lo mandes desde el cliente |
| Reanudar no recupera contexto | Handle enviado por el cliente | Re-acuña token con el handle en el setup |
| Sigue sonando audio viejo tras interrumpir | Solo se vació la cola JS | Vacía también los nodos ya programados |
| Audio con clics o metálico | Frecuencia del dispositivo ≠ la asumida | Lee `AudioContext.sampleRate` y remuestrea |
| El modelo inventa valores de filtro | Enum declarado como string libre | Inyecta los valores exactos del dominio |
| El modelo esquiva la pregunta de precio | Tools no declaradas o sin datos | Declara tools en el token y entrega datos reales |
| "El más barato" no coincide con la UI | Dos ejecuciones independientes | Ficha factual por turno + reutilización de filas |
| Voz y pantalla se contradicen en el seguimiento | Sin correlación de turno | `turnId` compartido + `consultedAt` para descartar obsoletos |
| No suena en móvil | Autoplay bloqueado | Arranque por gesto + `resume()` |
| Se corta en una demo larga | Límite de conexión (~10 min) | Atiende `goAway`; reconexión desde servidor |
| Micrófono o voz duplicados | Dos transportes activos | Un único transporte; el fallback desmonta el otro |

---

## 12. Checklist antes de dar por terminado

- [ ] Contrato de §1.3 confirmado por el humano.
- [ ] La API key **no** aparece en ningún bundle de cliente, ni en logs, ni en almacenamiento.
- [ ] El cliente solo recibe `{ token, url, expireTime }`.
- [ ] Prueba negativa del token: 4 ataques, el token gana los 4.
- [ ] Primer mensaje `setup` mínimo enviado siempre.
- [ ] Frecuencia real del `AudioContext` leída y remuestreada; verificado en el log de métricas.
- [ ] `flush()` vacía cola **y** nodos programados; interrupción medida < 300 ms.
- [ ] Tools: lista blanca, esquema real, errores de argumento recuperables y explícitos.
- [ ] `spokenSummary` derivado solo de datos; `null` ⇒ la voz no afirma nada.
- [ ] Un solo `turnId` por intervención; la UI reutiliza las filas de la voz.
- [ ] Una sola petición de UI por intervención; una interrupción no la dispara.
- [ ] Gate + rate limit en mint y tools; token fuera de logs.
- [ ] Muerte limpia: error visible, botón reintentable, micro/nodos/socket liberados, texto intacto.
- [ ] `goAway` tratado (o documentado como límite conocido).
- [ ] Métricas de TTFA e interrupción registradas con etiqueta estable y extraíbles por consola.
- [ ] ADR escrito con lo **medido**, separando [medido] de [pendiente].
- [ ] Tests: lógica pura cubierta; integración (WS real, permisos, eco, reconexión) verificada
      en navegador.

---

## 13. References

- `references/protocolo-live-gemini.md` — contrato de cable: mint, endpoint, setup bloqueado,
  eventos de servidor, mensajes de cliente, formatos de audio.
- `references/coherencia-voz-ui.md` — ficha factual, `turnId`, prefetch, `spokenSummary` y
  cómo derivar la declaración de tools del catálogo real.
- `references/pipeline-audio-cliente.md` — AudioWorklet, reproducción, PCM, remuestreo con
  estado, barge-in y métricas.
- `references/verificacion-y-pitfalls.md` — arnés de micrófono falso, formatos de evidencia,
  criterios y pitfalls ampliados con su síntoma exacto.

Skills relacionadas: `json-render-genui` (la UI que la voz dispara), `jev-decision-model` y
`jev-in-ai-products` (capas de decisión), `agentes-next-vercel` (herramientas tipadas en
Next.js), `cerebras-fast-inference` (si además necesitas un LLM de texto ultrarrápido),
`next-dev-loop` (verificar el runtime de verdad, no solo que compile).

> Algunas de esas skills pueden vivir en el `.agents/skills` **del proyecto** en lugar de en la
> instalación global. Si no las encuentras, esta skill es autosuficiente: las referencias de
> arriba cubren el transporte, la coherencia voz↔UI, el audio y la verificación sin depender de
> ellas. Las capas de decisión (§8) son **opcionales**: un asistente de voz correcto funciona
> sin JEV; JEV lo hace más rápido y más seguro.

Documentación del proveedor a consultar antes de fijar modelo, límites y precios
(verifica siempre la vigente):

- Modelos y ficha del modelo Live: `https://ai.google.dev/gemini-api/docs/models`
- Live API y capacidades: `https://ai.google.dev/gemini-api/docs/live-api`
- Herramientas y gestión de sesión:
  `https://ai.google.dev/gemini-api/docs/live-api/tools` ·
  `https://ai.google.dev/gemini-api/docs/live-api/session-management`
- Tokens efímeros: `https://ai.google.dev/gemini-api/docs/live-api/ephemeral-tokens`
- Referencia del protocolo WebSocket: `https://ai.google.dev/api/live`
- Precios: `https://ai.google.dev/gemini-api/docs/pricing`
