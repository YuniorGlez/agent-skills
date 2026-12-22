// Arnés local para probar una función serverless (api/<x>.js) sin `vercel dev`.
// Sirve los estáticos del proyecto y enruta /api/<x> al handler con un shim de req/res.
// Uso: node serve-local.js  →  http://127.0.0.1:8795/
// Las claves se leen del .env local (nunca se imprimen).
const http = require('http');
const fs = require('fs');
const path = require('path');

const FN = '/api/chat';        // ruta que se enruta al handler
const PORT = 8795;

for (const line of fs.readFileSync(path.join(process.env.HOME, '.hermes', '.env'), 'utf8').split('\n')) {
  const m = line.match(/^([A-Z0-9_]+)=(.*)$/);
  if (m && !process.env[m[1]]) process.env[m[1]] = m[2].trim().replace(/^["']|["']$/g, '');
}
process.env.PRIME_KEY = process.env.PRIME_KEY || 'test-local';

const handler = require('.' + FN + '.js');

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css',
  '.webmanifest': 'application/manifest+json', '.png': 'image/png', '.svg': 'image/svg+xml', '.json': 'application/json' };

const shim = (req, res) => ({
  statusCode: 200,
  status(c) { this.statusCode = c; return this; },
  setHeader(k, v) { res.setHeader(k, v); },
  flushHeaders() { res.flushHeaders && res.flushHeaders(); },
  write(chunk) { res.write(chunk); },
  json(obj) { res.writeHead(this.statusCode, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(obj)); },
  end() { res.end(); },
});

http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];
  if (url !== FN) {                                  // estáticos
    const full = path.join(__dirname, decodeURIComponent(url === '/' ? '/index.html' : url));
    if (fs.existsSync(full) && fs.statSync(full).isFile()) {
      res.writeHead(200, { 'Content-Type': MIME[path.extname(full)] || 'application/octet-stream' });
      return fs.createReadStream(full).pipe(res);
    }
    res.writeHead(404); return res.end('no encontrado');
  }
  let raw = '';
  req.on('data', (c) => { raw += c; });
  req.on('end', async () => {
    let body = {};
    try { body = raw ? JSON.parse(raw) : {}; } catch { body = {}; }
    try { await handler({ method: req.method, headers: req.headers, body }, shim(req, res)); }
    catch (e) {
      if (!res.writableEnded) { res.writeHead(500, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ error: String(e) })); }
    }
  });
}).listen(PORT, '127.0.0.1', () => console.log('arnés en http://127.0.0.1:' + PORT + FN));
