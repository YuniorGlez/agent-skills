#!/usr/bin/env python3
"""Puerta de cierre: sale con 0 solo si hoy se ha medido 100 en todo.

Uso: python3 puerta.py https://dominio [--carpeta docs/seo-agentico]
Comprueba is-agentic (informe de menos de 24 h), isitagentready («All Checks», leído de su web) y, en cada URL
del sitemap: 200 sin redirección, title, description, canonical, un H1 y Lighthouse 100 en móvil y escritorio.
Si una pasada de Lighthouse no llega, hace otras dos y exige la mediana. Solo lectura; envía el dominio a los
dos escáneres. Tarda varios minutos por cada diez páginas. No tiene excepciones: aceptar una nota menor es
decisión de una persona y no convierte el FALLA en otra cosa.
"""
import argparse
import datetime
import html
import html.parser
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

UA = {"User-Agent": "seo-agentico-check/1.0"}
CATEGORIAS = ["performance", "accessibility", "best-practices", "seo"]


def descargar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.status, r.geturl(), r.read().decode("utf-8", "replace")


def urls_del_sitemap(url, vistos=None):
    vistos = set() if vistos is None else vistos
    vistos.add(url)
    _, _, xml = descargar(url)
    locs = [html.unescape(u.strip()) for u in re.findall(r"<loc>(.*?)</loc>", xml, re.S)]
    if "<sitemapindex" not in xml:
        return locs
    return [u for hijo in locs if hijo not in vistos for u in urls_del_sitemap(hijo, vistos)]


