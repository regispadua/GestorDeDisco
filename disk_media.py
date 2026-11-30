# -*- coding: utf-8 -*-
"""Gestão de mídias removíveis no Windows 11: pendrives, cartões SD/microSD e USB.

Inclui detecção detalhada, diagnóstico SMART quando o controlador USB permite,
testes de velocidade e superfície, formatação, proteção contra escrita,
ejetar com segurança, verificação com chkdsk e gravação de ISO (USB bootavel).
"""
import ctypes
import json
import os
import shutil
import struct
import subprocess
import time
from ctypes import wintypes

from disk_core import NO_WIN, find_smartctl

REMOVABLE_BUS = {"USB", "SD", "MMC", "1394", "1394A"}


def _ps(script, timeout=30):
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, timeout=timeout, creationflags=NO_WIN,
        )
        return out.stdout.strip()
    except Exception as e:
        return f"__ERR__ {e}"


def _json(text):
    if not text or text.startswith("__ERR__"):
        return []
    try:
        data = json.loads(text)
        return [data] if isinstance(data, dict) else data
    except Exception:
        return []


def list_removable_media():
    """Pendrives/cartões SD conectados, com partições e volumes."""
    ps = (
        "$disks=Get-Disk | Where-Object { $_.BusType -in @('USB','SD','MMC','1394','1394A') -or $_.IsRemovable };"
        "$phys=@{}; Get-PhysicalDisk | ForEach-Object { $phys[[string]$_.DeviceId]=$_ };"
        "$out=@(); foreach($d in $disks){"
        "  $p=Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue;"
        "  $vols=@(); foreach($part in $p){"
        "    $v=$null; if($part.DriveLetter){ $v=Get-Volume -DriveLetter $part.DriveLetter -ErrorAction SilentlyContinue }"
        "    $vols += [PSCustomObject]@{PartitionNumber=$part.PartitionNumber;"
        "      DriveLetter=([string]$part.DriveLetter).Trim([char]0).Trim();"
        "      Size=$part.Size; Offset=$part.Offset; Type=[string]$part.Type;"
        "      FileSystem=if($v){$v.FileSystem}else{''}; Label=if($v){$v.FileSystemLabel}else{''};"
        "      Free=if($v){$v.SizeRemaining}else{$null}; Health=if($v){[string]$v.HealthStatus}else{''}}"
        "  }"
        "  $ph=$phys[[string]$d.Number];"
        "  $out += [PSCustomObject]@{Number=$d.Number; Model=([string]$d.FriendlyName).Trim();"
        "    Serial=([string]$d.SerialNumber).Trim(); Size=$d.Size; BusType=[string]$d.BusType;"
        "    PartitionStyle=[string]$d.PartitionStyle; Health=[string]$d.HealthStatus;"
        "    Operational=[string]$d.OperationalStatus; IsReadOnly=[bool]$d.IsReadOnly;"
        "    IsBoot=[bool]$d.IsBoot; IsSystem=[bool]$d.IsSystem;"
        "    MediaType=if($ph){[string]$ph.MediaType}else{''};"
        "    IsRemovable=($d.BusType -in @('USB','SD','MMC')); Partitions=$vols}"
        "}; $out | ConvertTo-Json -Compress -Depth 6"
    )
    return _json(_ps(ps, timeout=45))


def find_media(disk_number):
    for m in list_removable_media():
        if int(m.get("Number", -1)) == int(disk_number):
            return m
    return None


