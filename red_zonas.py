#!/usr/bin/env python3
"""
Las zonas de Geofabrik con las que se hace la red viaria de Europa (para la matriz de red.yml).

uso: red_zonas.py index-v1-nogeom.json [--iberia]   → escribe «zonas=[…]» (para GITHUB_OUTPUT)
--iberia: solo España (con Canarias), Portugal y Andorra (la renovación de cada semana).
Cada zona: {"id": "france-alsace", "pais": "FR", "url": "https://…osm.pbf"}. Los países grandes van por
regiones (cada trabajo cabe holgado en la memoria de la máquina y van en paralelo).
"""
import json
import sys

# extracto de Geofabrik (bajo europe/) → país
PAISES = {
    "spain": "ES", "portugal": "PT", "andorra": "AD", "france": "FR", "monaco": "MC", "italy": "IT", "germany": "DE",
    "switzerland": "CH", "liechtenstein": "LI", "austria": "AT", "belgium": "BE", "netherlands": "NL",
    "luxembourg": "LU", "slovenia": "SI", "croatia": "HR", "czech-republic": "CZ", "slovakia": "SK",
    "hungary": "HU", "poland": "PL", "romania": "RO", "serbia": "RS", "bulgaria": "BG", "greece": "GR",
    "albania": "AL", "bosnia-herzegovina": "BA", "montenegro": "ME", "macedonia": "MK", "kosovo": "XK",
    "great-britain": "GB", "ireland-and-northern-ireland": "IE", "denmark": "DK", "sweden": "SE", "norway": "NO",
    "finland": "FI", "estonia": "EE", "latvia": "LV", "lithuania": "LT", "iceland": "IS", "cyprus": "CY",
    "malta": "MT",
}
# por regiones
GRANDES = {"france", "germany", "italy", "great-britain", "poland"}
# regiones de ultramar y demás que no hacen falta
FUERA = {"guadeloupe", "guyane", "martinique", "mayotte", "reunion"}
# sin esto no se publica nada (para no dejar la app sin la red de casa si falla el índice)
IMPRESCINDIBLES = {"spain", "portugal"}
IBERIA = {"ES", "PT", "AD"}


def paises(idx):
    """Para los mapas sin conexión (mapas_europa.yml): un extracto por país, sin España ni Andorra (van en el de
    España). «mapas=[{"pais": "FR", "url": …, "poly": …}, …]»."""
    fs = {f["properties"]["id"]: f["properties"] for f in idx["features"]}
    out = []
    for id_, pais in PAISES.items():
        p = fs.get(id_)
        if not p or pais in ("ES", "AD"):
            continue
        u = p["urls"]["pbf"]
        out.append({"pais": pais, "url": u, "poly": u.replace("-latest.osm.pbf", ".poly")})
    print(f"{len(out)} países", file=sys.stderr)
    print("mapas=" + json.dumps(out, separators=(",", ":")))


def main():
    idx = json.load(open(sys.argv[1], encoding="utf-8"))
    if len(sys.argv) > 2 and sys.argv[2] == "--paises":
        return paises(idx)
    fs = {f["properties"]["id"]: f["properties"] for f in idx["features"]}
    hijos = {}
    for p in fs.values():
        hijos.setdefault(p.get("parent"), []).append(p)
    zonas = []
    for id_, pais in PAISES.items():
        p = fs.get(id_)
        if not p:
            if id_ in IMPRESCINDIBLES:
                sys.exit(f"falta {id_} en el índice de Geofabrik")
            print(f"aviso: {id_} no está en Geofabrik", file=sys.stderr)
            continue
        partes = [h for h in hijos.get(id_, []) if h["id"].split("/")[-1] not in FUERA] if id_ in GRANDES else []
        for q in partes or [p]:
            zonas.append({"id": q["id"].replace("/", "-"), "pais": pais, "url": q["urls"]["pbf"]})
    can = fs.get("canary-islands")
    if can:
        zonas.append({"id": "canary-islands", "pais": "ES", "url": can["urls"]["pbf"]})
    if "--iberia" in sys.argv[2:]:
        zonas = [z for z in zonas if z["pais"] in IBERIA]
    print(f"{len(zonas)} zonas", file=sys.stderr)
    print("zonas=" + json.dumps(zonas, separators=(",", ":")))


if __name__ == "__main__":
    main()