class Cabecera(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.en_head = self.en_title = False
        self.title, self.description, self.canonical, self.h1 = "", "", "", 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "head":
            self.en_head = True
        elif tag == "body":
            self.en_head = False
        elif tag == "h1":
            self.h1 += 1
        elif self.en_head and tag == "title":
            self.en_title = True
        elif self.en_head and tag == "meta" and (a.get("name") or "").lower() == "description":
            self.description = (a.get("content") or "").strip()
        elif self.en_head and tag == "link" and (a.get("rel") or "").lower() == "canonical":
            self.canonical = (a.get("href") or "").strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self.en_title = False
        elif tag == "head":
            self.en_head = False

    def handle_data(self, data):
        if self.en_title:
            self.title += data.strip()


def fallos_de_pagina(url, estado, final, cuerpo):
    if estado != 200 or final.rstrip("/") != url.rstrip("/"):
        return [f"responde {estado} en {final}"]
    c = Cabecera()
    c.feed(cuerpo)
    faltan = [n for n in ("title", "description", "canonical") if not getattr(c, n)]
    return [f"falta {n} en <head>" for n in faltan] + ([f"{c.h1} H1"] if c.h1 != 1 else [])


def lighthouse(url, modo):
    """Una pasada. Devuelve las notas y las comprobaciones de navegación agéntica que fallan."""
    with tempfile.TemporaryDirectory() as tmp:
        salida = os.path.join(tmp, "r.json")
        orden = ["npx", "-y", "lighthouse@13.9.1", url, "--output=json", f"--output-path={salida}", "--quiet",
                 "--only-categories=" + ",".join(CATEGORIAS + ["agentic-browsing"]), "--chrome-flags=--headless=new"]
        if modo == "escritorio":
            orden.append("--preset=desktop")
        try:
            subprocess.run(orden, capture_output=True, timeout=300)
            informe = json.loads(pathlib.Path(salida).read_text())
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return None
    notas = {n: round((informe["categories"][n]["score"] or 0) * 100) for n in CATEGORIAS}
    agentica = []
    for ref in informe["categories"]["agentic-browsing"]["auditRefs"]:
        a = informe["audits"][ref["id"]]
        if a.get("scoreDisplayMode") == "error" or (a.get("score") is not None and a["score"] < 0.9):
            agentica.append(ref["id"])
    if informe.get("runtimeError"):
        return None
    return {"notas": notas, "agentica": agentica}


def fallos_de_lighthouse(pasadas):
    if not pasadas or any(p is None for p in pasadas):
        return ["sin informe de Lighthouse"]
    fallos = [f"{n} {statistics.median(p['notas'][n] for p in pasadas):g}" for n in CATEGORIAS
              if statistics.median(p["notas"][n] for p in pasadas) < 100]
    agentica = sorted({a for p in pasadas for a in p["agentica"]
                       if sum(a in q["agentica"] for q in pasadas) * 2 > len(pasadas)})
    return fallos + [f"navegación agéntica: {a}" for a in agentica]


def medir_lighthouse(url, modo):
    pasadas = [lighthouse(url, modo)]
    if fallos_de_lighthouse(pasadas):
        pasadas += [lighthouse(url, modo), lighthouse(url, modo)]
    return pasadas


def fallos_de_escaneres(agentic, ready, ahora):
    fallos = []
    if agentic.get("score") != 100:
        fallos.append(f"is-agentic: {agentic.get('score', agentic.get('error'))}")
    else:
        fecha = datetime.datetime.fromisoformat(agentic["scanned_at"].replace("Z", "+00:00"))
        if ahora - fecha > datetime.timedelta(hours=24):
            fallos.append(f"is-agentic: informe del {agentic['scanned_at']}, pulsa «Rescan» en su web")
    if ready.get("nota") != 100:
        fallos.append(f"isitagentready: {ready.get('nota', ready.get('error'))}")
    return fallos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--carpeta", default="docs/seo-agentico")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    ahora = datetime.datetime.now(datetime.timezone.utc)
    prueba = {"url": base, "fecha": ahora.isoformat(), "carga": os.getloadavg()[0], "paginas": {}}
    try:
        _, _, cuerpo = descargar("https://is-agentic.com/api/v1/report?url=" + urllib.parse.quote(base, safe=""))
        prueba["is-agentic"] = json.loads(cuerpo)
    except (OSError, ValueError) as error:
        prueba["is-agentic"] = {"error": f"sin informe ({error})"}
    nodo = subprocess.run(["node", str(pathlib.Path(__file__).with_name("nota_web.mjs")), base],
                          capture_output=True, text=True, timeout=300)
    prueba["isitagentready"] = json.loads(nodo.stdout) if nodo.returncode == 0 else {"error": "sin nota"}
    fallos = fallos_de_escaneres(prueba["is-agentic"], prueba["isitagentready"], ahora)
    try:
        urls = urls_del_sitemap(base + "/sitemap.xml")
    except OSError as error:
        urls = []
        fallos.append(f"sitemap: {error}")
    if not urls:
        fallos.append("sitemap sin URL")
    for n, url in enumerate(urls, 1):
        print(f"[{n}/{len(urls)}] {url}", file=sys.stderr, flush=True)
        try:
            propios = fallos_de_pagina(url, *descargar(url))
        except OSError as error:
            propios = [str(error)]
        medidas = {}
        for modo in ("movil", "escritorio"):
            medidas[modo] = medir_lighthouse(url, modo)
            propios += [f"{modo}: {f}" for f in fallos_de_lighthouse(medidas[modo])]
        prueba["paginas"][url] = {"fallos": propios, "lighthouse": medidas}
        fallos += [f"{url} — {f}" for f in propios]
    prueba["fallos"] = fallos
    carpeta = pathlib.Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"puerta-{urllib.parse.urlparse(base).netloc.replace(':', '_')}-{ahora:%Y%m%d-%H%M}.json"
    ruta.write_text(json.dumps(prueba, indent=1, ensure_ascii=False) + "\n")
    for f in fallos:
        print("-", f)
    print(f"{'FALLA' if fallos else 'PASA'}: {len(fallos)} fallos, {len(urls)} URL, carga {prueba['carga']:.1f}. Prueba: {ruta}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