def _summarize_smart(data):
    if not data:
        return None
    out = {"temperature": None, "hours": None, "power_cycles": None,
           "health": data.get("smart_status", {}).get("passed"),
           "score": None, "wear": None, "messages": []}
    model = data.get("model_name") or data.get("device", {}).get("info_name") or ""
    out["model"] = model
    out["firmware"] = data.get("firmware_version") or ""
    out["serial"] = data.get("serial_number") or ""
    if data.get("temperature"):
        out["temperature"] = data["temperature"].get("current")
    if data.get("power_on_time"):
        out["hours"] = data["power_on_time"].get("hours")
    if data.get("power_cycle_count") is not None:
        out["power_cycles"] = data.get("power_cycle_count")
    nvme = data.get("nvme_smart_health_information_log") or {}
    if nvme:
        if out["temperature"] is None:
            out["temperature"] = nvme.get("temperature")
        if out["hours"] is None:
            out["hours"] = nvme.get("power_on_hours")
        out["wear"] = nvme.get("percentage_used")
        out["media_errors"] = nvme.get("media_errors")
        out["spare"] = nvme.get("available_spare")
    attrs = data.get("ata_smart_attributes", {}).get("table", []) or []
    vals = {a.get("id"): a.get("raw", {}).get("value") for a in attrs}
    if out["temperature"] is None and vals.get(194) is not None:
        out["temperature"] = vals.get(194) & 0xFF
    if out["hours"] is None and vals.get(9) is not None:
        out["hours"] = vals.get(9)
    if vals.get(5):
        out["messages"].append(f"Setores realocados: {vals.get(5)}")
    if vals.get(197):
        out["messages"].append(f"Setores pendentes: {vals.get(197)}")
    if vals.get(198):
        out["messages"].append(f"Setores não corrigiveis: {vals.get(198)}")
    score = 100
    if out["health"] is False:
        score = 0
    if out["wear"]:
        score -= min(40, int(out["wear"]) * 0.4)
    if vals.get(5):
        score -= 10
    if vals.get(197) or vals.get(198):
        score -= 30
    out["score"] = max(0, min(100, score))
    return out


def get_media_smart(disk_number):
    """Le SMART de um pendrive/cartão quando o chip USB repassa os dados."""
    smartctl = find_smartctl()
    if not smartctl:
        return None, "smartctl.exe não encontrado."
    attempts = [
        ["-d", "sat", "/dev/pd%d" % disk_number],
        ["-d", "sat,12", "/dev/pd%d" % disk_number],
        ["-d", "usbjmicron", "/dev/pd%d" % disk_number],
        ["-d", "usbsunplus", "/dev/pd%d" % disk_number],
        ["-d", "usbcypress", "/dev/pd%d" % disk_number],
        ["-d", "auto", "/dev/pd%d" % disk_number],
    ]
    last = ""
    for devargs in attempts:
        try:
            out = subprocess.run(
                [smartctl, "-j", "-a"] + devargs,
                capture_output=True, text=True, timeout=25, creationflags=NO_WIN,
            )
        except Exception as e:
            last = str(e)
            continue
        raw = out.stdout.strip()
        if not raw:
            last = out.stderr.strip() or "sem resposta"
            continue
        try:
            data = json.loads(raw)
        except Exception:
            last = "resposta não-JSON"
            continue
        if data.get("smartctl", {}).get("exit_status", 0) & 0x02:
            last = "aparelho não informa SMART por USB"
            continue
        info = _summarize_smart(data)
        if info and (info.get("health") is not None or info.get("temperature") is not None
                     or info.get("hours") is not None or info.get("wear") is not None):
            return info, ""
        last = "SMART não suportado por este controlador USB"
    return None, last or "SMART indisponível para esta mídia."


def get_media_details(disk_number):
    """Ficha completa da mídia: hardware, partições, espaço e SMART."""
    media = find_media(disk_number)
    if not media:
        return {"error": "Mídia removível não encontrada (pode ter sido ejetada)."}
    smart, msg = get_media_smart(disk_number)
    media["smart"] = smart
    media["smart_message"] = msg
    media["write_protected"] = bool(media.get("IsReadOnly"))
    total = media.get("Size") or 0
    used = 0
    for p in media.get("Partitions") or []:
        used += int(p.get("Size") or 0)
    media["allocated"] = used
    media["unallocated"] = max(0, int(total) - used)
    return media


