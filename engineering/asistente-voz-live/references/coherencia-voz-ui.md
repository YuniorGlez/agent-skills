# Coherencia voz ↔ interfaz: la ficha factual compartida

El problema que resuelve este documento es de producto, no de código:

> Un comercial de voz que **esquiva** la pregunta del precio es peor demo que un chatbot lento.
> Y un asistente que dice un precio distinto del que muestra la pantalla destruye la confianza
> en ambos canales.

Sin herramientas declaradas, el modelo **no consulta nada y se escabulle**: responde "lo mejor
es que te pases por aquí para ver el stock actual". [verificado: ocurrió exactamente así] Un
asistente de voz sin datos reales no es "WOW": es un chatbot con mejor latencia.

---

## 1. Por qué "compartir el repositorio" NO basta

Dos canales que consultan el **mismo repositorio** siguen pudiendo divergir: dos ejecuciones
independientes pueden usar **filtros distintos**, en **momentos distintos**, con **contextos
distintos**. El repositorio compartido evita *fuentes* distintas, no *consultas* distintas.

El mecanismo correcto es **una sola ejecución que produce un objeto factual del que beben los
dos canales**.

```
intervención del usuario
   │
   ├─ turnId = <id opaco, uno por intervención>
   │
   ├─ la voz pide una tool ──► servidor ejecuta UNA vez
   │                             ├─ construye la ficha factual del turno
   │                             ├─ guarda las filas en el prefetch por turnId
   │                             └─ devuelve { spokenSummary, vehicles, … } al modelo
   │
   └─ transcripción final ──► pipeline de UI con el MISMO turnId
                                └─ siembra el contexto con las filas del prefetch
                                   (no vuelve a consultar con otros filtros)
```

Resultado: mismo `spec`, mismos identificadores, mismo momento.

---

## 2. El contrato de la ficha factual

Módulo **puro y testeable**. Nada se improvisa ni se redondea al alza.

```ts
export type FactSheet = {
  turnId: string;
  consultedAt: string;          // ISO: permite descartar una respuesta tardía por obsoleta
  requests: QuerySpec[];        // filtros REALMENTE usados, normalizados y en orden
  items: CompactRow[];          // solo lo que devolvieron las tools (con tope)
  aggregates: GroupedRow[][];   // agregados (groupBy + measures) tal cual
  totalMatches: number;         // total ANTES del tope de filas
  truncated: boolean;           // "te enseño 20 de 43" ≠ "hay 20"
  finance?: {                   // supuestos explícitos, nunca inferidos
    itemId: string; entryEur: number; months: number; monthlyEur: number;
  };
  chartIds: string[];
  /**
   * Frase hablable derivada SOLO de los datos.
   * `null` ⇒ NO hay nada afirmable ⇒ la voz no pronuncia ningún dato comercial.
   */
  spokenSummary: string | null;
};
```

### 2.1 Reglas duras

1. `spokenSummary` se deriva **solo** de los datos; nunca se improvisa ni se redondea al alza.
2. **Si no hay consulta, no hay ficha y no se enuncia ningún dato comercial.** El puente breve
   ("lo estoy mirando, dame un segundo") es lo único permitido.
3. `consultedAt` viaja **siempre**, para poder descartar una respuesta tardía por obsoleta en
   vez de describir una búsqueda que el usuario ya abandonó.
4. `truncated` es visible: "te enseño 20 de 43" es una afirmación distinta de "hay 20".
5. Los huecos **no se rellenan a la ligera**: si falta un dato de financiación, no hay ficha de
   financiación.

### 2.2 Ejemplo de `spokenSummary`

