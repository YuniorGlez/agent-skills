#!/bin/bash
# Uso: bash ionos_svcb.sh dominio
# Añade SOLO el registro SVCB _index._agents.<dominio> con la API de DNS de IONOS.
# No modifica ni borra ningún otro. La clave se pide oculta, no se guarda ni se imprime.
set -euo pipefail
DOMINIO="${1:?Uso: bash ionos_svcb.sh dominio}"
[[ "$DOMINIO" =~ ^[a-z0-9.-]+$ ]] || { echo "Dominio no válido"; exit 1; }
API=https://api.hosting.ionos.com/dns/v1
read -r -s -p "Clave de la API de IONOS (prefijo.secreto): " CLAVE; echo
pedir() { printf 'X-API-Key: %s' "$CLAVE" | curl -sS -H @- -H 'Content-Type: application/json' "$@"; }
ZONA=$(pedir "$API/zones" | python3 -c 'import json,sys
d=json.load(sys.stdin)
z=[x["id"] for x in d if isinstance(d,list) and x.get("name")==sys.argv[1]]
print(z[0]) if z else sys.exit("No encuentro la zona " + sys.argv[1] + ": " + json.dumps(d)[:300])' "$DOMINIO")
crear() { pedir -X POST "$API/zones/$ZONA/records" -w '\n%{http_code}' -d "$1"; }
NOMBRE="\"name\":\"_index._agents.$DOMINIO\",\"type\":\"SVCB\",\"ttl\":3600"
R=$(crear "[{$NOMBRE,\"content\":\"1 $DOMINIO. alpn=\\\"h2\\\"\"}]")
if [[ "${R##*$'\n'}" != 2* ]]; then
  echo "Primer formato rechazado: $R"
  R=$(crear "[{$NOMBRE,\"prio\":1,\"content\":\"$DOMINIO. alpn=\\\"h2\\\"\"}]")
fi
unset CLAVE
echo "$R"
if [[ "${R##*$'\n'}" == 2* ]]; then
  echo; echo "Creado. Comprobando (puede tardar unos minutos):"; sleep 30
  dig +short SVCB _index._agents.$DOMINIO @1.1.1.1
  echo "Ahora BORRA la clave en https://developer.hosting.ionos.es/keys"
else
  echo "No se ha creado nada. Copia el texto de arriba (no la clave)."
fi
