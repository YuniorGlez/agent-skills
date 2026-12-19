# Pipeline de audio y turnos en el cliente

Cómo capturar, reproducir, interrumpir y medir en el navegador. La regla que gobierna todo:
**separa la lógica pura (testeable) de la integración (verificable en navegador)**. El
protocolo, el PCM, el remuestreo y las métricas son funciones puras; el `AudioContext`, el
`WebSocket` y los permisos son integración.

---

## 1. Captura con AudioWorklet

**Nunca `ScriptProcessorNode`.** Está deprecado, va en el hilo principal y es fuente conocida de
bugs de audio (el modo antiguo del prototipo arrastraba uno).

Puntos que hay que acertar:

1. **Carga el worklet desde un Blob URL**, no desde un fichero en `public/`. Así no dependes de
   la configuración del bundler (los bundlers modernos no transforman worklets) ni de rutas.
2. **Copia el bloque.** El navegador reutiliza el mismo buffer de 128 frames en cada callback;
   si no copias, el audio se corrompe.
3. **Agrupa en chunks de 20–100 ms** dentro del worklet (objetivo: ~50 ms).
4. **Lee `AudioContext.sampleRate` real.** Pedir 16 kHz no garantiza 16 kHz: en la verificación
   real el dispositivo entregaba **48 kHz**. El worklet **no** remuestrea: entrega a la
   frecuencia del dispositivo y remuestrea el código puro.
5. **Mantén vivo el grafo sin realimentar:** conecta el worklet a `destination` a través de un
   `GainNode` con ganancia `0`.

```ts
// Esqueleto del processor (cargado como Blob URL).
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.pending = []; this.frames = 0;
    this.target = Math.max(128, Math.round((sampleRate * 50) / 1000)); // ~50 ms
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel?.length) return true;
    this.pending.push(channel.slice());          // copia: el buffer se reutiliza
    this.frames += channel.length;
    if (this.frames >= this.target) {
      const merged = new Float32Array(this.frames);
      let offset = 0;
      for (const chunk of this.pending) { merged.set(chunk, offset); offset += chunk.length; }
      this.pending = []; this.frames = 0;
      this.port.postMessage(merged, [merged.buffer]); // transferible
    }
    return true;
  }
}
registerProcessor("<nombre>", CaptureProcessor);
```

```ts
// Arranque
const context = new AudioContext({ latencyHint: "interactive" });
await context.audioWorklet.addModule(blobUrl);   // revoca el Blob URL en finally
const source = context.createMediaStreamSource(stream);
const node = new AudioWorkletNode(context, "<nombre>");
node.port.onmessage = (e) => onChunk(e.data, context.sampleRate); // frecuencia REAL
const silent = context.createGain(); silent.gain.value = 0;
source.connect(node); node.connect(silent); silent.connect(context.destination);
```

**Parada limpia:** anula `onmessage`, desconecta los nodos, cierra el `AudioContext` y para las
pistas del `MediaStream`. No dejar el micrófono vivo es parte del criterio de aceptación.

### Permisos y autoplay

```ts
const stream = await navigator.mediaDevices.getUserMedia({
  audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
});
```

- Arranca **siempre** desde un gesto del usuario (click). El `AudioContext` puede nacer
  suspendido: llama a `resume()` antes de dar la sesión por iniciada.
- Comprueba HTTPS y soporte de `getUserMedia` y da un error legible si faltan.

---

## 2. PCM y remuestreo (puro)

| Función | Contrato |
|---|---|
| `float32ToInt16` | `[-1, 1]` → PCM16 LE, con saturación |
| `int16BytesToFloat32` | PCM16 LE → `[-1, 1]` |
| `bytesToBase64` / `base64ToBytes` | Sin dependencias de DOM ni de Node |
| `rms` | Energía 0..1 de una ventana (base del VAD local) |

**Remuestreador lineal con estado.** El detalle que importa: `process()` se llama muchas veces
con chunks consecutivos y debe conservar la **posición fraccional** y la muestra de solape, o
aparecen clics en las juntas.

```ts
class LinearResampler {
  constructor(inputRate, outputRate) { /* ratio = inputRate / outputRate */ }
  get passthrough() { return this.inputRate === this.outputRate; }
  process(input: Float32Array): Float32Array { /* conserva buffer + position */ }
  reset(): void { /* buffer vacío, position 0 */ }
}
```

Testéalo: frecuencia igual (passthrough), 48k→16k, continuidad entre chunks consecutivos y
longitud de salida esperada. Un remuestreador mal hecho no se detecta escuchando: se detecta
con un test.

---

## 3. Reproducción y barge-in

Cola de `AudioBufferSourceNode` sobre un `AudioContext` pedido a la frecuencia de salida del
proveedor (si el navegador no lo respeta, remuestrea en JS).

```ts
const source = context.createBufferSource();
source.buffer = buffer;
source.connect(gain);
const startAt = Math.max(nextStartTime, context.currentTime);
source.start(startAt);
nextStartTime = startAt + buffer.duration;
active.add(source);
```

**El `flush()` de la interrupción es la pieza crítica.** Debe:

1. recorrer **todos** los nodos activos,
2. anular su `onended`,
3. `stop()` + `disconnect()`,
4. vaciar el set,
5. reanudar el reloj (`nextStartTime = context.currentTime`).

> Vaciar solo la cola de JavaScript deja sonar el audio **ya programado**. Es el fallo clásico:
> el log dice "interrumpido" y el altavoz sigue hablando.

### Trazabilidad

Lleva estadísticas acumuladas: `receivedBytes`, `queuedMs`, `playedMs`, `flushes`,
`droppedBuffers`. Son la evidencia de que el barge-in **cortó audio de verdad**, no solo de que
llegó el evento.