```ts
function renderSpokenSummary({ items, totalMatches, finance }): string | null {
  const parts: string[] = [];
  if (items.length > 0) {
    parts.push(`Ahora mismo tengo ${totalMatches} ${totalMatches === 1 ? "coche" : "coches"} que encajan con lo que buscas.`);
    const cheapest = items.reduce((a, b) => (b.price < a.price ? b : a), items[0]!);
    parts.push(`El más barato es el ${cheapest.name}, ${formatEur(cheapest.price)} euros.`);
    if (totalMatches > items.length) parts.push(`Por voz te resumo los ${items.length} primeros.`);
  }
  if (finance) {
    parts.push(`Con ${formatEur(finance.entryEur)} euros de entrada y ${finance.months} meses, la cuota sale por ${formatEur(finance.monthlyEur)} euros al mes.`);
  }
  return parts.length > 0 ? parts.join(" ") : null;
}
```

Formatea los importes con la convención local **sin depender del ICU del runtime**: es una
frase que se pronuncia, y un separador de millares inesperado se oye mal.

---

## 3. Lo que se le devuelve al modelo

El payload que viaja de vuelta al modelo Live debe ser **pequeño y hablable**, no el volcado
de la base de datos:

```ts
type VoiceToolPayload = {
  ok: true;
  name: string;
  turnId: string;
  consultedAt: string;
  totalMatches: number;
  truncated: boolean;
  items: CompactRow[];          // ya recortados al tope
  chartIds: string[];
  spokenSummary: string | null; // lo ÚNICO afirmable
  result?: unknown;             // resultado íntegro SOLO si cabe en el presupuesto
  resultOmitted?: { reason: "demasiado_grande"; chars: number };
};
```

- Impón un **tope de caracteres** al resultado serializado (del orden de miles, no cientos de
  miles). Si se pasa, omítelo y deja constancia: `items` + `spokenSummary` ya llevan lo
  hablable, y el modelo no necesita el resto.
- En el **system instruction** fija la regla explícita:

  > Cuando recibas la respuesta de una función, SOLO puedes afirmar datos comerciales que
  > aparezcan en su campo `spokenSummary`. Si viene vacío o nulo, NO hay nada afirmable: haz
  > un puente breve y ofrece seguir, sin decir ningún modelo ni precio.

Un prompt sin esa regla, con datos disponibles, hace que el modelo "adivine" a partir del
payload crudo. La regla convierte la coherencia en un contrato, no en una esperanza.

---

## 4. Coordinación de turnos

Tres flujos avanzan a ritmos distintos: la sesión Live, la ejecución de tools y el pipeline de
UI (a menudo por streaming). Sin correlación explícita aparecen consultas duplicadas, pantallas
atrasadas y resultados aplicados al turno equivocado.

```
turnId  → se crea al detectar el turno de usuario
        → viaja a /api/voice/tool (ejecuta y guarda prefetch)
        → viaja a /api/<pipeline-UI> (recoge prefetch y pinta)
        → se renueva cuando empieza un turno de usuario NUEVO
```

Reglas:

1. **Un `turnId` por intervención.** Se genera en el cliente (opaco) y se envía a los dos
   endpoints.
2. **Una sola petición al pipeline de UI por intervención.** Se dispara cuando arranca la
   salida del modelo, **o** al cerrar el turno como red de seguridad, lo que ocurra antes, y
   nunca dos veces.
3. **Una interrupción NO dispara una consulta.** Corta el audio y nada más. Si el usuario
   vuelve a hablar, eso es un turno nuevo.
4. **Descarta por `consultedAt`.** Si llega una respuesta de un turno anterior, no la apliques.
5. **El `turnId` es una clave de optimización, no de autorización.** Quien reutilice otro
   `turnId` solo consigue sembrar las mismas filas que ya podría consultar por sí mismo. No
   debe dar acceso a nada nuevo, y el endpoint que escribe sí debe exigir el gate.

### 4.1 El almacén de prefetch (y su límite honesto)

```ts
// Almacén efímero en memoria de proceso, indexado por turnId.
save(turnId, stockResults)   // lo llama el endpoint de tools
read(turnId)                 // lo llama el pipeline de UI
```

