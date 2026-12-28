"""Alta y deploy de un cliente en SU cuenta de Render, usando su API key.

Lo usan los workflows de GitHub (alta-cliente.yml y deploy-clientes.yml): la
API key vive solo en el environment `cliente-<id>` de GitHub (RENDER_API_KEY).
No necesita dependencias fuera de la biblioteca estándar.

Comandos:
  alta   <id> [--plan free|starter] [--region virginia] [--admin-email x] [--dominio x]
         Crea (si no existen) la base `sgi-<id>-db` y el servicio `sgi-<id>`
         desde la imagen de GHCR, con sus variables. Es idempotente: se puede
         volver a correr sin duplicar nada.
  deploy <id> <tag>
         Despliega la versión <tag> de la imagen (por ejemplo sha-1a2b3c4 o v1.2.0).
         Si el servicio del cliente se creó desde el repo (caso DGC), despliega
         el commit en lugar de la imagen.
  estado <id>
         Muestra servicio, URL y último deploy.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.render.com/v1"
IMAGEN = os.environ.get("SGI_IMAGEN", "ghcr.io/ezeg90/gestion-dgc")


def _req(metodo, ruta, cuerpo=None):
    clave = os.environ.get("RENDER_API_KEY")
    if not clave:
        sys.exit("Falta RENDER_API_KEY (va en el environment cliente-<id> de GitHub)")
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(
        API + ruta, data=datos, method=metodo,
        headers={"Authorization": f"Bearer {clave}", "Accept": "application/json",
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            texto = r.read().decode()
            return json.loads(texto) if texto else None
    except urllib.error.HTTPError as e:
        sys.exit(f"Render {metodo} {ruta} -> {e.code}: {e.read().decode()[:500]}")


def _owner_id():
    owners = _req("GET", "/owners?limit=20")
    if len(owners) != 1:
        nombres = [o["owner"]["name"] for o in owners]
        if not os.environ.get("RENDER_OWNER_ID"):
            sys.exit(f"La API key ve {len(owners)} workspaces {nombres}: definí RENDER_OWNER_ID")
        return os.environ["RENDER_OWNER_ID"]
    return owners[0]["owner"]["id"]


def _buscar_servicio(nombre):
    for item in _req("GET", f"/services?name={nombre}&limit=20"):
        if item["service"]["name"] == nombre:
            return item["service"]
    return None


def _buscar_postgres(nombre):
    for item in _req("GET", f"/postgres?name={nombre}&limit=20"):
        if item["postgres"]["name"] == nombre:
            return item["postgres"]
    return None


def _esperar_postgres(pg_id, minutos=10):
    fin = time.time() + minutos * 60
    while time.time() < fin:
        if _req("GET", f"/postgres/{pg_id}")["status"] == "available":
            return
        time.sleep(15)
    sys.exit("La base no quedó disponible a tiempo; volvé a correr el alta en unos minutos")


def alta(a):
    owner = _owner_id()
    nombre_srv, nombre_db = f"sgi-{a.id}", f"sgi-{a.id}-db"

    pg = _buscar_postgres(nombre_db)
    if pg:
        print(f"Base existente: {nombre_db} ({pg['id']})")
    else:
        pg = _req("POST", "/postgres", {
            "name": nombre_db, "ownerId": owner, "plan": "free" if a.plan == "free" else "basic_256mb",
            "version": "16", "region": a.region, "databaseName": "sgi", "databaseUser": "sgi",
            "ipAllowList": [],  # sin acceso desde internet: solo entra el servicio, por la red interna
        })
        print(f"Base creada: {nombre_db} ({pg['id']}), esperando que esté disponible…")
    _esperar_postgres(pg["id"])
    db_url = _req("GET", f"/postgres/{pg['id']}/connection-info")["internalConnectionString"]

    srv = _buscar_servicio(nombre_srv)
    if srv:
        print(f"Servicio existente: {nombre_srv} ({srv['id']})")
    else:
        env = [
            {"key": "CLIENTE_ID", "value": a.id},
            {"key": "DATABASE_URL", "value": db_url},
            {"key": "SECRET_KEY", "generateValue": True},
            {"key": "ENVIRONMENT", "value": "production"},
        ]
        if a.admin_email:
            env += [{"key": "ADMIN_EMAIL", "value": a.admin_email},
                    {"key": "ADMIN_PASSWORD", "generateValue": True}]
        srv = _req("POST", "/services", {
            "type": "web_service", "name": nombre_srv, "ownerId": owner, "autoDeploy": "no",
            "image": {"ownerId": owner, "imagePath": f"{IMAGEN}:{a.tag}"},
            "envVars": env,
            "serviceDetails": {"runtime": "image", "plan": a.plan, "region": a.region,
                               "healthCheckPath": "/health"},
        })["service"]
        print(f"Servicio creado: {nombre_srv} ({srv['id']})")

    if a.dominio:
        _req("POST", f"/services/{srv['id']}/custom-domains", {"name": a.dominio})
        print(f"Dominio agregado: {a.dominio}. Falta el CNAME en el registrador, apuntando a "
              f"{srv['serviceDetails'].get('url', '').removeprefix('https://')}")

    url = srv["serviceDetails"].get("url", "")
    print(f"\nListo. Panel: {url}/panel/  ·  Salud: {url}/health")
    if a.admin_email:
        print("La contraseña del admin la generó Render: está en Environment > ADMIN_PASSWORD del servicio.")
    _resumen(a.id, url, srv["id"])


def deploy(a):
    srv = _buscar_servicio(a.servicio or f"sgi-{a.id}")
    if not srv:
        sys.exit(f"No encontré el servicio sgi-{a.id} en la cuenta del cliente")
    if srv["serviceDetails"].get("runtime") == "image" or "image" in srv:
        cuerpo = {"imageUrl": f"{IMAGEN}:{a.tag}"}
    else:
        # Servicio creado desde el repo (DGC): se despliega el commit de esa versión
        cuerpo = {"commitId": a.commit} if a.commit else {}
    d = _req("POST", f"/services/{srv['id']}/deploys", cuerpo)
    print(f"Deploy {d['id']} de {a.tag} en {srv['name']} ({d['status']})")
    url = srv["serviceDetails"].get("url", "")
    fin = time.time() + 15 * 60
    while time.time() < fin:
        estado = _req("GET", f"/services/{srv['id']}/deploys/{d['id']}")["status"]
        if estado == "live":
            print(f"OK: {url}/health")
            _resumen(a.id, url, srv["id"], a.tag)
            return
        if estado in ("build_failed", "update_failed", "canceled", "pre_deploy_failed", "deactivated"):
            sys.exit(f"El deploy terminó en {estado}. La versión anterior sigue andando.")
        time.sleep(20)
    sys.exit("El deploy no terminó en 15 minutos; revisalo en Render")


def estado(a):
    srv = _buscar_servicio(a.servicio or f"sgi-{a.id}")
    if not srv:
        sys.exit(f"No encontré el servicio sgi-{a.id}")
    ult = _req("GET", f"/services/{srv['id']}/deploys?limit=1")
    print(json.dumps({"servicio": srv["name"], "url": srv["serviceDetails"].get("url"),
                      "suspendido": srv.get("suspended"),
                      "ultimo_deploy": ult[0]["deploy"] if ult else None}, indent=2, default=str))


def _resumen(cliente, url, srv_id, tag=None):
    ruta = os.environ.get("GITHUB_STEP_SUMMARY")
    if ruta:
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(f"### Cliente `{cliente}`\n\n- Panel: {url}/panel/\n- Servicio Render: `{srv_id}`\n")
            if tag:
                f.write(f"- Versión desplegada: `{tag}`\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("alta")
    s.add_argument("id")
    s.add_argument("--plan", default="free", choices=["free", "starter"])
    s.add_argument("--region", default="virginia")
    s.add_argument("--tag", default="latest")
    s.add_argument("--admin-email", default="")
    s.add_argument("--dominio", default="")
    s.set_defaults(fn=alta)
    s = sub.add_parser("deploy")
    s.add_argument("id")
    s.add_argument("tag")
    s.add_argument("--commit", default="")
    s.add_argument("--servicio", default="", help="nombre del servicio si no es sgi-<id> (DGC)")
    s.set_defaults(fn=deploy)
    s = sub.add_parser("estado")
    s.add_argument("id")
    s.add_argument("--servicio", default="")
    s.set_defaults(fn=estado)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
