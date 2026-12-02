#!/usr/bin/env python3
"""
Lo de Europa para viajar que no son radares (OpenStreetMap, por países):

1. Zonas de bajas emisiones y de tráfico limitado fuera de España (ZFE de Francia, Umweltzone de Alemania, ZTL de
   Italia, LEZ de Bélgica…): datos/zonas_europa.json, con el formato de las ZBE de radares.json
   ({"id", "n" nombre, "d" qué hace falta, "u" web, "p" [[lat, lon, lat, lon…], …]}). Las de España vienen de la DGT.

2. Sitios para autocaravanas en España y el resto de Europa (áreas, vaciado de aguas y campings):
   salida/autocaravanas.json.gz (se publica como versión «poi»). Cada uno:
   [lat, lon, tipo, nombre, servicios, precio, web]
     tipo: A área de autocaravanas, V solo vaciado/llenado, C camping
     servicios: letras  a agua · v vaciado de grises/negras · e electricidad · d ducha · w aseos · i wifi
                        g gratis · p de pago · n abierto de noche/pernocta permitida
     precio: texto de OSM («10 EUR/día») o ""

Datos © colaboradores de OpenStreetMap (ODbL).
"""
import gzip
import json
import math
import os
import sys
import time
import urllib.parse

import recolector as R

# todos los países de Europa que conoce la app (también donde no se avisa de radares)
PAISES = ["ES", "PT", "AD", "FR", "MC", "IT", "SM", "VA", "DE", "CH", "LI", "AT", "BE", "NL", "LU", "SI", "HR", "CZ",
          "SK", "HU", "PL", "RO", "RS", "BG", "GR", "AL", "BA", "ME", "MK", "XK", "GB", "IE", "DK", "SE", "NO", "FI",
          "EE", "LV", "LT", "IS", "CY", "MT"]
ZONAS = "datos/zonas_europa.json"
AC = "salida/autocaravanas.json.gz"

SERVIDORES = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
              "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
INICIO = time.time()
LIMITE_S = 230 * 60


def overpass(q: str) -> dict:
    ultimo = None
    for _ in range(2):
        for s in SERVIDORES:
            if time.time() - INICIO > LIMITE_S:
                raise RuntimeError("sin tiempo")
            try:
                return json.loads(R.http(s, data=urllib.parse.urlencode({"data": q}).encode(), timeout=300, intentos=1))
            except Exception as e:  # noqa: BLE001
                ultimo = e
                time.sleep(20)
    raise RuntimeError(f"Overpass: {ultimo}")


def consulta(pais: str) -> str:
    return f"""
[out:json][timeout:280];
area["ISO3166-1"="{pais}"]["admin_level"="2"]->.p;
(
  nwr["tourism"="caravan_site"](area.p);
  nwr["amenity"="sanitary_dump_station"](area.p);
  nwr["tourism"="camp_site"](area.p);
);
out center tags;
(
  wr["boundary"="low_emission_zone"](area.p);
  wr["boundary"="limited_traffic_zone"](area.p);
);
out geom tags;
"""


# ----------------------------------------------------------------------------------- autocaravanas
def si(v):
    return (v or "").strip().lower() in ("yes", "designated", "permissive", "customers", "24/7")


def sitio(e: dict):
    t = e.get("tags") or {}
    la = e.get("lat", (e.get("center") or {}).get("lat"))
    lo = e.get("lon", (e.get("center") or {}).get("lon"))
    if la is None or lo is None:
        return None
    if t.get("tourism") == "caravan_site":
        tipo = "A"
    elif t.get("tourism") == "camp_site":
        # un camping solo para tiendas, fuera
        if t.get("motorhome") == "no" and t.get("caravans") == "no":
            return None
        if t.get("tents") == "yes" and t.get("caravans") == "no":
            return None
        tipo = "C"
    elif t.get("amenity") == "sanitary_dump_station":
        tipo = "V"
    else:
        return None
    if t.get("access") in ("private", "no") or t.get("disused") == "yes":
        return None
    s = ""
    if si(t.get("drinking_water")) or si(t.get("water_point")) or tipo == "V":
        s += "a"
    if tipo == "V" or si(t.get("sanitary_dump_station")) or si(t.get("waste_disposal")):
        s += "v"
    if si(t.get("power_supply")) or si(t.get("electricity")):
        s += "e"
    if si(t.get("shower")):
        s += "d"
    if si(t.get("toilets")):
        s += "w"
    if si(t.get("internet_access")) or t.get("internet_access") == "wlan":
        s += "i"
    fee = (t.get("fee") or "").lower()
    if fee == "no":
        s += "g"
    elif fee == "yes" or t.get("charge"):
        s += "p"
    if tipo == "A" and t.get("opening_hours") in ("24/7",):
        s += "n"
    nombre = t.get("name") or t.get("name:es") or t.get("name:en") or ""
    web = t.get("website") or t.get("contact:website") or ""
    return [round(la, 5), round(lo, 5), tipo, nombre[:80], s, (t.get("charge") or "")[:40], web[:120]]