- TTL corto (del orden de un par de minutos) y número máximo de entradas.
- **Límite honesto:** es memoria de proceso. En un despliegue con varias instancias
  serverless, la petición de UI puede caer en otra instancia y no encontrar la entrada. En ese
  caso el pipeline **sigue funcionando como antes** (consulta propia): se pierde la
  optimización, no la corrección. Escríbelo en el ADR en vez de prometer una coherencia que el
  despliegue no garantiza.
- Si necesitas coherencia fuerte entre instancias, el prefetch debe ir a un almacén compartido
  (o incluir las filas en la petición de UI), nunca a memoria de proceso.

### 4.2 La adaptación mínima en el pipeline de UI

El pipeline de UI acepta una siembra opcional de resultados ya consultados y los inyecta
**antes** de su bucle de tools, además de un bloque de contexto explícito:

```
Datos ya consultados en este turno (no vuelvas a llamar a la tool si responden
a la petición; usa SOLO estos ids): <bloque serializado con presupuesto de caracteres>
```

Con eso, el modelo de UI **reutiliza** las filas en vez de volver a consultar. El pipeline
conserva intactos su bucle, sus guards, sus reparaciones y sus evals: solo gana un punto de
entrada.

---

## 5. Cómo derivar la declaración de tools (una sola fuente)

La declaración que se fija en el token y la ejecución en servidor deben salir del **mismo
catálogo**, o divergirán. Patrón:

```ts
// 1. Un catálogo único con nombre, descripción y esquema (zod u otro).
// 2. El ejecutor real se construye con el repositorio real.
// 3. La DECLARACIÓN se deriva de la fábrica, con un repositorio stub:
//    solo se leen description e inputSchema; no se ejecuta ninguna tool.
const tools = createTools({ repository: {} as Repository, facts, turnContext: createTurnContext() });
// 4. z.toJSONSchema(...) → traducir al dialecto del proveedor → inyectar enums reales.
```

- Lista blanca explícita de nombres de tool: la declaración se genera **recorriendo esa lista**,
  no las claves del objeto.
- Cachea las declaraciones: son estáticas por proceso.
- Si añades una tool, aparece en la voz automáticamente y sigue pasando por la misma validación.

Ver `references/protocolo-live-gemini.md` §5 para la traducción de esquemas y los enums.

---

## 6. Errores de argumentos: recuperables, no fatales

Caso real medido: el modelo llamó a la tool con `transmission: "Automatic"`, que no existe en
el dominio (los valores son `Manual` / `Automático`).

- El pipeline de **texto** sobrevive porque su bucle reintenta.
- El de **voz** no tiene bucle: si el endpoint devuelve un error opaco, el modelo **se rinde y
  esquiva la pregunta**.

Solución: distingue en el endpoint entre

| Tipo | Status | Cuerpo | Efecto |
|---|---|---|---|
| **Argumentos** inválidos del llamante | `400` | `{ error: "<mensaje del dominio>", recoverable: true }` | El mensaje enumera los valores válidos y el modelo **se autocorrige** |
| Fallo del sistema | `502` | `{ error: "No se pudo consultar…" }` | El modelo ofrece una alternativa honesta |

Y **declara los valores válidos en el esquema del token** para que ni siquiera tenga que
fallar la primera vez. Defensa en dos capas: prevenir en la declaración, recuperar en el error.

---

## 7. Checklist de coherencia

- [ ] Una sola ejecución de tools por turno; el pipeline de UI reutiliza esas filas.
- [ ] `turnId` compartido entre el endpoint de tools y el de UI.
- [ ] Una sola petición de UI por intervención; interrupción no la dispara.
- [ ] `spokenSummary: string | null` y regla dura en el system instruction.
- [ ] `consultedAt`, `totalMatches`, `truncated` presentes y usados.
- [ ] Declaración de tools derivada del catálogo real, con enums reales.
- [ ] Errores de argumento recuperables y explícitos.
- [ ] Límite del prefetch documentado honestamente.