### Métrica de "primer audio audible"

No midas el primer byte recibido por el WebSocket: mide el primer **sample audible**. La cola
sabe cuándo va a sonar:

```ts
if (!audibleRunOpen) {
  audibleRunOpen = true;
  const delayMs = Math.max(0, (startAt - context.currentTime) * 1000);
  options.onFirstAudible?.(performance.now() + delayMs);
}
```

---

## 4. Normalizador de protocolo (puro)

Módulo sin red ni DOM, tolerante con la inconsistencia real de la API:

- lee claves en `camelCase` **y** `snake_case`;
- descarta heartbeats `{}` y mensajes sin información;
- acepta `Blob`/`ArrayBuffer`/`string` como entrada del socket;
- devuelve una **lista** de eventos (un mensaje puede traer audio + transcripción);
- trata `toolCall` sin `id` como cadena vacía pero nunca pierde el `name`;
- un `serverContent` vacío **no** es un error.

Testes que merecen existir: cada forma de mensaje de la tabla del protocolo, un mensaje con
varios eventos, un heartbeat, un JSON inválido y un `error` del servidor.

---

## 5. Coordinador de turnos (el hook)

Estado y ciclo de vida viven en **un solo sitio** (el componente de experiencia), para poder
garantizar que no hay dos capturas ni dos voces a la vez. El control de UI es **presentacional**.

Estados:

```
idle → connecting → listening ⇄ speaking
                 ↘ error → (reintentar por gesto) → connecting
```

Máquina de decisiones del turno:

1. **Turno de usuario nuevo** (llega una transcripción de entrada final): abre un
   `turnId` nuevo si el anterior ya se despachó, y acumula el texto.
2. **El modelo arranca a hablar** (primer audio o primera transcripción de salida): estado
   `speaking`, marca el inicio del turno de modelo y **despacha el prompt al pipeline de UI
   una sola vez**.
3. **Cierre de generación/turno:** cierra las métricas de duración y, como red de seguridad,
   despacha el prompt si aún no se hizo (el usuario habló pero el modelo no arrancó).
4. **`interrupted`:** `flush()` de reproducción, registra la latencia de interrupción, cierra
   la duración del turno del modelo como interrumpido, vuelve a `listening`. **No** despacha
   nada, **no** abre turno nuevo.
5. **`toolCall`:** ejecuta en servidor (paralelizable si hay varios) y responde por `id`.
6. **`goAway`:** no basta con loguearlo si las sesiones son largas.
7. **`error` / cierre anómalo:** estado de error visible, limpieza, botón reintentable. Un
   cierre con código normal (1000) durante una parada **no** es un error.

Refs frente a `state` para todo el estado de turno: el estado de React no está disponible dentro
de los callbacks del socket sin provocar renders ni perder valores entre eventos.

### Limpieza (una sola función)

Cierra el socket anulando **todos** sus handlers antes (`onopen`, `onmessage`, `onerror`,
`onclose`) para que un cierre programado no dispare la rama de error; para la captura; cierra la
reproducción; para las pistas del stream; resetea el remuestreador y el estado de turno.
Invocada desde `stop()`, desde el `catch` de arranque y desde el desmontaje del componente.

---

## 6. Métricas

Nombres y definiciones (que deben coincidir con las del informe, o las cifras no serán
comparables):

| Métrica | Desde → hasta |
|---|---|
| `ttfa` | fin de habla del usuario (VAD local) → primer sample **audible** |
| `turn-duration` | primer audio del turno del modelo → fin de su generación |
| `interruption-latency` | recepción de `interrupted` → reproducción muda (flush hecho) |
| `input-transcript` | fin de habla → despacho del prompt |
| `tool-call` | petición de tool → respuesta con datos |

**VAD local solo para medir, no para controlar.** El VAD del servidor decide los turnos; el
local (RMS con umbral + silencio sostenido ~400 ms) solo aporta el extremo honesto del TTFA.
Sin él, "fin de habla" es una suposición.

Dos avisos que evitan informes engañosos:

- `interruption-latency = 0 ms` es el vaciado **síncrono** del cliente. No es la latencia de
  barge-in percibida.
- La latencia percibida de barge-in se mide desde el **inicio de habla** del usuario hasta el
  silencio, y la decide el VAD del servidor más el viaje de ida y vuelta. Mide las dos y
  distínguelas.

Emite cada métrica con una **etiqueta estable** y en una línea parseable, p. ej.:

```
[<app>-live-metric] name=ttfa ms=728 source=local-vad
```

Así se extraen por consola en la verificación end-to-end sin instrumentar nada más.

---

## 7. Pitfalls del cliente

| Síntoma | Causa | Arreglo |
|---|---|---|
| Clics o zumbido en el audio | Worklet sin copiar el buffer / remuestreador sin estado | Copia y conserva la fase |
| Audio "metálico" o acelerado | Se asumió 16 kHz y el dispositivo da 48 kHz | Lee `AudioContext.sampleRate` |
| Sigue sonando tras interrumpir | Solo se vació la cola JS | Recorre y para los nodos activos |
| No suena en móvil | Autoplay | Gesto + `resume()` |
| El micro sigue activo tras parar | Falta parar pistas/nodos | Limpieza completa |
| El micro se pausa al hablar el modelo | Herencia del diseño half-duplex | Captura continua; el barge-in es del servidor |
| Se disparan dos consultas por turno | Despacho en dos caminos | `dispatchedRef` por turno |
| La UI muestra el turno anterior | Sin correlación | `turnId` + descarte por `consultedAt` |
| Un cierre normal se pinta como error | `onclose` sin filtrar código 1000 | Distingue parada de fallo |
| El estado de turno "se pierde" | Estaba en `useState` | Refs para el estado de turno |
