#!/usr/bin/env python3
"""Lanza los dos escáneres y compara con la pasada anterior.

Uso: python3 escanear_agentes.py DOMINIO [content|all]
Envía el dominio a is-agentic.com e isitagentready.com. Guarda ./resultados/DOMINIO-PERFIL-FECHA.json.
"""
import datetime, glob, json, os, subprocess, sys, urllib.request

CONTENT = ["robotsTxt", "sitemap", "linkHeaders", "dnsAid", "markdownNegotiation",
           "searchForAgents", "robotsTxtAiRules", "contentSignals"]


def is_agentic(dominio):
    r = subprocess.run(["npx", "-y", "is-agentic@1.0.1", dominio, "--json"], capture_output=True, text=True, timeout=600)
    d = json.loads(r.stdout or "{}")
    if r.returncode != 0 or d.get("score") is None:
        sys.exit(f"is-agentic sin informe: {(r.stderr or r.stdout).strip()[:300]}")
    return {"nota": d.get("score"), "analizado": d.get("scanned_at"),
            "avisos": {i["id"]: i.get("result", "fail") for i in d.get("issues", [])}}


def agent_ready(dominio, perfil):
    cuerpo = {"url": f"https://{dominio}"}
    if perfil == "content":
        cuerpo["enabledChecks"] = CONTENT
    req = urllib.request.Request("https://isitagentready.com/api/scan", json.dumps(cuerpo).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "seo-agentico"})
    d = json.load(urllib.request.urlopen(req, timeout=300))
    controles = {n: c["status"] for grupo in d["checks"].values() for n, c in grupo.items()}
    # La API no devuelve la nota numérica: se lee en la web del escáner.
    return {"nivel": d.get("level"), "analizado": d.get("scannedAt"), "controles": controles}


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    dominio, perfil = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "content")
    dominio = dominio.split("://")[-1].strip("/")
    if perfil not in ("content", "all"):
        sys.exit(__doc__)
    carpeta = os.path.abspath("resultados")
    os.makedirs(carpeta, exist_ok=True)
    previos = sorted(glob.glob(os.path.join(carpeta, f"{dominio}-{perfil}-*.json")))
    ahora = {"dominio": dominio, "perfil": perfil, "isAgentic": is_agentic(dominio), "agentReady": agent_ready(dominio, perfil)}
    ruta = os.path.join(carpeta, f"{dominio}-{perfil}-{datetime.datetime.now():%Y%m%d-%H%M}.json")
    json.dump(ahora, open(ruta, "w"), indent=1, ensure_ascii=False)
    ia, ar = ahora["isAgentic"], ahora["agentReady"]
    print(f"is-agentic: {ia['nota']} (analizado {ia['analizado']}; mira la fecha, puede ser el informe guardado)")
    print("  avisos:", ia["avisos"] or "ninguno")
    print(f"isitagentready: nivel {ar['nivel']}; fallan:", [n for n, s in ar["controles"].items() if s == "fail"] or "ninguno")
    if previos:
        antes = json.load(open(previos[-1]))
        print("cambios desde", os.path.basename(previos[-1]))
        print("  is-agentic:", antes["isAgentic"]["nota"], "->", ia["nota"])
        for n, s in ar["controles"].items():
            s0 = antes["agentReady"]["controles"].get(n)
            if s0 != s:
                print(f"  {n}: {s0} -> {s}")


if __name__ == "__main__":
    main()