# ------------------------------------------------------------------------------------------ zonas
def anillos_de(e: dict) -> list[list[tuple]]:
    """Los anillos exteriores de una vía cerrada o de una relación (juntando sus tramos «outer»)."""
    if e["type"] == "way":
        g = [(p["lat"], p["lon"]) for p in e.get("geometry") or []]
        return [g] if len(g) >= 4 and g[0] == g[-1] else []
    tramos = [[(p["lat"], p["lon"]) for p in m.get("geometry") or []]
              for m in e.get("members", []) if m.get("type") == "way" and m.get("role") in ("outer", "")]
    tramos = [t for t in tramos if len(t) >= 2]
    anillos = []
    while tramos:
        actual = tramos.pop(0)
        cambio = True
        while actual[0] != actual[-1] and cambio:
            cambio = False
            for i, t in enumerate(tramos):
                if t[0] == actual[-1]:
                    actual += t[1:]
                elif t[-1] == actual[-1]:
                    actual += t[::-1][1:]
                elif t[-1] == actual[0]:
                    actual = t[:-1] + actual
                elif t[0] == actual[0]:
                    actual = t[::-1][:-1] + actual
                else:
                    continue
                tramos.pop(i)
                cambio = True
                break
        if len(actual) >= 4 and actual[0] == actual[-1]:
            anillos.append(actual)
    return anillos


def nota(pais: str, t: dict) -> str:
    """Lo que hace falta para entrar, en pocas palabras (las normas exactas, en su web)."""
    if t.get("boundary") == "limited_traffic_zone":
        return "Zona de tráfico limitado: sin permiso, multa por cámara."
    return {
        "FR": "ZFE: puede pedir la pegatina Crit'Air.",
        "DE": "Umweltzone: hace falta la pegatina verde.",
        "AT": "Zona ambiental: puede pedir pegatina o tener restricciones.",
        "BE": "Zona de bajas emisiones: hay que registrar la matrícula antes de entrar.",
        "NL": "Zona ambiental: restricciones para diésel antiguos.",
        "GB": "Zona de aire limpio: se paga por entrar si el vehículo no cumple.",
        "IT": "Zona de bajas emisiones: mira sus normas y horarios.",
        "DK": "Zona ambiental: restricciones para diésel sin filtro.",
        "SE": "Zona ambiental: restricciones según la norma Euro.",
        "CZ": "Zona de bajas emisiones: mira sus normas.",
        "PT": "Zona de emisiones reducidas: restricciones para vehículos antiguos.",
    }.get(pais, "Zona de bajas emisiones: mira sus normas.")


def zona(pais: str, e: dict):
    t = e.get("tags") or {}
    anillos = []
    for a in anillos_de(e):
        a = R.simplificar(a, 15.0)
        if len(a) >= 3:
            anillos.append([round(x, 5) for p in a for x in p])
    if not anillos:
        return None
    tipo = "ZTL" if t.get("boundary") == "limited_traffic_zone" else "LEZ"
    nombre = t.get("name") or t.get("name:es") or t.get("name:en") or ("ZTL" if tipo == "ZTL" else "Zona de bajas emisiones")
    z = {"id": f"eu:{pais}:{e['type'][0]}{e['id']}", "n": nombre, "d": nota(pais, t), "p": anillos}
    if t.get("website"):
        z["u"] = t["website"]
    return z


def main() -> int:
    previo_z = {}
    try:
        for z in json.load(open(ZONAS, encoding="utf-8"))["zbe"]:
            previo_z.setdefault(z["id"].split(":")[1], []).append(z)
    except (OSError, ValueError, KeyError):
        pass
    previo_ac = {}
    try:
        previo_ac = json.load(gzip.open(AC, "rt", encoding="utf-8")).get("por_pais", {})
    except (OSError, ValueError):
        pass
    zonas, sitios, estado = {}, {}, {}
    for pais in PAISES:
        try:
            d = overpass(consulta(pais))
            ac, zs = [], []
            for e in d.get("elements", []):
                t = e.get("tags") or {}
                if t.get("boundary") in ("low_emission_zone", "limited_traffic_zone"):
                    if pais != "ES":   # las de España, de la DGT (oficiales)
                        z = zona(pais, e)
                        if z:
                            zs.append(z)
                else:
                    s = sitio(e)
                    if s:
                        ac.append(s)
            if len(ac) < 0.5 * len(previo_ac.get(pais, [])):
                raise RuntimeError(f"solo {len(ac)} sitios (antes {len(previo_ac[pais])})")
            estado[pais] = f"ok · {len(ac)} sitios, {len(zs)} zonas"
        except Exception as e:  # noqa: BLE001
            ac, zs = previo_ac.get(pais, []), previo_z.get(pais, [])
            estado[pais] = f"error ({e}); se mantienen {len(ac)} sitios y {len(zs)} zonas"
        print(pais, estado[pais], flush=True)
        sitios[pais] = ac
        for z in zs:
            zonas[z["id"]] = z      # una zona en la frontera sale en dos países: una vez
        time.sleep(5)
    if not any(sitios.values()):
        return 1
    version = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    R.guardar_json(ZONAS, {"version": version, "fuentes": estado, "zbe": list(zonas.values())}, compacto=True)
    os.makedirs("salida", exist_ok=True)
    todos = [s for ps in sitios.values() for s in ps]
    with gzip.open(AC + ".tmp", "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump({"version": version, "atribucion": "© colaboradores de OpenStreetMap",
                   "leyenda": "lat, lon, tipo (A área, V vaciado, C camping), nombre, servicios (a agua, v vaciado, "
                              "e luz, d ducha, w aseos, i wifi, g gratis, p de pago, n 24 h), precio, web",
                   "por_pais": sitios}, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(AC + ".tmp", AC)
    print(f"{len(zonas)} zonas, {len(todos)} sitios, {os.path.getsize(AC) / 1e6:.1f} MB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
