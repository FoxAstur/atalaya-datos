#!/usr/bin/env python3
"""
Red viaria compacta para la app (versión 3): saber por qué carretera vas y su límite de velocidad.

Lee red/vias.geojsonseq (OpenStreetMap vía Geofabrik, ver recolectar.yml) y escribe teselas de 0,25° en
datos/red/<fila>_<columna>.bin (binario comprimido con gzip) y datos/red/indice.json.

Formato de cada tesela (todo en enteros "varint" sin signo; los con signo, en zigzag):
  "ATR1"
  nº de textos, y cada texto: longitud + UTF-8           (referencias de carretera: "A-7", "CV-35"...)
  nº de vías, y cada vía:
    clase (0-13, ver CLASES) | 16 si sentido único | 32 si túnel | 64 si glorieta
    límite en el sentido del dibujo (km/h; 0 = sin dato)
    límite en el sentido contrario (km/h; 0 = sin dato)
    origen del límite: 0 sin dato, 1 señal (maxspeed numérico), 2 por tipo de zona (ES:urban, ES:rural...),
                       3 genérico por el tipo de vía (autopista 120, calle de un carril por sentido 30...)
    referencia: 0 = ninguna, si no índice + 1 en la tabla de textos
    nº de puntos; el primero en 1e-5 grados relativo a la esquina SO de la tesela; los demás, diferencia con el
    anterior (zigzag)
Los vértices que comparten dos o más vías (cruces) no se quitan al simplificar: la app los usa para saber qué
vías se tocan.
"""
import gzip
import hashlib
import json
import math
import os
import sys
from collections import defaultdict

ENTRADA = "red/vias.geojsonseq"
SALIDA = "datos/red"
TAM = 0.25           # grados por tesela
TOL_M = 2.5          # simplificación (Douglas-Peucker), metros
CLASES = ["motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary",
          "secondary_link", "tertiary", "tertiary_link", "unclassified", "residential", "living_street", "road"]

# Límites por tipo de zona (etiqueta maxspeed=XX:yyy o maxspeed:type / source:maxspeed)
ZONAS = {
    "ES:urban": 50, "ES:rural": 90, "ES:motorway": 120, "ES:trunk": 120, "ES:zone30": 30, "ES:zone20": 20,
    "ES:living_street": 20, "ES:zone10": 10,
    "PT:urban": 50, "PT:rural": 90, "PT:motorway": 120, "PT:trunk": 100,
    # Reino Unido: en millas (30, 60 y 70 mph)
    "GB:nsl_single": 97, "GB:nsl_dual": 113, "GB:motorway": 113, "GB:nsl_restricted": 48, "GB:urban": 48,
    "BE-VLG:rural": 70, "BE-WAL:rural": 90, "BE-BRU:rural": 70, "BE-VLG:urban": 50, "BE-WAL:urban": 50, "BE-BRU:urban": 30,
    "DE:motorway": 0, "AT:motorway": 130, "CH:motorway": 120, "NL:motorway": 100, "FR:motorway": 130, "IT:motorway": 130,
    "PL:motorway": 140, "PL:expressway": 120, "CZ:motorway": 130, "SK:motorway": 130, "HU:motorway": 130, "SI:motorway": 130,
    "HR:motorway": 130, "DK:motorway": 130, "SE:motorway": 110, "NO:motorway": 110, "FI:motorway": 120, "IE:motorway": 120,
    "RO:motorway": 130, "BG:motorway": 140, "GR:motorway": 130, "RS:motorway": 130, "LT:motorway": 130, "LV:motorway": 110,
    "EE:motorway": 110, "LU:motorway": 130, "BE:motorway": 120, "IE:national": 100, "IE:regional": 80, "IE:local": 80,
}
# lo genérico de cada país (turismo): ciudad, fuera de poblado y autopista (0 = sin límite general o no se sabe)
GENERICO = {
    "ES": (50, 90, 120), "PT": (50, 90, 120), "AD": (50, 90, 0), "FR": (50, 80, 130), "IT": (50, 90, 130), "DE": (50, 100, 0),
    "CH": (50, 80, 120), "LI": (50, 80, 0), "AT": (50, 100, 130), "BE": (50, 70, 120), "NL": (50, 80, 100), "LU": (50, 90, 130),
    "MC": (50, 50, 0), "SI": (50, 90, 130), "HR": (50, 90, 130), "CZ": (50, 90, 130), "SK": (50, 90, 130), "HU": (50, 90, 130),
    "PL": (50, 90, 140), "RO": (50, 90, 130), "RS": (50, 80, 130), "BG": (50, 90, 140), "GR": (50, 90, 130), "AL": (40, 80, 110),
    "BA": (50, 80, 130), "ME": (50, 80, 130), "MK": (50, 80, 130), "XK": (50, 80, 130), "GB": (48, 97, 113), "IE": (50, 80, 120),
    "DK": (50, 80, 130), "SE": (50, 70, 110), "NO": (50, 80, 110), "FI": (50, 80, 120), "EE": (50, 90, 110), "LV": (50, 90, 110),
    "LT": (50, 90, 130), "IS": (50, 90, 0), "CY": (50, 80, 100), "MT": (50, 80, 0), "SM": (50, 70, 0), "VA": (30, 30, 0),
}


