# -*- coding: utf-8 -*-
"""Nucleo do Gestor de Disco v4.0: SMART portatil, MFT/scan, WMI Windows 11 e historico."""
import os
import sys
import shutil
import subprocess
import sqlite3
import json
import ctypes
from datetime import datetime

APP_NAME = "Gestor de Disco"
VERSION = "5.0"
BUILD_DATE = "30/11/2026"
AUTHOR = "Regis Padua"

NO_WIN = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

APP_DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "GestorDeDisco")
os.makedirs(APP_DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(APP_DATA_DIR, "disk_health.db")
SNAPSHOT_DIR = os.path.join(APP_DATA_DIR, "snapshots")
os.makedirs(SNAPSHOT_DIR, exist_ok=True)

EXT_CATEGORIES = {
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
    "Backups/Compactados": {".zip", ".rar", ".7z", ".tar", ".gz", ".bak", ".iso", ".img", ".vhd", ".vhdx"},
    "Imagens": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".raw", ".psd"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"},
    "Documentos": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md"},
    "Executaveis/Instaladores": {".exe", ".msi", ".dll", ".sys"},
}


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    """Relaunch current app or script with UAC elevation."""
    try:
        if getattr(sys, "frozen", False):
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, "", None, 1)
        else:
            script = os.path.abspath(sys.argv[0])
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{script}"', None, 1)
        return True
    except Exception:
        return False


def find_smartctl():
    """Locate smartctl.exe bundled in PyInstaller, app folder, Program Files or PATH."""
    candidates = []
    if getattr(sys, "_MEIPASS", None):
        candidates.append(os.path.join(sys._MEIPASS, "smartctl.exe"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "smartctl.exe"))
    candidates.append(r"C:\Program Files\smartmontools\bin\smartctl.exe")
    candidates.append(r"C:\Program Files (x86)\smartmontools\bin\smartctl.exe")
    for c in candidates:
        if os.path.exists(c):
            return c
    return shutil.which("smartctl")


def fmt_size(b, binary=True):
    if b is None:
        return "n/d"
    base = 1024.0 if binary else 1000.0
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB") if binary else ("B", "KB", "MB", "GB", "TB", "PB")
    val = float(b)
    for u in units:
        if abs(val) < base:
            return f"{val:.2f} {u}"
        val /= base
    return f"{val:.2f} EB"


def categorize_ext(filename):
    ext = os.path.splitext(filename)[1].lower()
    for cat, exts in EXT_CATEGORIES.items():
        if ext in exts:
            return cat
    return "Outros"


def scan_tree_fast(path, cancel, categories=None):
    """Recursively scan folder returning (total_bytes, file_count, mtime, children_dict)."""
    total = 0
    files = 0
    latest_mtime = 0.0
    children = {}
    try:
        with os.scandir(path) as it:
            for entry in it:
                if cancel.is_set():
                    return 0, 0, 0.0, {}
                try:
                    if entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        sz = st.st_size
                        total += sz
                        files += 1
                        if st.st_mtime > latest_mtime:
                            latest_mtime = st.st_mtime
                        if categories is not None:
                            cat = categorize_ext(entry.name)
                            categories[cat] = categories.get(cat, 0) + sz
                    elif entry.is_dir(follow_symlinks=False):
                        sub_sz, sub_files, sub_mt, sub_ch = scan_tree_fast(entry.path, cancel, categories)
                        total += sub_sz
                        files += sub_files
                        if sub_mt > latest_mtime:
                            latest_mtime = sub_mt
                        children[entry.name] = {
                            "path": entry.path,
                            "size": sub_sz,
                            "files": sub_files,
                            "mtime": sub_mt,
                            "children": sub_ch,
                        }
                except OSError:
                    pass
    except OSError:
        pass
    return total, files, latest_mtime, children


