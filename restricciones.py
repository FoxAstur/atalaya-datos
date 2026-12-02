#!/usr/bin/env python3
"""
Restricciones de altura, peso, anchura y longitud en las carreteras de España y Europa (OpenStreetMap: maxheight,
maxweight, maxwidth, maxlength), para avisar a las autocaravanas de los pasos por los que no caben.

Escribe salida/restricciones.json.gz (versión «poi»): {"por_pais": {"FR": [[tipo, valor, lat, lon, lat, lon…], …]}}
  tipo: h altura (m), w peso (t), a anchura (m), l longitud (m)
Solo lo que afecta a una autocaravana: altura de menos de 4 m, peso de menos de 7,5 t, anchura de menos de 2,6 m y
longitud de menos de 12 m. Las vías largas van con varios puntos (uno cada ~100 m) para casarlas con la ruta.

Datos © colaboradores de OpenStreetMap (ODbL).
"""
import gzip
import json
import math
import os
import re
import sys
import time

import recolector as R
from europa_poi import PAISES, overpass

SALIDA = "salida/restricciones.json.gz"
TOPES = {"maxheight": ("h", 4.0), "maxweight": ("w", 7.5), "maxwidth": ("a", 2.6), "maxlength": ("l", 12.0)}


def consulta(pais: str) -> str:
    # (en el Reino Unido muchas alturas van en pies: «13'6"»; ahí sin filtrar por número)
    filtro = lambda k, tope: "" if pais == "GB" and k == "maxheight" else f'(if: number(t["{k}"]) < {tope})'
    partes = "\n".join(f'  way["highway"]["{k}"]{filtro(k, t)}(area.p);' for k, (_, t) in TOPES.items())
    return f"""
[out:json][timeout:280];
area["ISO3166-1"="{pais}"]["admin_level"="2"]->.p;
(
{partes}
  node["maxheight"](if: number(t["maxheight"]) < 4.0)(area.p);
);
out geom tags;
"""


def valor(k: str, v: str):
    """«3.5», «3,5 m», «11'6"», «3500 kg», «7.5 t» → metros o toneladas; None si no se entiende."""
    if not v:
        return None
    v = v.strip().lower().replace(",", ".")
    if v in ("default", "none", "below_default", "no_sign", "unsigned"):
        return None
    m = re.match(r"^(\d+)\s*'\s*(\d+(?:\.\d+)?)?\s*(?:\"|'')?$", v)
    if m and k != "maxweight":
        return round(int(m.group(1)) * 0.3048 + float(m.group(2) or 0) * 0.0254, 2)
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(m|t|kg|ft|st)?$", v)
    if not m:
        return None
    n, u = float(m.group(1)), m.group(2)
    if u == "kg":
        n /= 1000
    elif u == "ft":
        n *= 0.3048
    elif u == "st":
        n *= 0.907
    return round(n, 2)


def muestras(geom: list[dict], paso_m: float = 100.0) -> list[float]:
    """Puntos de la vía cada ~100 m (como mucho 30): lat, lon, lat, lon…"""
    pts = [(g["lat"], g["lon"]) for g in geom if g]
    if not pts:
        return []
    out = [pts[0]]
    acum = 0.0
    for a, b in zip(pts, pts[1:]):
        acum += R.distancia(a[0], a[1], b[0], b[1])
        if acum >= paso_m:
            out.append(b)
            acum = 0.0
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    if len(out) > 30:
        k = math.ceil(len(out) / 30)
        out = out[::k] + [out[-1]]
    return [round(x, 5) for p in out for x in p]


def de_pais(pais: str) -> list[list]:
    d = overpass(consulta(pais))
    out = []
    for e in d.get("elements", []):
        t = e.get("tags") or {}
        if e["type"] == "node":
            geom = [{"lat": e.get("lat"), "lon": e.get("lon")}] if e.get("lat") is not None else []
        else:
            geom = e.get("geometry") or []
        pts = muestras(geom)
        if not pts:
            continue
        for k, (tipo, tope) in TOPES.items():
            v = valor(k, t.get(k, ""))
            if v is not None and 0 < v < tope:
                out.append([tipo, v] + pts)
    return out


def main() -> int:
    previo = {}
    try:
        previo = json.load(gzip.open(SALIDA, "rt", encoding="utf-8")).get("por_pais", {})
    except (OSError, ValueError):
        pass
    todo, estado = {}, {}
    for pais in PAISES:
        try:
            l = de_pais(pais)
            if len(l) < 0.5 * len(previo.get(pais, [])):
                raise RuntimeError(f"solo {len(l)} (antes {len(previo[pais])})")
            estado[pais] = f"ok · {len(l)}"
        except Exception as e:  # noqa: BLE001
            l = previo.get(pais, [])
            estado[pais] = f"error ({e}); se mantienen {len(l)}"
        print(pais, estado[pais], flush=True)
        todo[pais] = l
        time.sleep(5)
    if not any(todo.values()):
        return 1
    os.makedirs("salida", exist_ok=True)
    with gzip.open(SALIDA + ".tmp", "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump({"version": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()), "fuentes": estado,
                   "leyenda": "tipo (h altura m, w peso t, a anchura m, l longitud m), valor, lat, lon, lat, lon…",
                   "atribucion": "© colaboradores de OpenStreetMap", "por_pais": todo}, f, separators=(",", ":"))
    os.replace(SALIDA + ".tmp", SALIDA)
    print(sum(len(v) for v in todo.values()), "restricciones,", f"{os.path.getsize(SALIDA) / 1e6:.1f} MB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