def zona_generica(v):
    """«FR:urban», «DE:rural», «IT:motorway», «XX:zone30»… → km/h con lo genérico de su país (0 si no se sabe)."""
    if ":" not in v:
        return 0
    pais, tipo = v.split(":", 1)
    pais = pais.split("-")[0].upper()
    tipo = tipo.lower()
    if tipo.startswith("zone") and tipo[4:].isdigit():
        return int(tipo[4:])
    if tipo in ("living_street", "walk"):
        return 20
    g = GENERICO.get(pais)
    if not g:
        return 0
    return {"urban": g[0], "rural": g[1], "motorway": g[2]}.get(tipo, 0)


def solo_bus(p):
    """¿Calle cerrada al tráfico salvo autobús, taxi o servicio público?"""
    cerrada = p.get("access") in ("no", "private") or p.get("motor_vehicle") in ("no", "private") or p.get("motorcar") == "no"
    return cerrada and any(p.get(k) in ("yes", "designated") for k in ("bus", "psv", "taxi"))


def a_kmh(v):
    """'50' → (50, 1); 'ES:urban' → (50, 2); '30 mph' → km/h; 'none'/'walk'/basura → (0, 0)."""
    if not v:
        return 0, 0
    v = v.strip().split(";")[0].strip()
    if v in ZONAS:
        return (ZONAS[v], 2) if ZONAS[v] else (0, 0)
    if ":" in v:
        z = zona_generica(v)
        return (z, 2) if z else (0, 0)
    try:
        if v.endswith("mph"):
            return round(float(v[:-3]) * 1.609), 1
        n = int(float(v))
        return (n, 1) if 5 <= n <= 150 else (0, 0)
    except ValueError:
        return 0, 0


def limites(p):
    base, org = a_kmh(p.get("maxspeed"))
    if not base:
        for k in ("maxspeed:type", "source:maxspeed", "zone:maxspeed"):
            base, org = a_kmh(p.get(k))
            if base:
                org = 2
                break
    fw, o1 = a_kmh(p.get("maxspeed:forward"))
    bw, o2 = a_kmh(p.get("maxspeed:backward"))
    adelante = fw or base
    atras = bw or base
    origen = 1 if (o1 == 1 or o2 == 1 or org == 1) else (2 if (adelante or atras) else 0)
    return adelante, atras, origen


def generico(pais, clase, unico, carriles):
    """Límite genérico (sin señal) para un turismo, solo donde la ley no deja dudas; 0 si no se sabe."""
    if clase == "motorway":
        return GENERICO.get(pais, (0, 0, 0))[2]
    if clase == "living_street":
        return 20
    if clase == "residential":
        if pais not in ("ES",):
            return 50 if pais in ("PT", "IT", "FR", "AT", "BE", "NL", "LU", "PL", "CZ", "SK", "HU", "SI", "HR", "RO", "DK", "IE") else 0
        # España (RGC art. 50): 50 con dos o más carriles por sentido; 30 con uno
        por_sentido = carriles if unico else carriles // 2
        return 50 if por_sentido >= 2 else 30
    return 0