def set_write_protection(disk_number, locked):
    """Liga/desliga a proteção contra escrita (somente leitura) do disco inteiro."""
    val = "$true" if locked else "$false"
    out = _ps(f"Set-Disk -Number {int(disk_number)} -IsReadOnly {val} -ErrorAction Stop; 'OK'")
    return out == "OK", out


def format_media(letter, fs="exFAT", label="", quick=True, allocation_mb=None):
    """Formata o volume da mídia (APAGA todos os dados)."""
    fs = (fs or "exFAT").upper()
    fs = {"EXFAT": "exFAT", "NTFS": "NTFS", "FAT32": "FAT32"}.get(fs, "exFAT")
    letter = (letter or "").strip().rstrip(":")
    if not letter:
        return False, "Letra de unidade inválida."
    safe_label = (label or "").replace('"', "").replace("'", "")[:32]
    au = f" -AllocationUnitSize {int(allocation_mb) * 1024 * 1024}" if allocation_mb else ""
    quickarg = " -Full" if not quick else ""
    ps = (
        f"Format-Volume -DriveLetter {letter} -FileSystem '{fs}' -NewFileSystemLabel '{safe_label}' "
        f"-Confirm:$false -Force{au}{quickarg} | Out-Null; 'OK'"
    )
    out = _ps(ps, timeout=3600)
    return out == "OK", out or "Falha ao formatar (FAT32 acima de 32 GB exige exFAT/NTFS)."


def wipe_and_partition(disk_number, fs="exFAT", label="", partition_style="MBR"):
    """Limpa a mídia inteira e cria uma única partição (estilo Rufus, modo rápido)."""
    media = find_media(disk_number)
    if not media:
        return False, "Mídia removível não encontrada."
    if media.get("IsBoot") or media.get("IsSystem"):
        return False, "BLOQUEADO: este disco contém o Windows em execução."
    fs = {"EXFAT": "exFAT", "NTFS": "NTFS", "FAT32": "FAT32"}.get((fs or "").upper(), "exFAT")
    style = "GPT" if str(partition_style).upper() == "GPT" else "MBR"
    safe_label = (label or "").replace("\n", " ")[:32]
    script = (
        f"select disk {int(disk_number)}\n"
        "clean\n"
        f"convert {style.lower()}\n"
        "create partition primary\n"
        "format fs=" + fs.lower() + " quick label=\"" + safe_label + "\"\n"
        "assign\n"
        "exit\n"
    )
    rc, out = _run_diskpart(script, timeout=3600)
    return rc == 0, out or ("Concluído." if rc == 0 else f"Erro {rc}")


def _run_diskpart(script_text, timeout=120):
    path = os.path.join(os.environ.get("TEMP", "."), f"_gdd_diskpart_{os.getpid()}.txt")
    try:
        with open(path, "w", encoding="ascii", errors="ignore") as f:
            f.write(script_text)
        out = subprocess.run(["diskpart", "/s", path], capture_output=True, text=True,
                             timeout=timeout, creationflags=NO_WIN)
        text = (out.stdout or "") + (out.stderr or "")
        return out.returncode, _strip_diskpart(text)
    except Exception as e:
        return 1, str(e)
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def _strip_diskpart(text):
    lines = []
    for line in text.splitlines():
        low = line.strip().lower()
        if not low:
            continue
        if low.startswith("microsoft diskpart") or low.startswith("copyright") or low.startswith("em ") or low.startswith("on "):
            continue
        lines.append(line.rstrip())
    return "\n".join(lines) or text.strip()


def _volume_letters():
    try:
        import psutil
        return [p.device.rstrip("\\").rstrip(":") for p in psutil.disk_partitions(all=False)]
    except Exception:
        return []