def scan_tree_parallel(path, cancel, categories=None, max_workers=4):
    """Parallelize top-level directory scanning for faster NVMe/SSD throughput."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    total = 0
    files = 0
    latest_mtime = 0.0
    children = {}
    top_dirs = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if cancel.is_set():
                    return 0, 0, 0.0, {}
                try:
                    if entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        total += st.st_size
                        files += 1
                        if st.st_mtime > latest_mtime:
                            latest_mtime = st.st_mtime
                        if categories is not None:
                            cat = categorize_ext(entry.name)
                            categories[cat] = categories.get(cat, 0) + st.st_size
                    elif entry.is_dir(follow_symlinks=False):
                        top_dirs.append(entry)
                except OSError:
                    pass
    except OSError:
        pass

    if top_dirs and not cancel.is_set():
        local_cats = [{} for _ in top_dirs]
        with ThreadPoolExecutor(max_workers=min(max_workers, len(top_dirs))) as ex:
            futs = {
                ex.submit(scan_tree_fast, d.path, cancel, local_cats[i] if categories is not None else None): (i, d)
                for i, d in enumerate(top_dirs)
            }
            for fut in as_completed(futs):
                i, d = futs[fut]
                try:
                    sub_sz, sub_files, sub_mt, sub_ch = fut.result()
                except Exception:
                    sub_sz, sub_files, sub_mt, sub_ch = 0, 0, 0.0, {}
                total += sub_sz
                files += sub_files
                if sub_mt > latest_mtime:
                    latest_mtime = sub_mt
                children[d.name] = {
                    "path": d.path, "size": sub_sz, "files": sub_files,
                    "mtime": sub_mt, "children": sub_ch,
                }
                if categories is not None:
                    for k, v in local_cats[i].items():
                        categories[k] = categories.get(k, 0) + v

    return total, files, latest_mtime, children


def list_partitions_detailed():
    """List partitions, file systems, cluster/4K alignment, and partition style on Windows 11."""
    ps = (
        "$disks = @{}; Get-Disk | ForEach-Object { $disks[$_.Number] = $_ };"
        "$vols = @{}; Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object { $vols[[string]$_.DriveLetter] = $_ };"
        "Get-Partition | ForEach-Object {"
        "  $d = $disks[$_.DiskNumber];"
        "  $dl = ([string]$_.DriveLetter).Trim([char]0).Trim();"
        "  $v = if ($dl) { $vols[$dl] } else { $null };"
        "  [PSCustomObject]@{"
        "    DiskNumber=$_.DiskNumber; PartitionNumber=$_.PartitionNumber;"
        "    DriveLetter=$dl; Type=$_.Type; Size=$_.Size; Offset=$_.Offset;"
        "    Aligned4K=($_.Offset % 4096 -eq 0);"
        "    Style=if($d){$d.PartitionStyle}else{''};"
        "    IsBoot=if($d){$d.IsBoot}else{$false};"
        "    FileSystem=if($v){$v.FileSystem}else{''};"
        "    Label=if($v){$v.FileSystemLabel}else{''};"
        "    Free=if($v){$v.SizeRemaining}else{$null};"
        "  }"
        "} | ConvertTo-Json -Compress -Depth 3"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=25, creationflags=NO_WIN
    )
    raw = out.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    return [data] if isinstance(data, dict) else data


def get_windows_disk_map():
    """Return physical disks, partitions, and volumes on any Windows 10/11 system."""
    disks = []
    part_map = {}
    vol_map = {}
    try:
        ps = (
            "$d = Get-Disk | Select-Object Number,FriendlyName,SerialNumber,Size,BusType,PartitionStyle,HealthStatus,IsBoot,IsSystem;"
            "$p = Get-Partition | Where-Object { $_.DriveLetter } | Select-Object DiskNumber,DriveLetter,Size;"
            "$v = Get-Volume | Where-Object { $_.DriveLetter } | Select-Object DriveLetter,FileSystem,FileSystemLabel,HealthStatus,Size,SizeRemaining;"
            "@{disks=$d;parts=$p;vols=$v} | ConvertTo-Json -Compress -Depth 4"
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=25, creationflags=NO_WIN
        )
        raw = json.loads(out.stdout.strip() or "{}")
        dlist = raw.get("disks") or []
        plist = raw.get("parts") or []
        vlist = raw.get("vols") or []
        if isinstance(dlist, dict):
            dlist = [dlist]
        if isinstance(plist, dict):
            plist = [plist]
        if isinstance(vlist, dict):
            vlist = [vlist]
        for v in vlist:
            dl = str(v.get("DriveLetter") or "").strip()
            if dl:
                vol_map[dl] = v
        for p in plist:
            dn = p.get("DiskNumber")
            dl = str(p.get("DriveLetter") or "").strip()
            if dn is not None and dl:
                part_map.setdefault(int(dn), []).append(f"{dl}:\\")
        for d in dlist:
            num = d.get("Number")
            letters = sorted(part_map.get(int(num), [])) if num is not None else []
            vols = [vol_map[l[0]] for l in letters if l[0] in vol_map]
            disks.append({
                "number": int(num) if num is not None else None,
                "model": (d.get("FriendlyName") or "").strip(),
                "serial": (d.get("SerialNumber") or "").strip(),
                "size": d.get("Size"),
                "bus": (d.get("BusType") or "").strip(),
                "style": (d.get("PartitionStyle") or "").strip(),
                "health": (d.get("HealthStatus") or "").strip(),
                "is_boot": bool(d.get("IsBoot")),
                "is_system": bool(d.get("IsSystem")),
                "letters": letters,
                "volumes": vols,
            })
    except Exception:
        pass
    return disks


def smartctl_list_drives():
    smartctl = find_smartctl()
    drives = []
    if not smartctl:
        return drives
    try:
        out = subprocess.run(
            [smartctl, "--scan"],
            capture_output=True, text=True, timeout=20, creationflags=NO_WIN
        )
        for line in out.stdout.splitlines():
            parts = line.split()
            if parts:
                drives.append(parts[0])
    except Exception:
        pass
    return drives


def compute_health_score(info):
    """Compute predictive health score 0-100 from SMART/NVMe attributes."""
    score = 100
    health_str = (info.get("health") or "").upper()
    if health_str and "PASSED" not in health_str and "HEALTHY" not in health_str and "OK" not in health_str:
        score -= 50

    nvme = info.get("nvme") or {}
    if nvme:
        wear = nvme.get("percentage_used")
        if isinstance(wear, (int, float)):
            score = min(score, max(0, 100 - int(wear)))
        if (nvme.get("critical_warning") or 0) > 0:
            score -= 40
        if (nvme.get("media_errors") or 0) > 0:
            score -= min(40, int(nvme["media_errors"]) * 10)
        spare = nvme.get("available_spare")
        thresh = nvme.get("available_spare_threshold", 10)
        if isinstance(spare, (int, float)) and spare <= thresh:
            score -= 30

    for aid, name, raw_val in info.get("attributes") or []:
        try:
            val = int(str(raw_val).split()[0])
        except Exception:
            continue
        if aid in (5, 197, 198, 187) and val > 0:
            score -= min(45, val * 5)

    temp = info.get("temp")
    is_nvme = "NVME" in (info.get("type") or "").upper()
    if isinstance(temp, (int, float)):
        if (is_nvme and temp >= 70) or (not is_nvme and temp >= 55):
            score -= 15
        elif (is_nvme and temp >= 60) or (not is_nvme and temp >= 48):
            score -= 5

    return max(0, min(100, int(score)))


def smartctl_info_json(dev):
    smartctl = find_smartctl()
    info = {
        "device": dev, "model": "", "serial": "", "capacity_bytes": None,
        "capacity": "", "health": "", "temp": None, "hours": None,
        "attributes": [], "type": "", "nvme": {}, "raw_json": {},
        "letters": [], "score": 100, "disk_number": None, "style": "", "is_boot": False,
    }
    if not smartctl:
        return info
    try:
        out = subprocess.run(
            [smartctl, "-j", "-a", dev],
            capture_output=True, text=True, timeout=30, creationflags=NO_WIN
        )
        data = json.loads(out.stdout or "{}")
        info["raw_json"] = data
        info["model"] = data.get("model_name") or data.get("model_family") or ""
        info["serial"] = (data.get("serial_number") or "").strip()

        uc = data.get("user_capacity") or {}
        if uc.get("bytes"):
            info["capacity_bytes"] = uc["bytes"]
            info["capacity"] = fmt_size(uc["bytes"])

        ss = data.get("smart_status") or {}
        if "passed" in ss:
            info["health"] = "PASSED" if ss["passed"] else "FAILED"

        temp_obj = data.get("temperature") or {}
        if isinstance(temp_obj.get("current"), (int, float)):
            info["temp"] = int(temp_obj["current"])

        pot = data.get("power_on_time") or {}
        if isinstance(pot.get("hours"), (int, float)):
            info["hours"] = int(pot["hours"])

        dev_info = data.get("device") or {}
        proto = (dev_info.get("protocol") or "").upper()
        if proto == "NVME":
            info["type"] = "SSD NVMe"
        elif data.get("rotation_rate") == 0 or "SSD" in info["model"].upper():
            info["type"] = "SSD"
        else:
            info["type"] = "HDD"

        if "nvme_smart_health_information_log" in data:
            nv = data["nvme_smart_health_information_log"]
            info["nvme"] = nv
            if info["temp"] is None and nv.get("temperature") is not None:
                info["temp"] = int(nv["temperature"])
            if info["hours"] is None and nv.get("power_on_hours") is not None:
                info["hours"] = int(nv["power_on_hours"])

        ata_tbl = (data.get("ata_smart_attributes") or {}).get("table") or []
        for item in ata_tbl:
            aid = item.get("id")
            name = item.get("name", "")
            raw_str = (item.get("raw") or {}).get("string")
            if raw_str is None:
                raw_str = str((item.get("raw") or {}).get("value", ""))
            if aid is not None:
                info["attributes"].append((int(aid), name, str(raw_str)))

        info["score"] = compute_health_score(info)
    except Exception as e:
        info["health"] = f"erro: {e}"
    return info


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        """CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT, device TEXT, model TEXT, health TEXT,
            score INTEGER, temp INTEGER, hours INTEGER, wear_pct INTEGER, raw TEXT
        )"""
    )
    existing = {r[1] for r in c.execute("PRAGMA table_info(readings)").fetchall()}
    for col, ctype in (("model", "TEXT"), ("score", "INTEGER"), ("wear_pct", "INTEGER")):
        if col not in existing:
            c.execute(f"ALTER TABLE readings ADD COLUMN {col} {ctype}")
    conn.commit()
    conn.close()


def save_reading(info):
    try:
        wear = (info.get("nvme") or {}).get("percentage_used")
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "INSERT INTO readings (ts,device,model,health,score,temp,hours,wear_pct,raw) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                info["device"], info.get("model", ""), info.get("health", ""),
                info.get("score"), info.get("temp"), info.get("hours"),
                wear, json.dumps(info.get("attributes") or []),
            ),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def load_history(device, limit=60):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(
            "SELECT ts,health,score,temp,hours,wear_pct FROM readings WHERE device=? ORDER BY id DESC LIMIT ?",
            (device, limit),
        )
        rows = c.fetchall()
        conn.close()
        return list(reversed(rows))
    except Exception:
        return []


init_db()
