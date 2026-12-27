#!/usr/bin/env python3
"""
Precios oficiales de los carburantes de todas las gasolineras de España (Ministerio para la Transición Ecológica,
Geoportal de gasolineras), en un fichero pequeño para la app: salida/gasolineras.json.gz.

Cada gasolinera: [id, lat, lon, rótulo, municipio, dirección, horario, g95, g98, diésel, diésel premium, GLP]
(precios en €/l; null si no lo vende). Se publica como versión "gasolineras" (no en el historial de git).
"""
import gzip
import json
import os
import sys
import time
import urllib.request

# (hasta diciembre de 2026 estaba en sedeaplicaciones.minetur.gob.es, que ahora da siempre 503)
URL = "https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/EstacionesTerrestres/"
CAMPOS = ["Precio Gasolina 95 E5", "Precio Gasolina 98 E5", "Precio Gasoleo A", "Precio Gasoleo Premium",
          "Precio Gases licuados del petróleo"]


def num(s):
    s = (s or "").strip().replace(",", ".")
    try:
        v = float(s)
        return round(v, 3) if v > 0 else None
    except ValueError:
        return None


def coord(s):
    try:
        return float((s or "").strip().replace(",", "."))
    except ValueError:
        return None


def bajar():
    ultimo = None
    # El servidor del Ministerio corta a veces la conexión («Connection reset by peer») durante un rato: se insiste
    # un par de veces. (La dirección nueva no contesta a los servidores de GitHub: el móvil los pide directamente)
    for intento in range(3):
        try:
            req = urllib.request.Request(URL, headers={"Accept": "application/json", "User-Agent": "atalaya-datos (github.com/FoxAstur)"})
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            ultimo = e
            print(f"intento {intento + 1}: {e}", flush=True)
            if intento < 2:
                time.sleep(30 * (intento + 1))
    raise ConnectionError(f"Ministerio: {ultimo}")


SIN_RESPUESTA = 3   # código de salida: el Ministerio no contesta (no es un fallo nuestro)


def main() -> int:
    try:
        d = bajar()
    except ConnectionError as e:
        print(f"::warning::{e}. Se mantienen los precios publicados la vez anterior.", flush=True)
        return SIN_RESPUESTA
    lista = []
    for e in d.get("ListaEESSPrecio", []):
        la, lo = coord(e.get("Latitud")), coord(e.get("Longitud (WGS84)"))
        if la is None or lo is None:
            continue
        precios = [num(e.get(c)) for c in CAMPOS]
        if not any(precios):
            continue
        lista.append([e.get("IDEESS"), round(la, 5), round(lo, 5), (e.get("Rótulo") or "").strip().title(),
                      (e.get("Municipio") or "").strip().title(), (e.get("Dirección") or "").strip().title(),
                      (e.get("Horario") or "").strip()] + precios)
    if len(lista) < 5000:
        todas = d.get("ListaEESSPrecio", [])
        print(f"solo {len(lista)} de {len(todas)} gasolineras: no se publica", flush=True)
        if todas:
            print(json.dumps(todas[0], ensure_ascii=False)[:1500], flush=True)
            print(json.dumps({k: v for k, v in d.items() if k != "ListaEESSPrecio"}, ensure_ascii=False)[:500], flush=True)
        return 1
    os.makedirs("salida", exist_ok=True)
    o = {"fecha": d.get("Fecha"), "generado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "campos": ["id", "la", "lo", "rotulo", "municipio", "direccion", "horario", "g95", "g98", "diesel", "diesel_plus", "glp"],
         "gasolineras": lista}
    with gzip.open("salida/gasolineras.json.gz", "wt", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(lista)} gasolineras ({d.get('Fecha')}), {os.path.getsize('salida/gasolineras.json.gz') / 1e3:.0f} kB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
