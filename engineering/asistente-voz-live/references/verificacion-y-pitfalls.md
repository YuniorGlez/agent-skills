# Verificación con micrófono falso, criterios y pitfalls ampliados

Un micrófono humano no es automatizable. La técnica que hace medible un asistente de voz es el
**micrófono falso de Chromium alimentado por un WAV**.

---

## 1. El arnés

### 1.1 Material

1. **Un WAV en español** (o en el idioma del asistente) con turnos hablados reales, del orden de
   30–60 s, con pausas naturales entre frases. Genéralo con un TTS del proveedor.
2. **Chromium headless** con:

```
--use-fake-device-for-media-stream
--use-file-for-fake-audio-capture=<ruta-al-wav>
--autoplay-policy=no-user-gesture-required
```

3. **Servidor de desarrollo en marcha**, con el gate resuelto (cookie de acceso válida).

### 1.2 Qué se puede automatizar y medir

| Comprobación | Cómo |
|---|---|
| Llega la transcripción de entrada | Buscar los eventos `input-transcript` en consola |
| Llegan bytes de audio del modelo | Sumar `audioBytes` / contar muestras |
| El turno dispara el pipeline de UI | Contar peticiones al endpoint de UI y sus `200` |
| El TTFA real | Extraer las líneas `name=ttfa` y calcular p50/p95 |
| La interrupción corta audio | `droppedBuffers` en el flush + líneas `interruption-latency` |
| La frecuencia de captura es la real | Leer `captureSampleRate` |
| La UI pinta mientras la voz corre | Nº de turnos renderizados en la sesión |

### 1.3 Qué NO se puede automatizar

- La calidad subjetiva de la conversación (naturalidad, tono, si suena robótico).
- El eco acústico real con altavoces. **Pruébalo a mano con altavoces**, no solo con
  auriculares: es donde el barge-in se rompe.
- La experiencia en Safari iPhone real (aunque se pueda emular).

Escribe esta separación en el informe. "Verificado" sin decir **cómo** no vale.

### 1.4 Formato de evidencia

Guarda, por corrida, un JSON con: marca temporal, entorno, nº de turnos, bytes de audio,
transcripciones de entrada y salida, todas las métricas, y las peticiones al pipeline de UI con
su latencia y estado. Y **pega en el informe la salida real**, no un resumen.

Ejemplo de extracción:

```bash
# De los logs de consola del navegador
grep "<app>-live-metric" run.log | grep "name=ttfa"
grep "<app>-live-metric" run.log | grep "name=interruption-latency"
```

---

## 2. Trampas de medición (todas observadas)

| Trampa | Qué pasó | Cómo evitarla |
|---|---|---|
| **Ventana de observación corta** | Una corrida de 10 s mostró **0 turnos** y parecía un fallo; era la ventana, no el producto | Da tiempo suficiente y repite |
| **`interruption-latency = 0 ms`** | Es el flush síncrono del cliente, no el barge-in percibido | Mide también inicio-de-habla → silencio |
| **TTFA "desde el último byte"** | Da cifras halagadoras e irreales | Mide desde fin de habla (VAD local) → primer sample audible |
| **Frecuencia asumida** | Se pidió 16 kHz y el dispositivo daba 48 kHz | Registra la frecuencia real |
| **n pequeño** | 9 turnos dan un p50, no un percentil fiable | n ≥ 50 por entorno para decidir |
| **Mezclar conexión inicial con sesión estable** | La primera conexión infla la cola | Sepáralas en el informe |
| **Contar bytes del WS como "audio oído"** | Bytes recibidos ≠ audio audible | Mide en la cola de reproducción |

---

## 3. Criterios de aceptación (medibles)

Adáptalos al contrato de la entrevista. Los del prototipo de referencia:

1. **Funciona de verdad:** en navegador real, voz desde micrófono, respuesta con dato consultado
   y UI del mismo turno; incluida una búsqueda **sin resultados** y un cambio de entidad desde
   la pantalla.
2. **Latencia:** TTFA desde **fin de habla hasta primera reproducción audible**, en ≥ 50 turnos
   por entorno, separando conexión inicial de sesión estable → **p50 < 1,5 s, p95 < 2,5 s**.
   Informa aparte la latencia hasta la primera respuesta factual y hasta la UI lista: un puente
   breve **no** oculta esas esperas.
3. **Interrupción < 300 ms** desde el inicio de habla del usuario, con captura continua, probado
   **con altavoces**, midiendo por separado el silencio real.
4. **Coherencia voz/UI:** mismos identificadores, precios, filtros y supuestos en pruebas de
   seguimiento, interrupción y tools lentas. Ningún dato comercial se enuncia antes de obtenerse.
5. **Cero regresión:** tests, cobertura, typecheck y lint en verde; el modo texto intacto.
6. **Pruebas negativas** de gate, límites, validación de tools y aislamiento del token.
7. **Sesión larga:** atravesar los límites de conexión/contexto con recuperación verificada; un
   corte de red no duplica turnos.

Valores de referencia alcanzados en el prototipo (para calibrar expectativas, **no** como
promesa):

| Métrica | Resultado medido |
|---|---|
| TTFA (fin de habla → primer audio audible) | p50 ≈ **728 ms** (n=9: 623–1213 ms) |
| Interrupción (inicio de habla → silencio) | p50 **176 ms** (n=9: 136–192 ms) |
| Frecuencia de captura real | **48 kHz** (no 16 kHz) |
| Audio de salida en una conversación real | ~3,9 MB |
| UI durante la voz | 6 turnos en 77 s; 9 peticiones al pipeline, todas 200 en 2,4–2,7 s |