def zz(n):
    return (n << 1) ^ (n >> 63)


def varint(n, out):
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def dp(pts, fijos, tol):
    """Douglas-Peucker en metros sobre (lat, lon) en 1e-5 grados; no quita los índices de [fijos]."""
    if len(pts) <= 2:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    for i in fijos:
        keep[i] = True
    ky = 1.1132
    kx = 1.1132 * math.cos(math.radians(pts[0][0] / 1e5))
    tramos = [i for i, k in enumerate(keep) if k]
    pila = list(zip(tramos, tramos[1:]))
    while pila:
        a, b = pila.pop()
        if b - a < 2:
            continue
        ay, ax = pts[a][0] * ky, pts[a][1] * kx
        by, bx = pts[b][0] * ky, pts[b][1] * kx
        dy, dx = by - ay, bx - ax
        l2 = dx * dx + dy * dy
        peor, ip = -1.0, -1
        for i in range(a + 1, b):
            py, px = pts[i][0] * ky, pts[i][1] * kx
            if l2 == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
                d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > peor:
                peor, ip = d, i
        if peor > tol:
            keep[ip] = True
            pila.append((a, ip))
            pila.append((ip, b))
    return [p for p, k in zip(pts, keep) if k]


def codificar(fi, co, vias):
    """Una tesela en ATR1 (sin comprimir); vias = [(flags, v1, v2, origen, ref, [(lat, lon) en 1e-5 grados])]."""
    out = bytearray(b"ATR1")
    refs = sorted({v[4] for v in vias if v[4]})
    pos = {r: i + 1 for i, r in enumerate(refs)}
    varint(len(refs), out)
    for r in refs:
        b = r.encode("utf-8")
        varint(len(b), out)
        out += b
    varint(len(vias), out)
    oy, ox = round(fi * TAM * 1e5), round(co * TAM * 1e5)
    for flags, v1, v2, origen, ref, pts in vias:
        varint(flags, out)
        varint(v1, out)
        varint(v2, out)
        varint(origen, out)
        varint(pos.get(ref, 0), out)
        varint(len(pts), out)
        py, px = oy, ox
        for y, x in pts:
            varint(zz(y - py), out)
            varint(zz(x - px), out)
            py, px = y, x
    return out


def decodificar(fi, co, datos):
    """Lo contrario de codificar (datos sin comprimir)."""
    assert datos[:4] == b"ATR1"
    i = 4

    def leer():
        nonlocal i
        n = s = 0
        while True:
            b = datos[i]
            i += 1
            n |= (b & 0x7F) << s
            if b < 0x80:
                return n
            s += 7

    def unzz(n):
        return (n >> 1) ^ -(n & 1)

    refs = []
    for _ in range(leer()):
        n = leer()
        refs.append(bytes(datos[i:i + n]).decode("utf-8"))
        i += n
    vias = []
    oy, ox = round(fi * TAM * 1e5), round(co * TAM * 1e5)
    for _ in range(leer()):
        flags, v1, v2, origen, r = leer(), leer(), leer(), leer(), leer()
        pts = []
        py, px = oy, ox
        for _ in range(leer()):
            py += unzz(leer())
            px += unzz(leer())
            pts.append((py, px))
        vias.append((flags, v1, v2, origen, refs[r - 1] if r else "", pts))
    return vias


