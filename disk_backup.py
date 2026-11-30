# -*- coding: utf-8 -*-
"""Backup incremental com compressao, criptografia AES-GCM e verificação.

Cada execução gera uma parte .zip com apenas os arquivos novos/alterados.
O manifesto (manifest.json) guarda SHA-256, tamanho, data e a parte de cada
arquivo, permitindo verificar a integridade e restaurar itens individuais.
"""
import base64
import hashlib
import json
import os
import time
import zipfile

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    HAS_CRYPTO = True
except Exception:
    HAS_CRYPTO = False

MANIFEST = "manifest.json"
MAGIC = b"GDDENC1"
CHUNK = 1024 * 1024
ITERATIONS = 390000


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _safe_rel(rel):
    rel = str(rel).replace("\\", "/").strip("/")
    parts = rel.split("/")
    if not rel or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"Caminho inválido: {rel}")
    return rel


def _derive(password, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return kdf.derive(password.encode("utf-8"))


class _HashReader:
    def __init__(self, f):
        self.f = f
        self.h = hashlib.sha256()

    def read(self, n=-1):
        chunk = self.f.read(n)
        if chunk:
            self.h.update(chunk)
        return chunk


class _FileHashSink:
    def __init__(self, f):
        self.f = f
        self.h = hashlib.sha256()
        self.size = 0

    def write(self, data):
        self.h.update(data)
        self.size += len(data)
        return self.f.write(data)


def _encrypt_stream(src, dst, key, aad):
    nonce = os.urandom(12)
    dst.write(MAGIC)
    dst.write(nonce)
    aes = AESGCM(key)
    counter = 0
    while True:
        chunk = src.read(CHUNK)
        if not chunk:
            break
        n = nonce[:4] + counter.to_bytes(8, "big")
        ct = aes.encrypt(n, chunk, aad)
        dst.write(len(ct).to_bytes(4, "big"))
        dst.write(ct)
        counter += 1


def _decrypt_stream(src, dst, key, aad):
    magic = src.read(len(MAGIC))
    if magic != MAGIC:
        raise ValueError("Bloco criptografado inválido.")
    nonce = src.read(12)
    aes = AESGCM(key)
    counter = 0
    while True:
        head = src.read(4)
        if not head:
            break
        if len(head) != 4:
            raise ValueError("Bloco truncado.")
        size = int.from_bytes(head, "big")
        ct = src.read(size)
        if len(ct) != size:
            raise ValueError("Bloco truncado.")
        n = nonce[:4] + counter.to_bytes(8, "big")
        dst.write(aes.decrypt(n, ct, aad))
        counter += 1


def load_manifest(dest):
    path = os.path.join(dest, MANIFEST)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save_manifest(dest, manifest):
    path = os.path.join(dest, MANIFEST)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _part_path(dest, name):
    return os.path.join(dest, name)


def last_backup_info(dest):
    m = load_manifest(dest)
    if not m:
        return None
    files = m.get("files") or {}
    return {
        "dest": dest, "source": m.get("source"), "updated": m.get("updated"),
        "encrypted": bool(m.get("encrypted")), "files": len(files),
        "bytes": sum(int(v.get("size") or 0) for v in files.values()),
        "parts": len(m.get("parts") or []),
    }


def backup(source, dest, incremental=True, password="", progress_cb=None, cancel=None):
    """Cria backup. Retorna dict com resultado e estatisticas."""
    source = os.path.abspath(source)
    dest = os.path.abspath(dest)
    if not os.path.isdir(source):
        return {"ok": False, "error": "Pasta de origem inválida."}
    os.makedirs(dest, exist_ok=True)
    old = load_manifest(dest)
    if old and old.get("source") and os.path.normcase(old["source"]) != os.path.normcase(source) and incremental:
        return {"ok": False, "error": "O destino já pertence a outro backup. Use backup completo ou outra pasta."}
    encrypted = bool(password)
    if old and bool(old.get("encrypted")) != encrypted:
        return {"ok": False, "error": "Não e possível mudar a criptografia no mesmo destino. Use outra pasta."}
    if encrypted and not HAS_CRYPTO:
        return {"ok": False, "error": "Cryptography não instalada; não e possível criptografar."}
    salt = os.urandom(16) if encrypted else b""
    key = _derive(password, salt) if encrypted else None
    if not incremental or not old:
        manifest = {
            "version": 1, "source": source, "created": _now(), "updated": _now(),
            "encrypted": encrypted,
            "salt": base64.b64encode(salt).decode("ascii") if encrypted else "",
            "iterations": ITERATIONS if encrypted else 0,
            "parts": [], "files": {},
        }
    else:
        manifest = old
        manifest["encrypted"] = encrypted or bool(old.get("encrypted"))
        if encrypted:
            manifest["salt"] = base64.b64encode(salt).decode("ascii")
            manifest["iterations"] = ITERATIONS
    if manifest.get("encrypted") and not password:
        return {"ok": False, "error": "Este backup está criptografado. Informe a senha."}
    if manifest.get("encrypted") and password:
        try:
            salt = base64.b64decode(manifest.get("salt") or "")
            key = _derive(password, salt)
        except Exception:
            return {"ok": False, "error": "Senha/salt invalidos para este backup."}
    part_name = f"part-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000:06d}.zip"
    part_path = _part_path(dest, part_name)
    added = skipped = errors = 0
    bytes_added = 0
    total_seen = 0
    try:
        zf = zipfile.ZipFile(part_path, "w", zipfile.ZIP_STORED if manifest.get("encrypted") else zipfile.ZIP_DEFLATED,
                             compresslevel=6)
    except Exception as e:
        return {"ok": False, "error": f"Não foi possível criar a parte: {e}"}
    try:
        for dirpath, dirnames, filenames in os.walk(source):
            dirnames[:] = [d for d in dirnames if os.path.abspath(os.path.join(dirpath, d)) != dest]
            for name in filenames:
                if cancel is not None and cancel.is_set():
                    zf.close()
                    try:
                        os.remove(part_path)
                    except Exception:
                        pass
                    return {"ok": False, "error": "Backup cancelado.", "added": added, "skipped": skipped}
                full = os.path.join(dirpath, name)
                try:
                    rel = _safe_rel(os.path.relpath(full, source))
                except Exception:
                    continue
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if not os.path.isfile(full):
                    continue
                total_seen += 1
                prev = manifest["files"].get(rel)
                if incremental and prev and int(prev.get("size", -1)) == st.st_size \
                        and int(prev.get("mtime_ns", -1)) == st.st_mtime_ns:
                    skipped += 1
                    if progress_cb and total_seen % 100 == 0:
                        progress_cb(0, f"{total_seen} arquivos analisados...")
                    continue
                entry = "data/" + rel
                try:
                    with open(full, "rb") as src, zf.open(entry, "w") as out:
                        if manifest.get("encrypted"):
                            reader = _HashReader(src)
                            _encrypt_stream(reader, out, key, rel.encode("utf-8"))
                            h = reader.h
                        else:
                            h = hashlib.sha256()
                            while True:
                                chunk = src.read(CHUNK)
                                if not chunk:
                                    break
                                h.update(chunk)
                                out.write(chunk)
                    manifest["files"][rel] = {
                        "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                        "sha256": h.hexdigest(), "part": part_name, "entry": entry,
                    }
                    added += 1
                    bytes_added += st.st_size
                    if progress_cb:
                        progress_cb(0, f"Adicionando {added}: {rel[:70]}")
                except Exception as e:
                    errors += 1
                    if progress_cb:
                        progress_cb(0, f"Erro em {rel}: {e}")
        zf.close()
    except Exception as e:
        try:
            zf.close()
        except Exception:
            pass
        return {"ok": False, "error": str(e), "added": added, "skipped": skipped}
    if added == 0:
        try:
            os.remove(part_path)
        except Exception:
            pass
        if progress_cb:
            progress_cb(100, "Nenhum arquivo novo ou alterado.")
        return {"ok": True, "part": "", "added": 0, "skipped": skipped,
                "bytes_added": 0, "errors": errors, "manifest": manifest}
    manifest["parts"].append({"name": part_name, "created": _now(), "files": added,
                              "bytes": bytes_added})
    manifest["updated"] = _now()
    _save_manifest(dest, manifest)
    if progress_cb:
        progress_cb(100, f"Backup concluído: {added} arquivo(s), {bytes_added / (1024 ** 2):.1f} MB.")
    return {"ok": True, "part": part_name, "added": added, "skipped": skipped,
            "bytes_added": bytes_added, "errors": errors, "manifest": manifest}


def _read_entry(zf, info, manifest, password, rel, sink):
    key = None
    if manifest.get("encrypted"):
        if not password:
            raise ValueError("Senha obrigatoria.")
        salt = base64.b64decode(manifest.get("salt") or "")
        key = _derive(password, salt)
    with zf.open(info, "r") as src:
        if manifest.get("encrypted"):
            _decrypt_stream(src, sink, key, rel.encode("utf-8"))
        else:
            while True:
                chunk = src.read(CHUNK)
                if not chunk:
                    break
                sink.write(chunk)


class _HashSink:
    def __init__(self):
        self.h = hashlib.sha256()
        self.size = 0

    def write(self, data):
        self.h.update(data)
        self.size += len(data)
        return len(data)


def verify(dest, password="", progress_cb=None, cancel=None):
    manifest = load_manifest(dest)
    if not manifest:
        return {"ok": False, "error": "Manifesto não encontrado."}
    if manifest.get("encrypted") and not password:
        return {"ok": False, "error": "Informe a senha do backup."}
    files = manifest.get("files") or {}
    checked = 0
    failed = []
    zips = {}
    try:
        for rel, meta in files.items():
            if cancel is not None and cancel.is_set():
                return {"ok": False, "error": "Verificação cancelada.", "checked": checked, "failed": failed}
            part = _part_path(dest, meta.get("part"))
            try:
                zf = zips.get(part)
                if zf is None:
                    zf = zipfile.ZipFile(part, "r")
                    zips[part] = zf
                sink = _HashSink()
                _read_entry(zf, meta.get("entry"), manifest, password, rel, sink)
                if sink.size != int(meta.get("size", -1)) or sink.h.hexdigest() != meta.get("sha256"):
                    failed.append(rel)
                checked += 1
                if progress_cb and checked % 25 == 0:
                    progress_cb(int(checked * 100 / max(1, len(files))), f"Verificando {checked}/{len(files)}...")
            except Exception as e:
                failed.append(f"{rel} ({e})")
        if progress_cb:
            progress_cb(100, f"Verificação concluída: {checked} arquivo(s).")
        return {"ok": not failed, "checked": checked, "failed": failed, "total": len(files)}
    finally:
        for zf in zips.values():
            try:
                zf.close()
            except Exception:
                pass


def list_files(dest):
    manifest = load_manifest(dest)
    if not manifest:
        return []
    out = []
    for rel, meta in (manifest.get("files") or {}).items():
        out.append({
            "rel": rel, "size": meta.get("size"), "mtime_ns": meta.get("mtime_ns"),
            "sha256": meta.get("sha256"), "part": meta.get("part"),
        })
    out.sort(key=lambda x: x["rel"].lower())
    return out


def restore(dest, relpaths, target, password="", progress_cb=None, cancel=None):
    manifest = load_manifest(dest)
    if not manifest:
        return {"ok": False, "error": "Manifesto não encontrado."}
    if manifest.get("encrypted") and not password:
        return {"ok": False, "error": "Informe a senha do backup."}
    zips = {}
    restored = 0
    failed = []
    os.makedirs(target, exist_ok=True)
    try:
        for rel in relpaths:
            if cancel is not None and cancel.is_set():
                return {"ok": False, "error": "Restauração cancelada.", "restored": restored, "failed": failed}
            meta = (manifest.get("files") or {}).get(rel)
            if not meta:
                failed.append(f"{rel} (não está no manifesto)")
                continue
            try:
                part = _part_path(dest, meta.get("part"))
                zf = zips.get(part)
                if zf is None:
                    zf = zipfile.ZipFile(part, "r")
                    zips[part] = zf
                safe = _safe_rel(rel)
                out_path = os.path.abspath(os.path.join(target, safe.replace("/", os.sep)))
                if not out_path.startswith(os.path.abspath(target) + os.sep):
                    raise ValueError("destino inválido")
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                tmp = out_path + ".gddtmp"
                with open(tmp, "wb") as f:
                    sink = _FileHashSink(f)
                    _read_entry(zf, meta.get("entry"), manifest, password, rel, sink)
                if sink.h.hexdigest() != meta.get("sha256"):
                    os.remove(tmp)
                    raise ValueError("hash não confere")
                os.replace(tmp, out_path)
                try:
                    ns = int(meta.get("mtime_ns") or 0)
                    if ns:
                        os.utime(out_path, ns=(ns / 1e9, ns / 1e9))
                except Exception:
                    pass
                restored += 1
                if progress_cb:
                    progress_cb(int(restored * 100 / max(1, len(relpaths))), f"Restaurando {rel[:70]}")
            except Exception as e:
                failed.append(f"{rel} ({e})")
        return {"ok": not failed, "restored": restored, "failed": failed}
    finally:
        for zf in zips.values():
            try:
                zf.close()
            except Exception:
                pass