---

## 4. Separación pruebas puras / integración

Lo que se testea sin navegador (rápido, en CI):

- normalización de mensajes del protocolo (todas las formas, heartbeats, errores);
- PCM: conversiones, saturación, base64;
- remuestreador: passthrough, 48k→16k, continuidad entre chunks, longitud;
- métricas: `elapsedMs`, TTFA, interrupción, duración;
- construcción del cuerpo del mint (modelo, voz, modalidad, instrucciones, tools);
- aislamiento: el módulo de instrucciones **no** es importable desde el cliente;
- ficha factual: `spokenSummary` nulo sin datos, con datos, con truncado, con financiación;
- derivación de esquemas de tools y enums;
- validación de argumentos, lista blanca y clasificación de errores recuperables;
- coordinación de turnos: una sola petición por intervención, interrupción no dispara.

Lo que **solo** se verifica en navegador (integración):

- WebSocket real contra el proveedor;
- `AudioWorklet`, permisos, autoplay, eco;
- el audio suena y se corta de verdad;
- reconexión y sesión larga.

---

## 5. Pitfalls ampliados

### 5.1 Transporte y autenticación

| Síntoma | Causa | Arreglo |
|---|---|---|
| `1008 unregistered callers` | Endpoint genérico, no el *constrained* | Usa el endpoint específico de tokens efímeros |
| `1007 API key not valid` | Token sin prefijo, o usado como API key en REST | Pasa el nombre completo del token como `access_token` |
| `1007 setup must be the first message` | `{}` o setup tardío | Primer y único mensaje `setup` mínimo |
| El cliente ignora el system prompt | Setup del token tiene precedencia | No lo mandes desde el cliente |
| El cliente no puede reconectar | Handle enviado por el cliente | Re-acuña token con el handle en el setup |
| `400 Unknown name` al acuñar | Campo de restricciones inexistente en esa versión | Usa el setup completo en el cuerpo del mint |

### 5.2 Datos y coherencia

| Síntoma | Causa | Arreglo |
|---|---|---|
| La voz esquiva la pregunta de precio | Sin tools declaradas o sin datos | Declara tools y entrega datos reales |
| El modelo inventa valores de filtro | Enum declarado como string libre | Inyecta los valores exactos del dominio |
| La tool falla y el modelo se rinde | Error opaco (502) | Error de argumentos `400` con los valores válidos |
| "El más barato" no coincide con la UI | Dos ejecuciones independientes | Ficha factual + reutilización de filas |
| La pantalla muestra el turno anterior | Sin correlación | `turnId` + descarte por `consultedAt` |
| La voz promete algo no realizado | Sin verificación de salida | Capa de verificación en segundo plano (JEV) |
| Se enuncia un dato antes de tenerlo | Modelo "adivinando" del payload crudo | Regla dura sobre `spokenSummary` en el prompt |

### 5.3 Audio y producto

| Síntoma | Causa | Arreglo |
|---|---|---|
| Sigue sonando tras interrumpir | Solo se vació la cola JS | Vacía también los nodos programados |
| Clics / audio metálico | Frecuencia distinta de la asumida | Lee la real y remuestrea con estado |
| Audio fragmentado o cortado | `silenceDurationMs` demasiado bajo | 500–800 ms |
| No suena en móvil | Autoplay | Gesto + `resume()` |
| Micrófono o voz duplicados | Dos transportes activos | Un único transporte; el fallback desmonta el otro |
| La demo se corta a los ~10 min | Límite de conexión | Atiende `goAway`; reconexión desde servidor |
| "Funciona en mi portátil" y no en la demo | Nunca se probó con altavoces ni en la red real | Prueba con altavoces, en la red de la demo |

### 5.4 Coste y seguridad

| Riesgo | Mitigación |
|---|---|
| Gasto descontrolado | Expiración corta del token, `uses: 1`, rate limit en el mint, registro de consumo |
| Token filtrado antes de usarse | Expiración corta; documenta que `uses: 1` limita la reutilización, **no** el gasto |
| Cerrar el gate no cierra la sesión | Cierra la sesión desde el cliente además de invalidar el acceso |
| Key o token en logs | Loguea solo estado y mensaje del proveedor |
| Cuerpo de tool enorme | Tope de caracteres, `413` si excede |
| Tool desconocida o argumentos hostiles | Lista blanca + validación contra el esquema real, fallando en cerrado |

---

## 6. Qué dejar escrito al terminar

Un **ADR** con: contexto (por qué la cadena anterior estaba agotada), decisión, consecuencias,
y una sección de verificación que separe **medido** de **pendiente**.

Reglas del ADR, aprendidas a golpes:

- Lo **medido** lleva la salida pegada. Lo **pendiente** se declara como pendiente.
- Los límites conocidos (p. ej. `goAway` solo logueado, sin reconexión implementada) se
  **escriben**, no se omiten. Un ADR que solo cuenta lo que funcionó es publicidad, no ingeniería.
- La conclusión de aislamiento del token lleva su límite honesto (no prueba que el prompt no
  pueda revelarse).
- Las cifras y el método van juntos: un p50 sin definición de "fin de habla" no es una métrica.

Guarda también la **sonda reproducible** (el script con el WAV y las banderas de Chromium) para
que otro pueda repetir la medición en su entorno.