def eject_media(letter):
    """Ejeta o volume com segurança (IOCTL_STORAGE_EJECT_MEDIA)."""
    letter = (letter or "").strip().rstrip(":").rstrip("\\")
    if len(letter) != 1:
        return False, "Informe a letra da unidade."
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                     ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.DeviceIoControl.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                         wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 1
    FILE_SHARE_WRITE = 2
    OPEN_EXISTING = 3
    IOCTL_STORAGE_MEDIA_REMOVAL = 0x002D4804
    IOCTL_STORAGE_EJECT_MEDIA = 0x002D4808
    handle = kernel32.CreateFileW(
        f"\\\\.\\{letter}:", GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None,
    )
    if not handle or handle == ctypes.c_void_p(-1).value:
        err = ctypes.get_last_error()
        return False, f"Não foi possível abrir {letter}: (erro {err}). Feche arquivos abertos na mídia."
    try:
        returned = wintypes.DWORD()
        prevent = ctypes.c_ubyte(0)
        kernel32.DeviceIoControl(handle, IOCTL_STORAGE_MEDIA_REMOVAL, ctypes.byref(prevent), 1,
                                 None, 0, ctypes.byref(returned), None)
        ok = kernel32.DeviceIoControl(handle, IOCTL_STORAGE_EJECT_MEDIA, None, 0,
                                      None, 0, ctypes.byref(returned), None)
        if not ok:
            return False, f"O Windows recusou ejetar (erro {ctypes.get_last_error()})."
        return True, "Mídia ejetada. Pode remover com segurança."
    finally:
        kernel32.CloseHandle(handle)


def check_filesystem(letter, fix=False):
    """Verifica a integridade do sistema de arquivos com chkdsk."""
    letter = (letter or "").strip().rstrip(":\\")
    if len(letter) != 1:
        return 1, "Letra inválida."
    args = ["chkdsk", f"{letter}:"] + (["/F"] if fix else [])
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=3600, creationflags=NO_WIN)
        text = (out.stdout or "") + (out.stderr or "")
        return out.returncode, text.strip()
    except Exception as e:
        return 1, str(e)


def diskpart_clean(disk_number):
    return _run_diskpart(f"select disk {int(disk_number)}\nclean\nexit\n", timeout=1800)


def write_iso_to_media(iso_path, disk_number, progress_cb=None, cancel=None):
    """Grava uma ISO/imagem .img crua na mídia (cria pendrive bootavel).

    Aviso: apaga todas as partições e dados da mídia. Somente mídias removíveis.
    """
    if not os.path.isfile(iso_path):
        return False, "Arquivo de imagem não encontrado."
    media = find_media(disk_number)
    if not media:
        return False, "Mídia removível não encontrada."
    if media.get("IsBoot") or media.get("IsSystem"):
        return False, "BLOQUEADO: este disco contém o Windows em execução."
    iso_size = os.path.getsize(iso_path)
    if iso_size > int(media.get("Size") or 0):
        return False, "A imagem e maior que a capacidade da mídia."
    ok, out = set_write_protection(disk_number, False)
    if not ok:
        return False, f"Não foi possível remover a proteção contra escrita: {out}"
    rc, out = diskpart_clean(disk_number)
    if rc != 0:
        return False, f"Falha ao limpar a mídia: {out}"
    time.sleep(1)
    try:
        src = open(iso_path, "rb")
        dst = os.open(f"\\\\.\\PhysicalDrive{int(disk_number)}",
                      os.O_WRONLY | getattr(os, "O_BINARY", 0))
    except Exception as e:
        return False, f"Não foi possível abrir a mídia para gravação: {e}"
    written = 0
    try:
        while True:
            if cancel is not None and cancel.is_set():
                return False, "Gravação cancelada. A mídia ficou sem partições; formate-a novamente."
            chunk = src.read(4 * 1024 * 1024)
            if not chunk:
                break
            if len(chunk) % 512:
                chunk += b"\x00" * (512 - len(chunk) % 512)
            pos = 0
            while pos < len(chunk):
                pos += os.write(dst, chunk[pos:])
            written += len(chunk)
            if progress_cb:
                progress_cb(min(99, int(written * 100 / max(1, iso_size))),
                            f"Gravando... {min(written, iso_size) / (1024 ** 2):.1f} de {iso_size / (1024 ** 2):.1f} MB")
        try:
            os.fsync(dst)
        except OSError:
            pass
    except Exception as e:
        return False, f"Erro na gravação: {e}"
    finally:
        src.close()
        os.close(dst)
    _ps("Update-HostStorageCache")
    if progress_cb:
        progress_cb(100, "Gravação concluída.")
    return True, "Imagem gravada. A mídia está pronta para boot (verifique na BIOS/UEFI)."


