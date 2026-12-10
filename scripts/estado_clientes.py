"""Tablero de clientes: consulta /health de cada cliente y arma un semáforo.

Uso: python3 scripts/estado_clientes.py <version-actual>
Escribe una tabla Markdown en stdout y en el resumen del workflow (GITHUB_STEP_SUMMARY).

  🟢 responde y está en la versión actual
  🟡 responde pero con una versión anterior
  🔴 no responde o da error
  ⚪ sin URL cargada en clientes/<id>.yaml
"""
import json
import os
import pathlib
import sys
import time
import urllib.request

import yaml

ACTUAL = sys.argv[1] if len(sys.argv) > 1 else ""


def consultar(url):
    t0 = time.time()
    try:
        # Los servicios gratuitos de Render tardan hasta ~1 minuto en despertar
        with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=90) as r:
            datos = json.loads(r.read().decode())
        return datos, round(time.time() - t0, 1), None
    except Exception as e:  # noqa: BLE001
        return None, round(time.time() - t0, 1), str(e)[:80]


filas = ["| | Cliente | Versión | Panel | Respuesta | Nota |", "|---|---|---|---|---|---|"]
for ruta in sorted(pathlib.Path("clientes").glob("*.yaml")):
    if ruta.stem.startswith("_"):
        continue
    cfg = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    nombre, url = cfg.get("nombre", ruta.stem), cfg.get("url")
    if not url:
        filas.append(f"| ⚪ | {nombre} (`{ruta.stem}`) | — | — | — | sin `url` en el yaml |")
        continue
    datos, seg, error = consultar(url)
    if error:
        luz, version, nota = "🔴", "—", f"no responde: {error}"
    else:
        version = datos.get("version", "?")
        al_dia = version == ACTUAL
        luz = "🟢" if al_dia else "🟡"
        nota = "al día" if al_dia else f"actual: `{ACTUAL}`"
    filas.append(f"| {luz} | {nombre} (`{ruta.stem}`) | `{version}` | {url.rstrip('/')}/panel/ | {seg} s | {nota} |")

salida = "### Estado de clientes\n\n" + "\n".join(filas) + "\n"
print(salida)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write(salida)
