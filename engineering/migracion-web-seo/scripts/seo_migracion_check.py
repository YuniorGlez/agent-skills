#!/usr/bin/env python3
"""Comprobaciones de migración web (SEO) para la skill migracion-web-seo.

Uso:
  seo_migracion_check.py inventario https://dominio.com
  seo_migracion_check.py gate https://preview.vercel.app --final https://dominio.com [--preview]
  seo_migracion_check.py check-urls --base https://dominio.com --file urls-antes.txt [--limite 400]

Solo stdlib. Sale con código 1 si hay errores.
"""
import argparse
import collections
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (compatible; seo-migration-check/1.0)"
CTX = ssl.create_default_context()


def fetch(url, follow=False, timeout=20, method="GET"):
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method=method)
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=CTX),
        urllib.request.HTTPRedirectHandler if follow else NoRedirect(),
    )
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read() if method == "GET" else b""
            return r.status, dict(r.headers), body, r.geturl()
    except urllib.error.HTTPError as e:
        body = b""
        try:
            body = e.read()
        except Exception:
            pass
        return e.code, dict(e.headers), body, url
    except Exception as e:
        return None, {"error": str(e)}, b"", url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def host_of(u):
    return urllib.parse.urlparse(u).netloc.lower()


def norm_host(u):
    h = host_of(u)
    return h[4:] if h.startswith("www.") else h


def sitemap_urls(sitemap_url, depth=0):
    urls = []
    code, _, body, _ = fetch(sitemap_url, follow=True)
    if code != 200:
        return urls, f"HTTP {code}"
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        return urls, f"XML inválido: {e}"
    tag = root.tag.split("}")[-1]
    if tag == "sitemapindex":
        if depth >= 1:
            return urls, None
        for loc in root.iter():
            if loc.tag.split("}")[-1] == "loc" and loc.text:
                sub, _ = sitemap_urls(loc.text.strip(), depth + 1)
                urls.extend(sub)
        return urls, None
    for loc in root.iter():
        if loc.tag.split("}")[-1] == "loc" and loc.text:
            urls.append(loc.text.strip())
    return urls, None


def discover_sitemaps(domain):
    base = domain.rstrip("/")
    found = []
    code, _, body, _ = fetch(base + "/robots.txt", follow=True)
    robots = body.decode("utf-8", "replace") if code == 200 else ""
    for line in robots.splitlines():
        if line.lower().startswith("sitemap:"):
            found.append(line.split(":", 1)[1].strip())
    if not found:
        found = [base + "/sitemap.xml"]
    return robots, found


def cmd_inventario(args):
    domain = args.domain.rstrip("/")
    base_host = norm_host(domain)
    robots, smurls = discover_sitemaps(domain)
    print(f"== INVENTARIO {domain} ==")
    print("\n-- robots.txt --")
    print(robots.strip() or "(no hay robots.txt)")
    all_urls = []
    for s in smurls:
        urls, err = sitemap_urls(s)
        print(f"\n-- sitemap {s}: {len(urls)} URLs" + (f" ({err})" if err else " --"))
        all_urls.extend(urls)
    hosts = collections.Counter(host_of(u) for u in all_urls)
    print("\nhosts en sitemap:", dict(hosts))
    paths = [urllib.parse.urlparse(u).path for u in all_urls]
    ext = collections.Counter(("." + p.rsplit(".", 1)[-1]) if "." in p.rsplit("/", 1)[-1] else "(sin extensión)" for p in paths)
    print("extensiones:", dict(ext.most_common(6)))
    first = collections.Counter(p.strip("/").split("/")[0] or "(home)" for p in paths if p)
    print("primer segmento:", dict(first.most_common(12)))
    # idiomas por prefijo de dos letras
    lang = collections.Counter(p.strip("/").split("/")[0] for p in paths if re.match(r"^/[a-z]{2}(/|$)", p))
    print("prefijos de idioma:", dict(lang.most_common(8)))
    code, _, body, _ = fetch(domain, follow=True)
    html = body.decode("utf-8", "replace") if code == 200 else ""
    print(f"\n-- home: HTTP {code}, {len(html)} bytes --")
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    print("title:", (m.group(1).strip()[:120] if m else "FALTA"))
    m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', html, re.I)
    print("description:", (m.group(1)[:160] if m else "FALTA"))
    m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', html, re.I)
    print("canonical:", (m.group(1) if m else "FALTA"))
    print("noindex:", "SÍ" if re.search(r'name=["\']robots["\'][^>]+content=["\'][^"\']*noindex', html, re.I) else "no")
    ga = sorted(set(re.findall(r"G-[A-Z0-9]{6,}", html)))
    print("GA4 ids en home:", ga or "NINGUNO")
    print("GTM ids:", sorted(set(re.findall(r"GTM-[A-Z0-9]{4,}", html))) or "NINGUNO")
    print("verificación google-site:", sorted(set(re.findall(r"google-site-verification[^\"'\s>]*", html))) or "no")
    print("JSON-LD bloques:", html.lower().count("application/ld+json"))
    print("hreflang alternates:", len(re.findall(r'hreflang=["\']', html, re.I)))
    if args.guardar:
        with open(args.guardar, "w") as f:
            seen = set()
            for u in all_urls:
                if u not in seen:
                    seen.add(u)
                    f.write(u + "\n")
        print(f"\nURLs guardadas en {args.guardar} ({len(seen)})")
    return 0