def media_space_report(letter, top=15, progress_cb=None):
    """Resumo de espaço por pasta de topo na mídia (rápido, sem hash)."""
    from disk_core import scan_tree_parallel
    import threading
    root = f"{letter.rstrip(':')}:\\"
    if not os.path.isdir(root):
        return None
    cancel = threading.Event()
    total, files, latest, children = scan_tree_parallel(root, cancel)
    top_dirs = sorted(children.values(), key=lambda c: -c["size"])[:top]
    return {
        "root": root, "total": total, "files": files, "latest": latest,
        "top": [{"name": os.path.basename(c["path"].rstrip("\\")) or c["path"], "size": c["size"],
                 "files": c.get("files", 0)} for c in top_dirs],
    }


def refresh_volumes():
    _ps("Update-HostStorageCache")


def secure_erase_disk(disk_number, method="zeros", progress_cb=None):
    """Apaga a mídia inteira com segurança.

    method='zeros'    -> diskpart 'clean all' (sobrescreve todos os setores com zero)
    method='sanitize' -> tenta SANITIZE BLOCK/CRYPTO via smartctl (quando suportado)
    """
    media = find_media(disk_number)
    if not media:
        return False, "Mídia removível não encontrada."
    if media.get("IsBoot") or media.get("IsSystem"):
        return False, "BLOQUEADO: este disco contém o Windows em execução."
    if progress_cb:
        progress_cb(1, "Preparando apagamento seguro...")
    if str(method).lower() == "sanitize":
        smartctl = find_smartctl()
        if not smartctl:
            return False, "smartctl.exe não encontrado."
        attempts = [
            ["-d", "sat", f"/dev/pd{int(disk_number)}"],
            ["-d", "nvme", f"/dev/pd{int(disk_number)}"],
            [f"/dev/pd{int(disk_number)}"],
            [f"/dev/sd{int(disk_number)}"],
        ]
        last = ""
        for devargs in attempts:
            if progress_cb:
                progress_cb(5, f"Tentando SANITIZE em {' '.join(devargs)}...")
            try:
                out = subprocess.run([smartctl, "-s", "sanitize=block"] + devargs,
                                     capture_output=True, text=True, timeout=120,
                                     creationflags=NO_WIN)
                text = ((out.stdout or "") + (out.stderr or "")).strip()
                if out.returncode == 0:
                    if progress_cb:
                        progress_cb(100, "SANITIZE iniciado. A mídia pode ficar ocupada por vários minutos.")
                    return True, text or "SANITIZE BLOCK iniciado."
                last = text
            except Exception as e:
                last = str(e)
        return False, last or "Este controlador/mídia não suporta SANITIZE via smartctl."
    if progress_cb:
        progress_cb(3, "Apagando todos os setores (clean all). Pode levar horas em mídias grandes...")
    rc, out = _run_diskpart(f"select disk {int(disk_number)}\nclean all\nexit\n", timeout=12 * 3600)
    if progress_cb:
        progress_cb(100, "Apagamento concluído." if rc == 0 else "Falha no apagamento.")
    return rc == 0, out or ("Mídia apagada com zeros." if rc == 0 else f"Erro {rc}")
