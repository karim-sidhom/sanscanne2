#!/usr/bin/env python3
"""
Convertit la carte OpenStreetMap de la Tunisie (fichier Geofabrik .osm.pbf)
en un fichier rues.json pour l'application « Alerte trottoir ».

1) Téléchargez : https://download.geofabrik.de/africa/tunisia-latest.osm.pbf
2) Installez :   pip install osmium
3) Lancez :      python convertir_tunisie.py tunisia-latest.osm.pbf
                 python convertir_tunisie.py tunisia-latest.osm.pbf --zone grand-tunis
                 python convertir_tunisie.py tunisia-latest.osm.pbf --bbox 36.70,10.05,36.90,10.35
4) Placez rues.json à côté de index.html sur votre site (ou chargez-le avec le bouton 📂).

Format « safe-rues-2 » (compact) :
  cells["i_j"] = [ [tagIdx, [dLat,dLon,...], [pos,jid,...]], ... ]
  - coordonnées en micro-degrés, la 1re relative au coin sud-ouest de la cellule, les suivantes en différences
  - pos,jid : position d'un nœud de carrefour dans la rue et son identifiant local
"""
import argparse, json, math, os, sys, time
from collections import defaultdict

try:
    import osmium
except ImportError:
    sys.exit("Installez d'abord pyosmium :  pip install osmium")

CELL = 0.002              # doit être identique à CELL dans index.html
CELL_U = 2000             # CELL en micro-degrés
BAD = {"footway", "path", "steps", "cycleway", "pedestrian", "corridor", "bridleway",
       "elevator", "proximity", "construction", "raceway", "platform"}
TK = ['highway', 'width', 'width:carriageway', 'est_width', 'lanes', 'oneway', 'junction',
      'parking:lane:both', 'parking:lane:left', 'parking:lane:right',
      'parking:both', 'parking:left', 'parking:right']

# zones approximatives (sud, ouest, nord, est)
ZONES = {
    "tunisie":     (30.20, 7.50, 37.60, 11.70),
    "grand-tunis": (36.60, 9.90, 37.00, 10.45),   # Tunis, Ariana, Ben Arous, Manouba
    "bizerte":     (37.10, 9.70, 37.35, 10.00),
    "nabeul":      (36.35, 10.55, 36.55, 10.80),  # Nabeul, Hammamet
    "sousse":      (35.75, 10.50, 35.92, 10.70),
    "monastir":    (35.60, 10.70, 35.82, 10.90),
    "mahdia":      (35.45, 10.95, 35.55, 11.10),
    "sfax":        (34.65, 10.60, 34.85, 10.85),
    "kairouan":    (35.62, 10.02, 35.73, 10.15),
    "gabes":       (33.83, 9.98, 33.95, 10.15),
    "djerba":      (33.62, 10.70, 33.95, 11.10),
    "gafsa":       (34.38, 8.72, 34.46, 8.85),
    "tozeur":      (33.88, 8.08, 33.96, 8.18),
    "beja":        (36.70, 9.15, 36.76, 9.22),
    "jendouba":    (36.47, 8.74, 36.53, 8.82),
    "kasserine":   (35.14, 8.79, 35.20, 8.88),
    "medenine":    (33.32, 10.45, 33.38, 10.53),
}


class Roads(osmium.SimpleHandler):
    def __init__(self, bbox):
        super().__init__()
        self.S, self.W, self.N, self.E = bbox
        self.ways = []   # (node_ids, [(lat_u, lon_u)], tags_dict)

    def way(self, w):
        t = w.tags
        hw = t.get("highway")
        if not hw or hw in BAD or t.get("area") == "yes" or t.get("tunnel") == "yes":
            return
        ids, pts = [], []
        try:
            for n in w.nodes:
                ids.append(n.ref)
                pts.append((round(n.lat * 1e6), round(n.lon * 1e6)))
        except osmium.InvalidLocationError:
            return
        if len(pts) < 2:
            return
        la = [p[0] for p in pts]; lo = [p[1] for p in pts]
        if max(la) < self.S * 1e6 or min(la) > self.N * 1e6 or max(lo) < self.W * 1e6 or min(lo) > self.E * 1e6:
            return
        self.ways.append((ids, pts, {k: t.get(k) for k in TK if k in t}))


