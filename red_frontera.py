#!/usr/bin/env python3
"""
Las teselas de la frontera con los países que esta vez no se renuevan (red.yml): porque solo toca Iberia (cada semana) o
porque ha fallado alguna de sus zonas.

Una tesela de la frontera lleva las calles de los dos lados y en el móvil es el mismo fichero para los dos países. Hecha
sin Francia le faltaría el lado francés, y a quien tenga España y Francia se le borraría (la de Francia no se vuelve a
bajar si no cambia). Así que esas salen, tal cual, del zip publicado del país que no se renueva: se hizo con los dos
lados, y así las dos copias son la misma.

uso: red_frontera.py VIEJO.json ZONAS FIJAS [ZIPS]
  VIEJO.json: el paises.json publicado
  ZONAS:      las zonas recién hechas (cada carpeta con sus *.bin y su «pais»)
  FIJAS:      donde se dejan las teselas que hay que publicar tal cual (red_unir.py)
  ZIPS:       carpeta para los red-XX.zip publicados (los que falten se bajan con gh)
"""
import hashlib
import json
import os
import subprocess
import sys
import zipfile


def main():
    viejo = json.load(open(sys.argv[1])).get("paises", {})
    zonas, fijas = sys.argv[2], sys.argv[3]
    zips = sys.argv[4] if len(sys.argv) > 4 else "publicado"
    os.makedirs(fijas, exist_ok=True)
    os.makedirs(zips, exist_ok=True)
    nuevos, teselas = set(), set()
    for z in os.listdir(zonas):
        d = os.path.join(zonas, z)
        nuevos.add(open(os.path.join(d, "pais")).read().strip())
        teselas |= {f[:-4] for f in os.listdir(d) if f.endswith(".bin")}
    hechas = set()
    for p in sorted(set(viejo) - nuevos):
        suyas = viejo[p]["teselas"]
        faltan = (teselas & set(suyas)) - hechas
        if not faltan:
            continue
        ruta = os.path.join(zips, f"red-{p}.zip")
        if not os.path.exists(ruta):
            subprocess.run(["gh", "release", "download", "red", "-p", f"red-{p}.zip", "-D", zips], check=True)
        with zipfile.ZipFile(ruta) as z:
            for k in sorted(faltan):
                datos = z.read(k + ".bin")
                if hashlib.sha1(datos).hexdigest()[:12] != suyas[k]:
                    sys.exit(f"la tesela {k} de red-{p}.zip no es la que dice paises.json")
                with open(os.path.join(fijas, k + ".bin"), "wb") as g:
                    g.write(datos)
                hechas.add(k)
        print(f"{p}: {len(faltan)} teselas de la frontera, las publicadas", flush=True)


if __name__ == "__main__":
    main()
