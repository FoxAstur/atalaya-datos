#!/usr/bin/env python3
"""
Junta las teselas de la red viaria hechas por zonas (red_compacta.py sobre cada extracto de Geofabrik) y las
reparte por países para la app.

uso: red_unir.py ENTRADAS SALIDA [FIJAS]
  FIJAS:    (opcional) carpeta con teselas *.bin que se publican tal cual en vez de las recién hechas: las de la
            frontera con los países que no se renuevan (red_frontera.py)
  ENTRADAS: una carpeta con una subcarpeta por zona; cada una con sus *.bin y un fichero «pais» (ES, FR…)
  SALIDA:   teselas/ (todas, ya juntas), red-XX.zip por país, red.zip + indice.json (España, Portugal y
            Andorra, como siempre: las versiones viejas de la app siguen bajándolo) y paises.json:
            {"version": 1, "tam": 0.25, "paises": {"FR": {"zip": "red-FR.zip", "b": bytes, "h": "…",
                                                         "teselas": {"fila_col": "hash"}}}}

Una vía que cruza de una zona a otra viene en los dos extractos: se queda una, con los vértices de las dos (cada
zona conserva los cruces con sus calles; al simplificar, la otra pudo quitarlos).
"""
import gzip
import hashlib
import json
import math
import os
import sys
import zipfile
from collections import defaultdict

from red_compacta import TAM, codificar, decodificar

IBERIA = {"ES", "PT", "AD"}


def _dist_seg(p, a, b):
    """Distancia (en 1e-5 grados, a escala) del punto p al segmento ab."""
    k = math.cos(math.radians(p[0] / 1e5))
    py, px = p[0], p[1] * k
    ay, ax = a[0], a[1] * k
    by, bx = b[0], b[1] * k
    dy, dx = by - ay, bx - ax
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def unir_puntos(a, b):
    """Dos simplificaciones de la misma vía (mismos extremos): la de b con los vértices que solo tiene a."""
    if a == b:
        return a
    # una vía cerrada (rotonda: empieza y acaba en el mismo punto) o con puntos repetidos: sin mezclar, la más detallada
    if len(set(a)) != len(a) or len(set(b)) != len(b):
        return a if len(a) > len(b) else b
    try:
        return _unir(a, b)
    except Exception:  # noqa: BLE001
        return a if len(a) > len(b) else b


def _unir(a, b):
    en_b = set(b)
    r = list(b)
    pos = {q: i for i, q in enumerate(r)}
    ancla = 0
    for ia, q in enumerate(a):
        if q in en_b:
            ancla = max(ancla, pos.get(q, ancla))
            continue
        # el siguiente punto de a que también está en b marca hasta dónde buscar
        fin = len(r) - 1
        for q2 in a[ia + 1:]:
            if q2 in en_b:
                fin = min(len(r) - 1, max(ancla + 1, pos[q2]))
                break
        mejor, ins = None, ancla + 1
        for j in range(ancla, fin):
            d = _dist_seg(q, r[j], r[j + 1])
            if mejor is None or d < mejor:
                mejor, ins = d, j + 1
        r.insert(ins, q)
        pos = {p: i for i, p in enumerate(r)}
        ancla = ins
    return r


def juntar(listas):
    """Las vías de una tesela venidas de varias zonas, sin repetir."""
    if len(listas) == 1:
        return listas[0]
    por_clave = {}   # clave → (índice de la lista de la que vino, vía)
    orden = []
    for li, vias in enumerate(listas):
        for v in vias:
            flags, v1, v2, origen, ref, pts = v
            clave = (flags & 15, pts[0], pts[-1], ref)
            ya = por_clave.get(clave)
            if ya is not None and ya[0] == li:
                # dos vías distintas de la misma zona con los mismos extremos (p. ej. dos calles entre los mismos cruces)
                clave = clave + (len(orden),)
                ya = None
            if ya is None:
                por_clave[clave] = (li, v)
                orden.append(clave)
            elif ya[1][5] != pts:
                # la misma vía en dos zonas: los vértices de las dos; el límite con señal manda sobre el genérico
                w = ya[1]
                mejor = w if (w[3] or 9) <= (origen or 9) else v
                por_clave[clave] = (ya[0], (mejor[0], mejor[1], mejor[2], mejor[3], mejor[4], unir_puntos(pts, w[5])))
    return [por_clave[c][1] for c in orden]


