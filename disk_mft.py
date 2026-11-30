# -*- coding: utf-8 -*-
"""Busca instantanea em volumes NTFS lendo a MFT diretamente (somente leitura).

Quando o processo não e Administrador, o modulo cai automaticamente para uma
varredura de nomes com os.scandir e grava o índice em SQLite. A busca seguinte
e instantanea, como nos melhores localizadores de arquivos.
"""
import ctypes
import os
import re
import sqlite3
import time
from ctypes import wintypes
from datetime import datetime

from disk_core import APP_DATA_DIR, is_admin

INDEX_DIR = os.path.join(APP_DATA_DIR, "mft_index")
CHUNK = 4 * 1024 * 1024
ALIGN = 4096
FILE_ATTRIBUTE_DIRECTORY = 0x10000000
SKIP_DIRS = {"$recycle.bin", "system volume information", "recovery", "windows.old"}

CATEGORIES = {
    "videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg", ".ts", ".3gp"},
    "fotos": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".raw", ".cr2", ".nef"},
    "imagens": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".svg", ".ico"},
    "documentos": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".rtf", ".odt", ".csv", ".epub"},
    "musicas": {".mp3", ".flac", ".wav", ".aac", ".ogg", ".m4a", ".wma", ".opus"},
    "compactados": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "instaladores": {".exe", ".msi", ".msix", ".appx", ".iso"},
    "codigo": {".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".php", ".html", ".css", ".json", ".xml", ".sql"},
}


def _u16(b, o):
    return int.from_bytes(b[o:o + 2], "little")


def _u32(b, o):
    return int.from_bytes(b[o:o + 4], "little")


def _u64(b, o):
    return int.from_bytes(b[o:o + 8], "little")


def _i8(b, o):
    v = b[o]
    return v - 256 if v >= 128 else v


def _filetime(ft):
    if not ft:
        return 0.0
    return (ft - 116444736000000000) / 10_000_000.0


