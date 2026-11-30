# -*- coding: utf-8 -*-
"""Fotos semelhantes por hash perceptual (dHash) com agrupamento por distancia.

Não usa nuvem: le as imagens localmente e agrupa versões parecidas (cópias
redimensionadas, prints, fotos em sequência) para o usuário decidir o que manter.
"""
import os

from PIL import Image, ImageOps

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
SKIP_DIRS = {"$recycle.bin", "system volume information", "windows.old", "node_modules", ".git"}


def dhash(path, size=8):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
        px = list(im.getdata())
    bits = 0
    for row in range(size):
        base = row * (size + 1)
        for col in range(size):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def _resolution(path):
    try:
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 0, 0


class BKTree:
    def __init__(self):
        self.root = None

    def add(self, h, idx):
        if self.root is None:
            self.root = [h, idx, {}]
            return
        node = self.root
        while True:
            dist = (h ^ node[0]).bit_count()
            child = node[2].get(dist)
            if child is None:
                node[2][dist] = [h, idx, {}]
                return
            node = child

    def search(self, h, max_dist):
        if self.root is None:
            return []
        found = []
        stack = [self.root]
        while stack:
            node = stack.pop()
            dist = (h ^ node[0]).bit_count()
            if dist <= max_dist:
                found.append(node[1])
            for d, child in node[2].items():
                if abs(d - dist) <= max_dist:
                    stack.append(child)
        return found


class _DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def scan_photos(root, threshold=6, progress_cb=None, cancel=None, max_files=200000):
    """Agrupa imagens semelhantes. Retorna lista de grupos (>= 2 arquivos)."""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return []
    items = []
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if cancel is not None and cancel.is_set():
                return []
            if os.path.splitext(name)[1].lower() not in PHOTO_EXTS:
                continue
            path = os.path.join(dirpath, name)
            try:
                if os.path.getsize(path) < 1024:
                    continue
                h = dhash(path)
                w, hgt = _resolution(path)
                items.append({"path": path, "hash": h, "size": os.path.getsize(path),
                              "w": w, "h": hgt})
            except Exception:
                continue
            seen += 1
            if progress_cb and seen % 25 == 0:
                progress_cb(seen, f"{seen} imagens analisadas...")
            if seen >= max_files:
                break
        if seen >= max_files:
            break
    if not items:
        return []
    dsu = _DSU(len(items))
    tree = BKTree()
    for i, it in enumerate(items):
        for j in tree.search(it["hash"], max(0, int(threshold))):
            dsu.union(i, j)
        tree.add(it["hash"], i)
        if progress_cb and i % 200 == 0:
            progress_cb(seen, f"Agrupando {i + 1} de {len(items)}...")
    groups = {}
    for i, it in enumerate(items):
        groups.setdefault(dsu.find(i), []).append(it)
    result = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda x: (-(x["w"] * x["h"]), -x["size"]))
        keeper = members[0]
        total = sum(m["size"] for m in members)
        result.append({
            "files": members,
            "keeper": keeper["path"],
            "count": len(members),
            "total_size": total,
            "wasted": max(0, total - keeper["size"]),
            "preview": keeper["path"],
        })
    result.sort(key=lambda g: -g["wasted"])
    return result
