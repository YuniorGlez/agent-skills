#!/usr/bin/env python3
"""Puerta de cierre: sale con 0 solo si hoy se ha medido 100 en todo.

Uso, desde la raíz del proyecto: python3 RUTA/puerta.py https://dominio [--carpeta docs/seo-agentico]
Comprueba is-agentic (informe de menos de 1 h: publica primero y pulsa «Rescan»), isitagentready («All Checks»,
leído de su web) y, en cada URL del sitemap (mismo origen): 200 sin ninguna redirección, title, description,
canonical propio, un H1 y Lighthouse 100 en móvil y escritorio. Si una pasada de Lighthouse no llega, hace otras
dos y exige la mediana. Lo que no puede medir cuenta como fallo. Solo lectura; envía el dominio a los dos
escáneres. No mira enlaces rotos, páginas huérfanas ni el perfil por tipo de sitio. Necesita Node 22.19+ y Chrome.
Tarda varios minutos por cada diez páginas. No tiene excepciones: aceptar menos es decisión de una persona.
"""
import argparse
import datetime
import gzip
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
import xml.etree.ElementTree

UA = {"User-Agent": "seo-agentico-check/1.0"}
CATEGORIAS = ["performance", "accessibility", "best-practices", "seo"]


def descargar_bytes(url):
    ascii_url = urllib.parse.quote(url, safe=":/?&=%#+,;@!$'()*-._~[]")
    with urllib.request.urlopen(urllib.request.Request(ascii_url, headers=UA), timeout=120) as r:
        cuerpo = r.read()
        if cuerpo[:2] == b"\x1f\x8b":
            cuerpo = gzip.decompress(cuerpo)
        return r.status, urllib.parse.unquote(r.geturl()), cuerpo


def descargar(url):
    estado, final, cuerpo = descargar_bytes(url)
    return estado, final, cuerpo.decode("utf-8", "replace")


def normal(url):
    """Solo iguala la raíz con y sin barra y las formas codificadas; lo demás tiene que coincidir."""
    partes = urllib.parse.urlsplit(urllib.parse.unquote(url))
    return partes._replace(path=partes.path or "/").geturl()


def origen(url):
    partes = urllib.parse.urlsplit(url)
    return partes.scheme, partes.netloc.lower()


def leer_sitemap(url, vistos):
    """URL de un sitemap o índice. Un archivo vacío o ilegible es un error, no cero páginas."""
    vistos.add(url)
    raiz = xml.etree.ElementTree.fromstring(descargar_bytes(url)[2])
    nombre = lambda e: e.tag.rsplit("}", 1)[-1]
    locs = [hijo.text.strip() for entrada in raiz for hijo in entrada if nombre(hijo) == "loc" and hijo.text]
    if not locs:
        raise ValueError(f"sitemap sin URL: {url}")
    if nombre(raiz) != "sitemapindex":
        return locs
    return [u for hijo in locs if hijo not in vistos for u in leer_sitemap(hijo, vistos)]


def urls_del_sitemap(base):
    try:
        robots = descargar(base + "/robots.txt")[2]
    except OSError:
        robots = ""
    sitemaps = re.findall(r"(?im)^sitemap:\s*(\S+)", robots) or [base + "/sitemap.xml"]
    vistos = set()
    return list(dict.fromkeys(u for s in sitemaps if s not in vistos for u in leer_sitemap(s, vistos)))


class Cabecera(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.en_head, self.en_title = True, False  # sin <head> explícito se está en él hasta <body>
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
    if estado != 200 or normal(final) != normal(url):
        return [f"responde {estado} en {final}"]
    c = Cabecera()
    c.feed(cuerpo)
    faltan = [n for n in ("title", "description", "canonical") if not getattr(c, n)]
    otro = [f"canonical a otra URL: {c.canonical}"] if c.canonical and normal(c.canonical) != normal(url) else []
    return [f"falta {n} en <head>" for n in faltan] + otro + ([f"{c.h1} H1"] if c.h1 != 1 else [])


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
            return resumir(informe, url)
        except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError):
            return None


def resumir(informe, url):
    notas = {n: round((informe["categories"][n]["score"] or 0) * 100) for n in CATEGORIAS}
    agentica = []
    for ref in informe["categories"]["agentic-browsing"]["auditRefs"]:
        a = informe["audits"][ref["id"]]
        if a.get("scoreDisplayMode") == "error" or (a.get("score") is not None and a["score"] < 0.9):
            agentica.append(ref["id"])
    final = informe.get("finalDisplayedUrl") or ""
    if informe.get("runtimeError") or normal(final) != normal(url):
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
        try:
            edad = ahora - datetime.datetime.fromisoformat(agentic["scanned_at"].replace("Z", "+00:00"))
        except (KeyError, ValueError, TypeError, AttributeError):
            edad = None
        if edad is None or edad > datetime.timedelta(hours=1):
            fallos.append(f"is-agentic: informe del {agentic.get('scanned_at')}, pulsa «Rescan» en su web")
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
    try:
        nodo = subprocess.run(["node", str(pathlib.Path(__file__).with_name("nota_web.mjs")), base],
                              capture_output=True, text=True, timeout=300)
        prueba["isitagentready"] = (json.loads(nodo.stdout) if nodo.returncode == 0
                                    else {"error": "sin nota " + nodo.stderr.strip()[-300:]})
    except (subprocess.SubprocessError, OSError, ValueError) as error:
        prueba["isitagentready"] = {"error": f"sin nota ({error})"}
    fallos = fallos_de_escaneres(prueba["is-agentic"], prueba["isitagentready"], ahora)
    try:
        urls = urls_del_sitemap(base)
    except (OSError, ValueError, xml.etree.ElementTree.ParseError) as error:
        urls = []
        fallos.append(f"sitemap: {error}")
    carpeta = pathlib.Path(args.carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"puerta-{urllib.parse.urlparse(base).netloc.replace(':', '_')}-{ahora:%Y%m%d-%H%M}.json"

    def guardar(estado):
        prueba.update(estado=estado, fallos=fallos)
        ruta.write_text(json.dumps(prueba, indent=1, ensure_ascii=False) + "\n")

    for n, url in enumerate(urls, 1):
        print(f"[{n}/{len(urls)}] {url}", file=sys.stderr, flush=True)
        medidas = {}
        if origen(url) != origen(base):
            propios = [f"URL de otro origen que {base}"]
        else:
            try:
                propios = fallos_de_pagina(url, *descargar(url))
            except (OSError, ValueError) as error:
                propios = [str(error)]
            for modo in ("movil", "escritorio"):
                medidas[modo] = medir_lighthouse(url, modo)
                propios += [f"{modo}: {f}" for f in fallos_de_lighthouse(medidas[modo])]
        prueba["paginas"][url] = {"fallos": propios, "lighthouse": medidas}
        fallos += [f"{url} — {f}" for f in propios]
        guardar(f"incompleta: {n} de {len(urls)}")
    guardar("FALLA" if fallos else "PASA")
    for f in fallos:
        print("-", f)
    print(f"{'FALLA' if fallos else 'PASA'}: {len(fallos)} fallos, {len(urls)} URL, carga {prueba['carga']:.1f}. Prueba: {ruta}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