class RawVolume:
    """Leitura de volume bruto com alinhamento de setor."""

    def __init__(self, letter):
        self.letter = (letter or "").strip().rstrip(":").rstrip("\\").upper()
        self.path = f"\\\\.\\{self.letter}:"
        self.handle = None
        self._open()

    def _open(self):
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                    ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.SetFilePointerEx.argtypes = [ctypes.c_void_p, ctypes.c_longlong,
                                         ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD]
        k32.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                 ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self._k32 = k32
        handle = k32.CreateFileW(self.path, 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0, None)
        if not handle or handle == ctypes.c_void_p(-1).value:
            err = ctypes.get_last_error()
            raise PermissionError(f"Não foi possível abrir {self.letter}: (erro {err}). Execute como Administrador.")
        self.handle = handle

    def _read_raw(self, offset, size):
        if size <= 0:
            return b""
        if self.handle is None:
            raise OSError("Volume fechado.")
        new_pos = ctypes.c_longlong(0)
        if not self._k32.SetFilePointerEx(self.handle, ctypes.c_longlong(offset), ctypes.byref(new_pos), 0):
            raise OSError(f"Falha ao posicionar em {offset} (erro {ctypes.get_last_error()}).")
        out = bytearray()
        remaining = size
        while remaining > 0:
            n = min(remaining, 16 * 1024 * 1024)
            buf = ctypes.create_string_buffer(n)
            read = wintypes.DWORD(0)
            ok = self._k32.ReadFile(self.handle, ctypes.cast(buf, ctypes.c_void_p), n,
                                    ctypes.byref(read), None)
            if not ok:
                raise OSError(f"Falha de leitura em {offset + len(out)} (erro {ctypes.get_last_error()}).")
            if read.value == 0:
                break
            out += buf.raw[:read.value]
            remaining -= read.value
        return bytes(out)

    def read(self, offset, size):
        if size <= 0:
            return b""
        start = offset - (offset % ALIGN)
        end = offset + size
        end_aligned = ((end + ALIGN - 1) // ALIGN) * ALIGN
        data = self._read_raw(start, end_aligned - start)
        rel = offset - start
        return data[rel:rel + size]

    def close(self):
        if self.handle:
            try:
                self._k32.CloseHandle(self.handle)
            except Exception:
                pass
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def parse_runlist(data, cluster_size):
    """Interpreta data runs NTFS. Retorna [(vcn, lcn|None, clusters)]."""
    runs = []
    pos = 0
    vcn = 0
    lcn = 0
    while pos < len(data):
        header = data[pos]
        pos += 1
        if header == 0:
            break
        llen = header & 0x0F
        olen = (header >> 4) & 0x0F
        if llen == 0 or pos + llen + olen > len(data):
            break
        length = int.from_bytes(data[pos:pos + llen], "little")
        pos += llen
        if olen:
            delta = int.from_bytes(data[pos:pos + olen], "little", signed=True)
            lcn += delta
            run_lcn = lcn
        else:
            run_lcn = None
        pos += olen
        if length:
            runs.append((vcn, run_lcn, length))
            vcn += length
    return runs


def parse_record(buf, idx, sector_size, cluster_size):
    """Interpreta um FILE record NTFS e retorna nome, pai, tamanho e datas."""
    if len(buf) < 48 or buf[:4] != b"FILE":
        return None
    usa_off = _u16(buf, 4)
    usa_count = _u16(buf, 6)
    if usa_count < 1 or usa_off + usa_count * 2 > len(buf):
        return None
    rec = bytearray(buf)
    for i in range(1, usa_count):
        pos = i * sector_size - 2
        src = usa_off + i * 2
        if pos + 2 <= len(rec) and src + 2 <= len(rec):
            rec[pos:pos + 2] = rec[src:src + 2]
    flags = _u16(rec, 0x16)
    in_use = bool(flags & 1)
    is_dir = bool(flags & 2)
    base_ref = _u64(rec, 0x20) & 0xFFFFFFFFFFFF
    if base_ref:
        return None
    first_attr = _u16(rec, 0x14)
    off = first_attr
    names = []
    size = 0
    mtime = 0.0
    attrs = 0
    data_runs = None
    while off + 8 <= len(rec):
        atype = _u32(rec, off)
        if atype == 0xFFFFFFFF:
            break
        alen = _u32(rec, off + 4)
        if alen < 8 or off + alen > len(rec):
            break
        nonres = rec[off + 8]
        name_len = rec[off + 9]
        if nonres:
            if atype == 0x80 and name_len == 0:
                size = _u64(rec, off + 0x30)
                run_off = _u16(rec, off + 0x20)
                if run_off < alen:
                    data_runs = parse_runlist(rec[off + run_off:off + alen], cluster_size)
        else:
            vlen = _u32(rec, off + 0x10)
            voff = _u16(rec, off + 0x14)
            if voff + vlen <= alen:
                val = bytes(rec[off + voff:off + voff + vlen])
                if atype == 0x30 and len(val) >= 0x42:
                    parent = _u64(val, 0) & 0xFFFFFFFFFFFF
                    nlen = val[0x40]
                    ns = val[0x41]
                    if nlen and 0x42 + nlen * 2 <= len(val):
                        try:
                            name = val[0x42:0x42 + nlen * 2].decode("utf-16-le", "replace")
                        except Exception:
                            name = ""
                        if name:
                            names.append({"parent": parent, "name": name, "ns": ns,
                                          "size": _u64(val, 0x30),
                                          "mtime": _filetime(_u64(val, 0x10))})
                elif atype == 0x10 and len(val) >= 0x24:
                    attrs = _u32(val, 0x20)
        off += alen
    if not names:
        return None
    cands = [n for n in names if n["ns"] in (1, 3)] or names
    cands.sort(key=lambda n: (n["ns"] != 3, n["ns"] != 1, -len(n["name"])))
    best = cands[0]
    return {
        "frn": idx, "parent": best["parent"], "name": best["name"],
        "size": size or best.get("size") or 0,
        "mtime": best.get("mtime") or mtime,
        "is_dir": is_dir or bool(attrs & FILE_ATTRIBUTE_DIRECTORY),
        "in_use": in_use, "runs": data_runs, "links": names,
    }


class NtfsVolume:
    def __init__(self, letter):
        self.raw = RawVolume(letter)
        boot = self.raw.read(0, 512)
        if len(boot) < 512 or boot[3:11] != b"NTFS    ":
            self.raw.close()
            raise ValueError("O volume não parece ser NTFS.")
        self.bytes_per_sector = _u16(boot, 0x0B)
        self.sectors_per_cluster = boot[0x0D]
        if self.bytes_per_sector not in (512, 1024, 2048, 4096) or not self.sectors_per_cluster:
            self.raw.close()
            raise ValueError("Geometria NTFS inválida.")
        self.cluster_size = self.bytes_per_sector * self.sectors_per_cluster
        self.mft_lcn = _u64(boot, 0x30)
        cpr = _i8(boot, 0x40)
        self.record_size = (cpr * self.cluster_size) if cpr > 0 else (1 << -cpr)
        if self.record_size < 512 or self.record_size > 4096:
            self.raw.close()
            raise ValueError("Tamanho de registro MFT inválido.")
        self.letter = self.raw.letter
        self.mft_runs = []
        self.mft_size = 0
        self._read_mft_attr()

    def _read_mft_attr(self):
        rec = self.raw.read(self.mft_lcn * self.cluster_size, self.record_size)
        parsed = parse_record(rec, 0, self.bytes_per_sector, self.cluster_size)
        if not parsed or not parsed.get("runs"):
            raise ValueError("Não foi possível ler o atributo $DATA da MFT.")
        self.mft_runs = parsed["runs"]
        self.mft_size = parsed.get("size") or 0
        if not self.mft_size:
            raise ValueError("MFT sem tamanho válido.")

    def read_logical(self, offset, size):
        out = bytearray()
        while size > 0:
            vcn = offset // self.cluster_size
            within = offset % self.cluster_size
            run = None
            for rvcn, rlcn, count in self.mft_runs:
                if rvcn <= vcn < rvcn + count:
                    run = (rvcn, rlcn, count)
                    break
            if run is None:
                break
            rvcn, rlcn, count = run
            avail = (count - (vcn - rvcn)) * self.cluster_size - within
            n = min(size, avail)
            if rlcn is None:
                out += b"\x00" * n
            else:
                out += self.raw.read(rlcn * self.cluster_size + (vcn - rvcn) * self.cluster_size + within, n)
            offset += n
            size -= n
        return bytes(out)

    def iter_records(self, cancel=None, progress_cb=None):
        total = max(1, self.mft_size // self.record_size)
        step = max(self.record_size, (CHUNK // self.record_size) * self.record_size)
        offset = 0
        done = 0
        while offset < self.mft_size:
            if cancel is not None and cancel.is_set():
                return
            chunk = self.read_logical(offset, min(step, self.mft_size - offset))
            if not chunk:
                break
            for i in range(0, len(chunk) - self.record_size + 1, self.record_size):
                idx = (offset + i) // self.record_size
                rec = parse_record(chunk[i:i + self.record_size], idx,
                                   self.bytes_per_sector, self.cluster_size)
                if rec and rec.get("in_use") and rec.get("name"):
                    yield rec
                done += 1
            offset += len(chunk)
            if progress_cb and done and done % 20000 == 0:
                progress_cb(min(95, int(done * 100 / total)), f"Lendo MFT: {done:,} de {total:,} registros")
        if progress_cb:
            progress_cb(96, f"MFT lida: {done:,} registros")

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def db_path(letter):
    letter = (letter or "C").strip().rstrip(":").rstrip("\\").upper()
    os.makedirs(INDEX_DIR, exist_ok=True)
    return os.path.join(INDEX_DIR, f"mft_{letter}.db")


def _connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def _create_schema(conn):
    conn.execute("CREATE TABLE raw (frn INTEGER PRIMARY KEY, parent INTEGER, name TEXT, "
                 "size INTEGER, mtime REAL, is_dir INTEGER)")
    conn.execute("CREATE TABLE files (path TEXT, name TEXT, size INTEGER, mtime REAL, "
                 "is_dir INTEGER, frn INTEGER)")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("CREATE INDEX idx_files_name ON files(name)")
    conn.execute("CREATE INDEX idx_files_size ON files(size)")
    conn.execute("CREATE INDEX idx_files_mtime ON files(mtime)")
    conn.execute("CREATE INDEX idx_files_path ON files(path)")


def _build_mft(letter, tmp, progress_cb, cancel):
    conn = _connect(tmp)
    _create_schema(conn)
    count = 0
    with NtfsVolume(letter) as vol:
        batch = []
        for rec in vol.iter_records(cancel=cancel, progress_cb=progress_cb):
            batch.append((rec["frn"], rec["parent"], rec["name"], int(rec["size"] or 0),
                          float(rec["mtime"] or 0), 1 if rec["is_dir"] else 0))
            if len(batch) >= 5000:
                conn.executemany("INSERT OR REPLACE INTO raw VALUES (?,?,?,?,?,?)", batch)
                conn.commit()
                count += len(batch)
                batch = []
        if batch:
            conn.executemany("INSERT OR REPLACE INTO raw VALUES (?,?,?,?,?,?)", batch)
            conn.commit()
            count += len(batch)
        if cancel is not None and cancel.is_set():
            conn.close()
            return 0
        if progress_cb:
            progress_cb(97, "Reconstruindo caminhos...")
        root = f"{letter}:\\"
        conn.execute(
            "INSERT INTO files(path,name,size,mtime,is_dir,frn) "
            "WITH RECURSIVE paths(frn,path) AS ("
            "  SELECT 5, ? "
            "  UNION ALL "
            "  SELECT r.frn, CASE WHEN substr(p.path,-1)='\\' THEN p.path || r.name "
            "                     ELSE p.path || '\\' || r.name END "
            "  FROM raw r JOIN paths p ON r.parent=p.frn "
            "  WHERE r.frn <> 5 AND r.parent <> r.frn"
            ") "
            "SELECT p.path, r.name, r.size, r.mtime, r.is_dir, r.frn "
            "FROM paths p JOIN raw r ON r.frn=p.frn WHERE p.frn <> 5",
            (root,),
        )
        conn.execute("INSERT INTO files VALUES (?,?,?,?,?,5)", (root, "", 0, 0, 1))
        conn.execute("INSERT INTO meta VALUES ('built_at',?)", (datetime.now().isoformat(timespec="seconds"),))
        conn.execute("INSERT INTO meta VALUES ('method',?)", ("MFT",))
        conn.execute("INSERT INTO meta VALUES ('count',?)", (str(count),))
        conn.execute("INSERT INTO meta VALUES ('root',?)", (root,))
        conn.execute("INSERT INTO meta VALUES ('volume',?)", (letter,))
        conn.commit()
    conn.close()
    return count


def _build_scan(letter, tmp, progress_cb, cancel, root=None):
    conn = _connect(tmp)
    _create_schema(conn)
    root = root or f"{letter}:\\"
    count = 0
    stack = [root]
    batch = []
    while stack:
        if cancel is not None and cancel.is_set():
            conn.close()
            return 0
        cur = stack.pop()
        try:
            it = os.scandir(cur)
        except Exception:
            continue
        with it:
            for entry in it:
                if cancel is not None and cancel.is_set():
                    conn.close()
                    return 0
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                    if is_dir and entry.name.lower() in SKIP_DIRS:
                        continue
                    st = entry.stat(follow_symlinks=False)
                    batch.append((entry.path, entry.name, 0 if is_dir else st.st_size,
                                  st.st_mtime, 1 if is_dir else 0, None))
                    if is_dir and not entry.is_symlink():
                        stack.append(entry.path)
                except Exception:
                    continue
                if len(batch) >= 2000:
                    conn.executemany("INSERT INTO files VALUES (?,?,?,?,?,?)", batch)
                    count += len(batch)
                    batch = []
                    if progress_cb and count % 20000 < 2000:
                        progress_cb(min(95, count // 500), f"Indexando: {count:,} itens...")
        if len(stack) > 10000:
            stack = stack[-10000:]
    if batch:
        conn.executemany("INSERT INTO files VALUES (?,?,?,?,?,?)", batch)
        count += len(batch)
    conn.execute("INSERT INTO meta VALUES ('built_at',?)", (datetime.now().isoformat(timespec="seconds"),))
    conn.execute("INSERT INTO meta VALUES ('method',?)", ("varredura",))
    conn.execute("INSERT INTO meta VALUES ('count',?)", (str(count),))
    conn.execute("INSERT INTO meta VALUES ('root',?)", (root,))
    conn.execute("INSERT INTO meta VALUES ('volume',?)", (letter,))
    conn.commit()
    conn.close()
    return count


def build_index(letter, progress_cb=None, cancel=None, prefer_mft=True, root=None, db_file=None):
    """Constroi o índice do volume. Retorna estatisticas."""
    letter = (letter or "C").strip().rstrip(":").rstrip("\\").upper()
    target = db_file or db_path(letter)
    tmp = target + ".building"
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    for path in (tmp, tmp + "-journal"):
        try:
            os.remove(path)
        except Exception:
            pass
    started = time.time()
    method = "varredura"
    count = 0
    error = ""
    try:
        if prefer_mft and os.name == "nt" and is_admin():
            try:
                if progress_cb:
                    progress_cb(1, "Abrindo volume e lendo a MFT (somente leitura)...")
                count = _build_mft(letter, tmp, progress_cb, cancel)
                method = "MFT"
            except Exception as e:
                error = str(e)
                if progress_cb:
                    progress_cb(1, f"MFT indisponível ({e}); usando varredura...")
                try:
                    os.remove(tmp)
                except Exception:
                    pass
                count = _build_scan(letter, tmp, progress_cb, cancel, root=root)
                method = "varredura"
        else:
            count = _build_scan(letter, tmp, progress_cb, cancel, root=root)
            method = "varredura"
        if cancel is not None and cancel.is_set():
            try:
                os.remove(tmp)
            except Exception:
                pass
            return {"ok": False, "error": "Indexacao cancelada."}
        if not count:
            raise RuntimeError(error or "Nenhum arquivo indexado (volume vazio ou sem permissão).")
        os.replace(tmp, target)
        if progress_cb:
            progress_cb(100, f"Índice pronto: {count:,} itens ({method}).")
        return {"ok": True, "count": count, "method": method, "seconds": round(time.time() - started, 1),
                "db": target, "error": error}
    except Exception as e:
        try:
            os.remove(tmp)
        except Exception:
            pass
        if progress_cb:
            progress_cb(0, f"Falha ao indexar: {e}")
        return {"ok": False, "error": str(e), "count": 0}


def index_status(letter):
    path = db_path(letter)
    if not os.path.isfile(path):
        return None
    try:
        conn = sqlite3.connect(path, timeout=10)
        meta = dict(conn.execute("SELECT key,value FROM meta").fetchall())
        count = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        conn.close()
        meta["count"] = count
        meta["db"] = path
        meta["size"] = os.path.getsize(path)
        return meta
    except Exception as e:
        return {"error": str(e)}


def _ext_clause(category):
    exts = CATEGORIES.get((category or "").lower())
    if not exts:
        return None, []
    marks = ",".join("?" for _ in exts)
    return f"lower(substr(name, instr(name, '.') + 1)) IN ({marks})", list(exts)


def search_index(letter, query="", category=None, min_size=0, max_size=None,
                 older_days=None, include_dirs=True, limit=500, db_file=None):
    path = db_file or db_path(letter)
    if not os.path.isfile(path):
        return []
    conn = sqlite3.connect(path, timeout=20)
    sql = "SELECT path,name,size,mtime,is_dir FROM files WHERE 1=1"
    args = []
    terms = [t for t in re.split(r"\s+", (query or "").strip()) if t]
    for term in terms[:6]:
        sql += " AND (name LIKE ? COLLATE NOCASE OR path LIKE ? COLLATE NOCASE)"
        like = f"%{term}%"
        args += [like, like]
    if category:
        clause, exts = _ext_clause(category)
        if clause:
            sql += " AND " + clause
            args += [e.lstrip(".") for e in exts]
    if min_size:
        sql += " AND size >= ?"
        args.append(int(min_size))
    if max_size:
        sql += " AND size <= ?"
        args.append(int(max_size))
    if older_days:
        sql += " AND mtime > 0 AND mtime <= ?"
        args.append(time.time() - int(older_days) * 86400)
    if not include_dirs:
        sql += " AND is_dir = 0"
    sql += " ORDER BY size DESC LIMIT ?"
    args.append(int(limit))
    try:
        rows = conn.execute(sql, args).fetchall()
    except Exception:
        rows = []
    finally:
        conn.close()
    out = []
    for r in rows:
        out.append({
            "path": r[0], "name": r[1], "size": r[2] or 0, "mtime": r[3] or 0,
            "is_dir": bool(r[4]),
            "modified": datetime.fromtimestamp(r[3]).strftime("%d/%m/%Y %H:%M") if r[3] else "-",
        })
    return out


def parse_query(text):
    """Traduz consultas como 'videos acima de 1 GB sem abrir ha 2 anos'."""
    raw = (text or "").strip()
    low = raw.lower()
    result = {"query": raw, "category": None, "min_size": 0, "max_size": None, "older_days": None}
    for cat in CATEGORIES:
        if re.search(r"\b" + re.escape(cat) + r"\b", low):
            result["category"] = cat
            low = re.sub(r"\b" + re.escape(cat) + r"\b", " ", low)
            break
    for word, cat in (("video", "videos"), ("foto", "fotos"), ("imagem", "imagens"),
                      ("documento", "documentos"), ("musica", "musicas")):
        if not result["category"] and re.search(r"\b" + word + r"s?\b", low):
            result["category"] = cat
            low = re.sub(r"\b" + word + r"s?\b", " ", low)
    size_re = re.compile(r"(maior(?:es)?|acima|mais de|>)\s*(?:de\s+|que\s+)?(\d+(?:[.,]\d+)?)\s*(kb|mb|gb|tb)", re.I)
    m = size_re.search(low)
    if m:
        mult = {"kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3, "tb": 1024 ** 4}[m.group(3).lower()]
        result["min_size"] = int(float(m.group(2).replace(",", ".")) * mult)
        low = low[:m.start()] + " " + low[m.end():]
    small_re = re.compile(r"(menor(?:es)?|abaixo|menos de|<)\s*(?:de\s+|que\s+)?(\d+(?:[.,]\d+)?)\s*(kb|mb|gb|tb)", re.I)
    m = small_re.search(low)
    if m:
        mult = {"kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3, "tb": 1024 ** 4}[m.group(3).lower()]
        result["max_size"] = int(float(m.group(2).replace(",", ".")) * mult)
        low = low[:m.start()] + " " + low[m.end():]
    age_re = re.compile(
        r"(?:(?:sem abrir|sem modificar|sem tocar)\s+(?:h[aá]|faz)\s*|(?:h[aá]|faz|mais de)\s*)"
        r"(\d+)\s*(dias?|meses?|anos?)", re.I)
    m = age_re.search(low)
    if m:
        n = int(m.group(1))
        unit = m.group(2).lower()
        days = n * (365 if unit.startswith("ano") else 30 if unit.startswith("mes") else 1)
        result["older_days"] = days
        low = low[:m.start()] + " " + low[m.end():]
    quoted = re.search(r'"([^"]+)"', raw)
    if quoted:
        result["query"] = quoted.group(1)
    else:
        low = re.sub(r"\b(arquivos?|de|do|da|com|em|no|na|que|e|o|a|os|as|todos?|todas?|"
                     r"antigos?|antigas?|velhos?|velhas?|recentes?|grandes?|pequenos?|pequenas?)\b",
                     " ", low, flags=re.I)
        result["query"] = re.sub(r"\s+", " ", low).strip()
    return result