def main():
    entradas, salida = sys.argv[1], sys.argv[2]
    fijas = sys.argv[3] if len(sys.argv) > 3 else None
    zonas = sorted(d for d in os.listdir(entradas) if os.path.isdir(os.path.join(entradas, d)))
    de_tesela = defaultdict(list)       # "f_c" → [carpeta de zona]
    paises_de = defaultdict(set)        # "f_c" → {país}
    for z in zonas:
        ruta = os.path.join(entradas, z)
        pais = open(os.path.join(ruta, "pais")).read().strip()
        for f in os.listdir(ruta):
            if f.endswith(".bin"):
                k = f[:-4]
                de_tesela[k].append(ruta)
                paises_de[k].add(pais)
    print(f"{len(zonas)} zonas, {len(de_tesela)} teselas", flush=True)

    dir_t = os.path.join(salida, "teselas")
    os.makedirs(dir_t, exist_ok=True)
    hashes, info = {}, {}
    for k, rutas in sorted(de_tesela.items()):
        fi, co = map(int, k.split("_"))
        fija = os.path.join(fijas, k + ".bin") if fijas else None
        if fija and os.path.exists(fija):
            datos = open(fija, "rb").read()
            nv = None
        elif len(rutas) == 1:
            datos = open(os.path.join(rutas[0], k + ".bin"), "rb").read()
            nv = None
        else:
            listas = [decodificar(fi, co, gzip.decompress(open(os.path.join(r, k + ".bin"), "rb").read())) for r in rutas]
            vias = juntar(listas)
            nv = len(vias)
            datos = gzip.compress(bytes(codificar(fi, co, vias)), 9, mtime=0)
        with open(os.path.join(dir_t, k + ".bin"), "wb") as g:
            g.write(datos)
        h = hashlib.sha1(datos).hexdigest()[:12]
        hashes[k] = h
        if nv is None:
            nv = len(decodificar(fi, co, gzip.decompress(datos)))
        info[k] = {"b": len(datos), "v": nv, "h": h}

    # por país
    teselas_de = defaultdict(list)
    for k, ps in paises_de.items():
        for p in ps:
            teselas_de[p].append(k)
    paises = {}
    for p, ks in sorted(teselas_de.items()):
        nombre = f"red-{p}.zip"
        z = os.path.join(salida, nombre)
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
            for k in sorted(ks):
                zi = zipfile.ZipInfo(k + ".bin", (2020, 1, 1, 0, 0, 0))
                zf.writestr(zi, open(os.path.join(dir_t, k + ".bin"), "rb").read())
        dz = open(z, "rb").read()
        paises[p] = {"zip": nombre, "b": len(dz), "h": hashlib.sha1(dz).hexdigest()[:12],
                     "teselas": {k: hashes[k] for k in sorted(ks)}}
        print(f"{p}: {len(ks)} teselas, {len(dz) / 1e6:.1f} MB", flush=True)
    json.dump({"version": 1, "tam": TAM, "paises": paises}, open(os.path.join(salida, "paises.json"), "w"),
              separators=(",", ":"), sort_keys=True)

    # España y Portugal como siempre (red.zip con su indice.json)
    ib = sorted(k for k, ps in paises_de.items() if ps & IBERIA)
    indice = {"version": 1, "tam": TAM, "teselas": {k: info[k] for k in ib}}
    json.dump(indice, open(os.path.join(salida, "indice.json"), "w"), separators=(",", ":"), sort_keys=True)
    with zipfile.ZipFile(os.path.join(salida, "red.zip"), "w", zipfile.ZIP_STORED) as zf:
        for k in ib:
            zf.write(os.path.join(dir_t, k + ".bin"), k + ".bin")
        zf.write(os.path.join(salida, "indice.json"), "indice.json")
    print(f"Iberia: {len(ib)} teselas", flush=True)


if __name__ == "__main__":
    main()
