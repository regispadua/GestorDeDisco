# -*- coding: utf-8 -*-
"""Atualizações pelo GitHub e verificação de integridade dos downloads."""
import hashlib
import json
import os
import re
import urllib.error
import urllib.request

DEFAULT_REPO = "regispadua/GestorDeDisco"
API = "https://api.github.com/repos/{repo}/releases/latest"
UA = "GestorDeDisco-Updater/6.0"


def parse_version(text):
    nums = re.findall(r"\d+", str(text or ""))
    out = [int(n) for n in nums[:3]]
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def is_newer(latest, current):
    return parse_version(latest) > parse_version(current)


def check_latest(repo=DEFAULT_REPO, timeout=20):
    url = API.format(repo=repo)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code} ao consultar o GitHub."}
    except Exception as e:
        return {"ok": False, "error": f"Sem conexão com o GitHub: {e}"}
    assets = []
    for a in data.get("assets") or []:
        assets.append({
            "name": a.get("name"),
            "size": a.get("size"),
            "url": a.get("browser_download_url"),
            "digest": a.get("digest") or "",
        })
    return {
        "ok": True,
        "tag": data.get("tag_name") or "",
        "name": data.get("name") or "",
        "url": data.get("html_url") or "",
        "notes": data.get("body") or "",
        "published": data.get("published_at") or "",
        "assets": assets,
        "prerelease": bool(data.get("prerelease")),
    }


def expected_sha256(notes, asset_name):
    """Extrai o SHA256 do corpo da release, na linha que cita o arquivo."""
    if not notes:
        return ""
    for line in notes.splitlines():
        if asset_name and asset_name in line:
            m = re.search(r"\b([a-fA-F0-9]{64})\b", line)
            if m:
                return m.group(1).lower()
    m = re.search(r"([a-fA-F0-9]{64})", notes)
    return m.group(1).lower() if m else ""


def sha256_file(path, progress_cb=None):
    h = hashlib.sha256()
    total = max(1, os.path.getsize(path))
    done = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress_cb:
                progress_cb(min(100, int(done * 100 / total)))
    return h.hexdigest()


def download_asset(url, dest, progress_cb=None, cancel=None, timeout=60):
    """Baixa um asset com progresso e retorna (ok, mensagem)."""
    if not url:
        return False, "URL de download ausente."
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = dest + ".part"
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("Download cancelado.")
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb and total:
                    progress_cb(min(99, int(done * 100 / total)),
                                f"Baixando... {done / (1024 ** 2):.1f} de {total / (1024 ** 2):.1f} MB")
        os.replace(tmp, dest)
        if progress_cb:
            progress_cb(100, "Download concluído.")
        return True, dest
    except Exception as e:
        try:
            os.remove(tmp)
        except Exception:
            pass
        return False, str(e)


def find_asset(release, suffix):
    for a in release.get("assets") or []:
        if (a.get("name") or "").lower().endswith(suffix.lower()):
            return a
    return None