def cmd_gate(args):
    base = args.base.rstrip("/")
    final = args.final.rstrip("/")
    final_host = norm_host(final)
    preview = args.preview
    errors, warns, oks = [], [], []

    def ok(m):
        oks.append(m)

    def err(m):
        errors.append(m)

    def warn(m):
        warns.append(m)

    base_host = host_of(base)
    # 1. robots.txt
    code, _, body, _ = fetch(base + "/robots.txt", follow=True)
    robots = body.decode("utf-8", "replace") if code == 200 else ""
    disallow_all = bool(re.search(r"(?im)^\s*disallow:\s*/\s*$", robots)) and not re.search(r"(?im)^\s*allow:", robots)
    if preview:
        ok("preview: robots.txt bloquea el rastreo (correcto para preview)") if disallow_all else warn("preview: robots.txt NO bloquea; si está indexable, añade noindex")
    else:
        err("robots.txt bloquea todo el sitio (Disallow: /) en producción") if disallow_all else ok("robots.txt permite rastreo")
        if "sitemap:" not in robots.lower():
            err("robots.txt no declara Sitemap")
        else:
            ok("robots.txt declara sitemap")

    # 2. home: meta robots, canonical, hreflang, GA4
    code, _, body, _ = fetch(base, follow=True)
    html = body.decode("utf-8", "replace") if code == 200 else ""
    if code != 200:
        err(f"la home devuelve HTTP {code}")
    noindex = bool(re.search(r'name=["\']robots["\'][^>]+content=["\'][^"\']*noindex', html, re.I))
    if preview:
        ok("preview con noindex (correcto)") if noindex else warn("preview sin noindex")
    else:
        err("la home lleva noindex en producción") if noindex else ok("home indexable")
    m = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', html, re.I)
    canon = m.group(1) if m else None
    if not canon:
        err("home sin canonical")
    elif norm_host(canon) != final_host:
        err(f"canonical apunta a {canon} (debería ser {final})")
    else:
        ok(f"canonical correcto: {canon}")
    hreflangs = re.findall(r'hreflang=["\']([^"\']+)["\'][^>]*href=["\']([^"\']+)', html, re.I)
    hreflangs += [(a, b) for b, a in re.findall(r'href=["\']([^"\']+)["\'][^>]*hreflang=["\']([^"\']+)', html, re.I)]
    bad = [u for _, u in hreflangs if not u.startswith("http") or norm_host(u) != final_host]
    if bad:
        err(f"hreflang apunta a otro host/relativo: {bad[:3]}")
    elif hreflangs:
        ok(f"{len(hreflangs)} hreflang al dominio final")
    ga = sorted(set(re.findall(r"G-[A-Z0-9]{6,}", html)))
    if args.exigir_ga4 and not ga:
        err("no hay etiqueta GA4 (G-XXXX) en el HTML servido")
    elif ga:
        ok(f"GA4 presente: {ga}")
    else:
        warn("sin GA4 en el HTML servido (revisar si el proyecto lo usa)")
    titles = re.findall(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if not titles or not titles[0].strip():
        err("home sin <title>")
    m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', html, re.I)
    if not m or not m.group(1).strip():
        err("home sin meta description")
    else:
        ok("title y description presentes")

    # 3. sitemap
    sm = base + "/sitemap.xml"
    urls, sm_err = sitemap_urls(sm)
    if sm_err:
        err(f"sitemap.xml no sirve: {sm_err}")
    elif not urls:
        err("sitemap.xml sin URLs")
    else:
        wrong = [u for u in urls if norm_host(u) != final_host]
        if wrong:
            err(f"sitemap con {len(wrong)}/{len(urls)} URLs en host distinto al final (ej. {wrong[0]})")
        else:
            ok(f"sitemap con {len(urls)} URLs, todas al dominio final")
        sample = urls[: args.muestra]
        bad_lines = 0
        for u in sample:
            # En preview el sitemap apunta al dominio final: se comprueba esa ruta en el preview.
            probe = (base + urllib.parse.urlparse(u).path) if preview else u
            c, _, b, _ = fetch(probe)
            if c != 200:
                bad_lines += 1
        if bad_lines:
            err(f"{bad_lines}/{len(sample)} URLs de la muestra del sitemap no devuelven 200")
        else:
            ok(f"muestra de {len(sample)} URLs del sitemap devuelve 200")

    print(f"== GATE {base} -> {final} {'(preview)' if preview else '(producción)'} ==")
    for m in oks:
        print("  OK   ", m)
    for m in warns:
        print("  AVISO", m)
    for m in errors:
        print("  ERROR", m)
    print(f"\n{len(oks)} OK · {len(warns)} avisos · {len(errors)} errores")
    return 1 if errors else 0


def cmd_check_urls(args):
    base = args.base.rstrip("/")
    with open(args.file) as f:
        urls = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    if args.limite:
        urls = urls[: args.limite]
    res = collections.Counter()
    problems = []
    for u in urls:
        path = urllib.parse.urlparse(u)
        target = base + (path.path or "/") + (("?" + path.query) if path.query else "")
        code, headers, _, _ = fetch(target, follow=False)
        if code in (301, 302, 307, 308):
            loc = headers.get("Location") or headers.get("location") or ""
            if loc.startswith("/"):
                loc = base + loc
            c2, _, _, _ = fetch(loc, follow=False)
            if c2 in (301, 302, 307, 308):
                res["cadena"] += 1
                problems.append((u, f"redirección encadenada -> {loc}"))
            elif c2 == 200:
                res["301 ok"] += 1
            else:
                res["301 a roto"] += 1
                problems.append((u, f"{code} -> {loc} ({c2})"))
        elif code == 200:
            res["200"] += 1
            problems.append((u, "sigue devolviendo 200 (¿es la misma página o una soft-404?)"))
        else:
            res[f"{code}"] += 1
            problems.append((u, f"HTTP {code}"))
    print(f"== CHECK-URLS {base} · {len(urls)} URLs viejas ==")
    for k, v in res.most_common():
        print(f"  {v:5d}  {k}")
    if problems:
        print("\nProblemas (primeros 40):")
        for u, why in problems[:40]:
            print(f"  {u}  →  {why}")
    return 1 if res.get("404") or res.get("301 a roto") or res.get("cadena") else 0


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("inventario")
    a.add_argument("domain")
    a.add_argument("--guardar", help="escribir las URLs del sitemap en un fichero")
    a.set_defaults(fn=cmd_inventario)
    g = sub.add_parser("gate")
    g.add_argument("base")
    g.add_argument("--final", required=True)
    g.add_argument("--preview", action="store_true")
    g.add_argument("--exigir-ga4", action="store_true")
    g.add_argument("--muestra", type=int, default=8)
    g.set_defaults(fn=cmd_gate)
    c = sub.add_parser("check-urls")
    c.add_argument("--base", required=True)
    c.add_argument("--file", required=True)
    c.add_argument("--limite", type=int, default=0)
    c.set_defaults(fn=cmd_check_urls)
    args = p.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