def main():
    # uso: red_compacta.py SALIDA ES=ruta PT=ruta ...   (o sin argumentos: ES=red/vias.geojsonseq)
    salida = sys.argv[1] if len(sys.argv) > 1 else SALIDA
    entradas = [a.split("=", 1) for a in sys.argv[2:]] or [["ES", ENTRADA]]
    entradas = [(p, r) for p, r in entradas if os.path.exists(r)]
    if not entradas:
        print("sin red viaria; no se genera la red compacta")
        return

    def lineas():
        for pais, ruta in entradas:
            with open(ruta, encoding="utf-8") as f:
                for linea in f:
                    yield pais, linea

    # 1ª pasada: cuántas vías usan cada vértice (los cruces no se simplifican)
    usos = defaultdict(int)
    n = 0
    if True:
        for _, linea in lineas():
            g = json.loads(linea)
            cs = g["geometry"]["coordinates"]
            vistos = set()
            for x, y in cs:
                k = (round(y * 1e5), round(x * 1e5))
                if k not in vistos:
                    vistos.add(k)
                    usos[k] += 1
            n += 1
    cruces = {k for k, v in usos.items() if v >= 2}
    del usos
    print(f"{n} vías, {len(cruces)} cruces", flush=True)

    teselas = defaultdict(list)   # (fila, col) → [(flags, v1, v2, origen, ref, pts)]
    puntos_tot = 0
    if True:
        for pais, linea in lineas():
            g = json.loads(linea)
            p = g["properties"]
            clase = p.get("highway")
            if clase not in CLASES:
                continue
            # calles solo para bus o taxi (cerradas al resto): ni para guiar ni para emparejar
            if solo_bus(p):
                continue
            pts = []
            for x, y in g["geometry"]["coordinates"]:
                q = (round(y * 1e5), round(x * 1e5))
                if not pts or pts[-1] != q:
                    pts.append(q)
            if len(pts) < 2:
                continue
            ow = p.get("oneway")
            unico = ow in ("yes", "true", "1", "-1") or p.get("junction") in ("roundabout", "circular") or clase == "motorway"
            v1, v2, origen = limites(p)
            if not v1 and not v2:
                try:
                    carriles = int((p.get("lanes") or "1").split(";")[0])
                except ValueError:
                    carriles = 1
                v1 = v2 = generico(pais, clase, unico, carriles)
                origen = 3 if v1 else 0
            if ow == "-1":
                pts.reverse()
                v1, v2 = v2, v1
            fijos = [i for i, q in enumerate(pts) if q in cruces]
            pts = dp(pts, fijos, TOL_M)
            puntos_tot += len(pts)
            flags = CLASES.index(clase) | (16 if unico else 0) | (32 if p.get("tunnel") in ("yes", "building_passage", "avalanche_protector") else 0) \
                | (64 if p.get("junction") in ("roundabout", "circular") else 0)
            ref = (p.get("ref") or "").split(";")[0].strip()[:20]
            lat = [q[0] for q in pts]
            lon = [q[1] for q in pts]
            f0, f1 = math.floor(min(lat) / 1e5 / TAM), math.floor(max(lat) / 1e5 / TAM)
            c0, c1 = math.floor(min(lon) / 1e5 / TAM), math.floor(max(lon) / 1e5 / TAM)
            for fi in range(f0, f1 + 1):
                for co in range(c0, c1 + 1):
                    teselas[(fi, co)].append((flags, v1, v2, origen, ref, pts))
    os.makedirs(salida, exist_ok=True)
    for viejo in os.listdir(salida):
        if viejo.endswith(".bin"):
            os.remove(os.path.join(salida, viejo))
    indice = {}
    total = 0
    for (fi, co), vias in sorted(teselas.items()):
        out = codificar(fi, co, vias)
        nombre = f"{fi}_{co}.bin"
        datos = gzip.compress(bytes(out), 9, mtime=0)
        with open(os.path.join(salida, nombre), "wb") as g:
            g.write(datos)
        indice[f"{fi}_{co}"] = {"b": len(datos), "v": len(vias), "h": hashlib.sha1(datos).hexdigest()[:12]}
        total += len(datos)
    json.dump({"version": 1, "tam": TAM, "teselas": indice}, open(os.path.join(salida, "indice.json"), "w"),
              separators=(",", ":"), sort_keys=True)
    print(f"{len(indice)} teselas, {puntos_tot} puntos, {total / 1e6:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