def cells_of_segment(a, b):
    """Cellules touchées par le segment a-b (cellules de son rectangle englobant)."""
    i0 = math.floor(min(a[0], b[0]) / CELL_U); i1 = math.floor(max(a[0], b[0]) / CELL_U)
    j0 = math.floor(min(a[1], b[1]) / CELL_U); j1 = math.floor(max(a[1], b[1]) / CELL_U)
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            yield i, j


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pbf", help="fichier .osm.pbf (ou .osm) de Geofabrik")
    ap.add_argument("--zone", default="tunisie", choices=sorted(ZONES), help="zone à extraire (défaut : toute la Tunisie)")
    ap.add_argument("--bbox", help="zone personnalisée : sud,ouest,nord,est (ex. 36.70,10.05,36.90,10.35)")
    ap.add_argument("-o", "--out", default="rues.json")
    ap.add_argument("--morceaux", action="store_true",
                    help="découper en petits fichiers (dossier rues/ + rues-index.json) pour toute la Tunisie")
    ap.add_argument("--taille", type=float, default=6.0, help="taille visée d'un morceau en Mo (défaut 6)")
    a = ap.parse_args()

    bbox = tuple(float(x) for x in a.bbox.split(",")) if a.bbox else ZONES[a.zone]
    if len(bbox) != 4:
        sys.exit("--bbox doit contenir 4 nombres : sud,ouest,nord,est")
    t0 = time.time()
    print(f"Lecture de {a.pbf} … zone {bbox}")
    h = Roads(bbox)
    h.apply_file(a.pbf, locations=True, idx="flex_mem")
    print(f"  {len(h.ways)} rues gardées ({time.time()-t0:.0f} s)")

    S, W, N, E = (round(v * 1e6) for v in bbox)
    tag_index, tags = {}, []
    # cellule -> liste de morceaux (ids, pts, tagIdx)
    pieces = defaultdict(list)
    for ids, pts, tg in h.ways:
        key = json.dumps(tg, sort_keys=True)
        ti = tag_index.get(key)
        if ti is None:
            ti = tag_index[key] = len(tags); tags.append(tg)
        segs = defaultdict(list)
        for k in range(len(pts) - 1):
            for c in cells_of_segment(pts[k], pts[k + 1]):
                segs[c].append(k)
        for c, ks in segs.items():
            i, j = c
            if i * CELL_U + CELL_U < S or i * CELL_U > N or j * CELL_U + CELL_U < W or j * CELL_U > E:
                continue
            # suites de segments consécutifs -> morceaux de rue
            start = prev = ks[0]
            for k in ks[1:] + [None]:
                if k is not None and k == prev + 1:
                    prev = k; continue
                pieces[c].append((ids[start:prev + 2], pts[start:prev + 2], ti))
                if k is not None:
                    start = prev = k

    cells = {}
    n_pts = 0
    for (i, j), lst in pieces.items():
        cnt = defaultdict(int)
        for ids, _, _ in lst:
            for nid in ids:
                cnt[nid] += 1
        local, out = {}, []
        oy, ox = i * CELL_U, j * CELL_U
        for ids, pts, ti in lst:
            flat, py, px = [], oy, ox
            for (y, x) in pts:
                flat += [y - py, x - px]; py, px = y, x
            jn = []
            for p, nid in enumerate(ids):
                if cnt[nid] >= 2:
                    jn += [p, local.setdefault(nid, len(local) + 1)]
            out.append([ti, flat, jn] if jn else [ti, flat])
            n_pts += len(pts)
        cells[f"{i}_{j}"] = out

    if a.morceaux:
        return write_pieces(cells, tags, a, t0)

    doc = {
        "format": "safe-rues-2",
        "source": "© OpenStreetMap contributors (ODbL) — Geofabrik",
        "date": time.strftime("%Y-%m-%d"),
        "cell": CELL,
        "regions": [list(bbox)],
        "tags": tags,
        "cells": cells,
    }
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    mb = os.path.getsize(a.out) / 1e6
    print(f"✅ {a.out} : {len(cells)} zones, {n_pts} points, {mb:.1f} Mo ({time.time()-t0:.0f} s)")
    if mb > 60:
        print("⚠️  Fichier gros pour un téléphone : utilisez plutôt --zone (ex. --zone grand-tunis).")


