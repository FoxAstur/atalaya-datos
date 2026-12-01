#!/usr/bin/env python3
"""
La ficha de un mapa sin conexión de un país (mapas_europa.yml): partes publicadas, tamaño, huella y lo que cubre (el
contorno de Geofabrik simplificado, para que la app sepa si estás dentro sin cargar el mapa).

uso: mapas_ficha.py XX contorno.poly URL_BASE salida.json parte1 [parte2 …]
"""
import datetime
import hashlib
import json
import os
import struct
import sys


def leer_poly(ruta):
    """Los anillos exteriores de un .poly de Osmosis/Geofabrik: [[(lon, lat), …], …] (los huecos, «!…», fuera)."""
    anillos, actual, hueco = [], None, False
    with open(ruta) as f:
        next(f)  # nombre
        for linea in f:
            t = linea.strip()
            if not t:
                continue
            if t == "END":
                if actual is not None:
                    if not hueco and len(actual) >= 3:
                        anillos.append(actual)
                    actual = None
                continue
            if actual is None:
                hueco = t.startswith("!")
                actual = []
                continue
            x, y = t.split()[:2]
            actual.append((float(x), float(y)))
    return anillos


def simplificar(pts, tol):
    """Douglas-Peucker en grados."""
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    pila = [(0, len(pts) - 1)]
    while pila:
        a, b = pila.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        peor, ip = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            if l2 == 0:
                d = ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
                d = ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5
            if d > peor:
                peor, ip = d, i
        if peor > tol:
            keep[ip] = True
            pila += [(a, ip), (ip, b)]
    return [p for p, k in zip(pts, keep) if k]


def caja_pmtiles(ruta):
    """(oeste, sur, este, norte) de la cabecera de un PMTiles v3."""
    with open(ruta, "rb") as f:
        h = f.read(127)
    assert h[:7] == b"PMTiles", ruta
    o, s, e, n = struct.unpack_from("<iiii", h, 102)
    return [o / 1e7, s / 1e7, e / 1e7, n / 1e7]


def main():
    pais, poly, base, salida, partes = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
    sha = hashlib.sha256()
    total = 0
    for p in partes:
        with open(p, "rb") as f:
            while True:
                b = f.read(1 << 22)
                if not b:
                    break
                sha.update(b)
                total += len(b)
    # el contorno, con unos cientos de metros de margen de error (la frontera exacta no hace falta)
    anillos = []
    for a in leer_poly(poly):
        s = simplificar(a, 0.005)
        if len(s) >= 4:
            anillos.append([[round(x, 4), round(y, 4)] for x, y in s])
    ficha = {
        "id": pais.lower(), "pais": pais, "bytes": total, "sha256": sha.hexdigest(),
        "fecha": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M"),
        "partes": [{"url": base + os.path.basename(p), "bytes": os.path.getsize(p)} for p in partes],
        "caja": caja_pmtiles(partes[0]),
        "contorno": anillos,
    }
    json.dump(ficha, open(salida, "w"), separators=(",", ":"))
    print(f"{pais}: {total / 1e6:.0f} MB en {len(partes)} parte(s), contorno de {sum(len(a) for a in anillos)} puntos")


if __name__ == "__main__":
    main()
