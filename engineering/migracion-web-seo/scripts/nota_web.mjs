// Nota de isitagentready.com leída de su web (la API no la devuelve). Uso: node nota_web.mjs https://dominio
// Necesita Node 22.19 o posterior y Chrome o Chromium (CHROME_PATH si no lo encuentra). Envía el dominio al escáner.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';

const host = new URL(process.argv[2]).host;
const perfil = mkdtempSync(join(tmpdir(), 'nota-'));
const rutas = ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ...(process.env.PATH || '').split(delimiter).flatMap((d) => ['google-chrome', 'chromium', 'chromium-browser'].map((n) => join(d, n)))];
const ejecutable = process.env.CHROME_PATH || rutas.find((r) => existsSync(r));
if (!ejecutable) { console.error('No encuentro Chrome: define CHROME_PATH'); process.exit(1); }
const chrome = spawn(ejecutable,
  ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${perfil}`, `https://isitagentready.com/${host}`], { stdio: 'ignore' });
const espera = (ms) => new Promise((r) => setTimeout(r, ms));
let salida = 1;
try {
  const puerto = join(perfil, 'DevToolsActivePort');
  for (let i = 0; i < 60 && !existsSync(puerto); i++) await espera(500);
  const port = readFileSync(puerto, 'utf8').split('\n')[0];
  const pagina = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page');
  const ws = new WebSocket(pagina.webSocketDebuggerUrl);
  await new Promise((ok, mal) => { ws.onopen = ok; ws.onerror = mal; });
  const texto = () => new Promise((ok) => {
    ws.onmessage = (m) => ok(JSON.parse(m.data).result?.result?.value ?? '');
    ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression: 'document.body.innerText', returnByValue: true } }));
  });
  for (let i = 0; i < 90; i++) {
    await espera(2000);
    const m = (await texto()).match(/RESULTS FOR\s+\S+\s+(\d+)\s+LEVEL\s+(\d+)/i);
    if (m) { console.log(JSON.stringify({ nota: Number(m[1]), nivel: Number(m[2]) })); salida = 0; break; }
  }
  ws.close();
} finally {
  chrome.kill();
  await espera(1000);
  rmSync(perfil, { recursive: true, force: true, maxRetries: 5 });
}
process.exit(salida);