TILE = 125  # cellules par carreau (125 x 0.002° = 0.25°)


def write_pieces(cells, tags, a, t0):
    """Regroupe les cellules par carreaux de 0,25°, puis les carreaux en fichiers d'environ --taille Mo."""
    tiles = defaultdict(dict)
    for k, v in cells.items():
        i, j = (int(x) for x in k.split("_"))
        tiles[(i // TILE, j // TILE)][k] = v
    # ordre en serpentin : des carreaux voisins vont dans le même fichier
    order = sorted(tiles, key=lambda t: (t[0], t[1] if t[0] % 2 == 0 else -t[1]))
    groups, cur, size = [], [], 0
    lim = a.taille * 1e6
    for t in order:
        sz = len(json.dumps(tiles[t], separators=(",", ":")))
        if cur and size + sz > lim:
            groups.append(cur); cur, size = [], 0
        cur.append(t); size += sz
    if cur:
        groups.append(cur)

    os.makedirs("rues", exist_ok=True)
    for f in os.listdir("rues"):
        if f.startswith("rues-") and f.endswith(".json"):
            os.remove(os.path.join("rues", f))
    files, version = [], time.strftime("%Y%m%d%H%M%S")
    for n, g in enumerate(groups, 1):
        used, remap, cs, regions = {}, [], {}, []
        for t in g:
            S = t[0] * TILE * CELL; W = t[1] * TILE * CELL
            regions.append([round(S, 4), round(W, 4), round(S + TILE * CELL, 4), round(W + TILE * CELL, 4)])
            for k, ways in tiles[t].items():
                nw = []
                for w in ways:
                    ti = used.get(w[0])
                    if ti is None:
                        ti = used[w[0]] = len(remap); remap.append(tags[w[0]])
                    nw.append([ti] + w[1:])
                cs[k] = nw
        name = f"rues-{n:02d}.json"
        doc = {"format": "safe-rues-2", "source": "© OpenStreetMap contributors (ODbL) — Geofabrik",
               "version": version, "cell": CELL, "regions": regions, "tags": remap, "cells": cs}
        with open(os.path.join("rues", name), "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
        clat = sum(r[0] + r[2] for r in regions) / (2 * len(regions))
        clon = sum(r[1] + r[3] for r in regions) / (2 * len(regions))
        files.append({"f": "rues/" + name, "mo": round(os.path.getsize(os.path.join("rues", name)) / 1e6, 1),
                      "zones": len(cs), "centre": [round(clat, 3), round(clon, 3)]})
    idx = {"format": "safe-rues-index", "version": version, "date": time.strftime("%Y-%m-%d"),
           "source": "© OpenStreetMap contributors (ODbL) — Geofabrik", "files": files}
    with open("rues-index.json", "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1)
    tot = sum(x["mo"] for x in files)
    print(f"✅ {len(files)} morceaux dans le dossier rues/ ({tot:.0f} Mo au total, le plus gros {max(x['mo'] for x in files)} Mo)")
    print("   + rues-index.json  → mettez rues-index.json ET le dossier rues/ à côté de index.html")
    print(f"   ({time.time()-t0:.0f} s)")


if __name__ == "__main__":
    main()
