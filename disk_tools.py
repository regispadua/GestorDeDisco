# -*- coding: utf-8 -*-
"""Ferramentas avancadas de disco: Benchmark, Superficie, Clonagem, BitLocker e Otimizacao."""
import os
import time
import json
import random
import subprocess
from disk_core import NO_WIN


def run_benchmark(folder, size_mb=128, progress_cb=None, cancel=None):
    """Run sequential write, sequential read, and random 4K read benchmark in folder."""
    tmp_file = os.path.join(folder, f".gdd_bench_{os.getpid()}.tmp")
    total_bytes = size_mb * 1024 * 1024
    chunk = os.urandom(1024 * 1024)  # 1 MB random buffer to avoid compression skew
    results = {"seq_write_mb_s": 0.0, "seq_read_mb_s": 0.0, "rand4k_iops": 0.0, "rand4k_mb_s": 0.0}

    try:
        # 1. Sequential Write
        if progress_cb:
            progress_cb(10, "Benchmark: Escrita sequencial...")
        t0 = time.perf_counter()
        with open(tmp_file, "wb", buffering=0) as f:
            for i in range(size_mb):
                if cancel and cancel.is_set():
                    return None
                f.write(chunk)
                if progress_cb and i % 16 == 0:
                    progress_cb(10 + int(i / size_mb * 35), f"Escrita sequencial ({i}/{size_mb} MB)...")
            f.flush()
            os.fsync(f.fileno())
        dt = max(0.001, time.perf_counter() - t0)
        results["seq_write_mb_s"] = size_mb / dt

        # 2. Sequential Read
        if progress_cb:
            progress_cb(50, "Benchmark: Leitura sequencial...")
        t0 = time.perf_counter()
        read_bytes = 0
        with open(tmp_file, "rb", buffering=0) as f:
            while True:
                if cancel and cancel.is_set():
                    return None
                buf = f.read(1024 * 1024)
                if not buf:
                    break
                read_bytes += len(buf)
        dt = max(0.001, time.perf_counter() - t0)
        results["seq_read_mb_s"] = (read_bytes / (1024 * 1024)) / dt

        # 3. Random 4K Read (1000 ops)
        if progress_cb:
            progress_cb(80, "Benchmark: Leitura aleatoria 4K...")
        ops = 1000
        max_off = max(0, total_bytes - 4096)
        t0 = time.perf_counter()
        with open(tmp_file, "rb", buffering=0) as f:
            for _ in range(ops):
                if cancel and cancel.is_set():
                    return None
                f.seek(random.randint(0, max_off) & ~4095)
                f.read(4096)
        dt = max(0.001, time.perf_counter() - t0)
        results["rand4k_iops"] = ops / dt
        results["rand4k_mb_s"] = (ops * 4096 / (1024 * 1024)) / dt

        if progress_cb:
            progress_cb(100, "Benchmark concluido.")
        return results
    finally:
        try:
            if os.path.exists(tmp_file):
                os.remove(tmp_file)
        except OSError:
            pass


def run_surface_scan(raw_target, total_bytes, num_blocks=200, progress_cb=None, cancel=None):
    """Non-destructive read-only surface scan sampling blocks across raw_target."""
    block_size = 1024 * 1024  # 1 MB per sample
    if not total_bytes or total_bytes <= block_size:
        raise ValueError("Tamanho do dispositivo invalido para varredura.")
    step = max(block_size, total_bytes // num_blocks)
    blocks = []  # list of (index, latency_ms, ok)
    with open(raw_target, "rb", buffering=0) as f:
        for i in range(num_blocks):
            if cancel and cancel.is_set():
                break
            off = min(i * step, total_bytes - block_size)
            off = (off // 512) * 512  # sector aligned
            t0 = time.perf_counter()
            ok = True
            try:
                f.seek(off)
                data = f.read(block_size)
                if not data:
                    ok = False
            except OSError:
                ok = False
            ms = (time.perf_counter() - t0) * 1000.0
            blocks.append((i, ms, ok))
            if progress_cb:
                progress_cb(int((i + 1) / num_blocks * 100), blocks)
    return blocks


def create_disk_image(disk_num, img_path, total_bytes, progress_cb=None, cancel=None):
    """Read raw physical drive sector-by-sector into an .img file."""
    src = f"\\\\.\\PhysicalDrive{disk_num}"
    chunk = 4 * 1024 * 1024  # 4 MB
    copied = 0
    t0 = time.perf_counter()
    with open(src, "rb", buffering=0) as f_in, open(img_path, "wb") as f_out:
        while copied < total_bytes:
            if cancel and cancel.is_set():
                return copied, False
            to_read = min(chunk, total_bytes - copied)
            buf = f_in.read(to_read)
            if not buf:
                break
            f_out.write(buf)
            copied += len(buf)
            if progress_cb:
                dt = max(0.01, time.perf_counter() - t0)
                mb_s = (copied / (1024 * 1024)) / dt
                pct = min(100, int(copied / total_bytes * 100))
                progress_cb(pct, copied, mb_s)
    return copied, True


def clone_physical_disk(src_num, dst_num, total_bytes, progress_cb=None, cancel=None):
    """Clone raw physical drive src_num to dst_num in 4 MB chunks."""
    if src_num == dst_num:
        raise ValueError("Origem e destino nao podem ser o mesmo disco.")
    src = f"\\\\.\\PhysicalDrive{src_num}"
    dst = f"\\\\.\\PhysicalDrive{dst_num}"
    chunk = 4 * 1024 * 1024
    copied = 0
    t0 = time.perf_counter()
    with open(src, "rb", buffering=0) as f_in, open(dst, "r+b", buffering=0) as f_out:
        while copied < total_bytes:
            if cancel and cancel.is_set():
                return copied, False
            to_read = min(chunk, total_bytes - copied)
            buf = f_in.read(to_read)
            if not buf:
                break
            f_out.write(buf)
            copied += len(buf)
            if progress_cb:
                dt = max(0.01, time.perf_counter() - t0)
                mb_s = (copied / (1024 * 1024)) / dt
                pct = min(100, int(copied / total_bytes * 100))
                progress_cb(pct, copied, mb_s)
    return copied, True


def clone_folder_mirror(src_dir, dst_dir, progress_cb=None, cancel=None):
    """Mirror directory tree using Windows robocopy."""
    cmd = ["robocopy", src_dir, dst_dir, "/E", "/COPY:DAT", "/R:1", "/W:1", "/NP"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=NO_WIN)
    lines = []
    for line in proc.stdout:
        if cancel and cancel.is_set():
            proc.kill()
            return -1, "Interrompido pelo usuario."
        s = line.strip()
        if s:
            lines.append(s)
            if progress_cb:
                progress_cb(s[:100])
    rc = proc.wait()
    return rc, "\n".join(lines[-20:])


def get_bitlocker_status():
    """Return BitLocker encryption status for all volumes on Windows 10/11."""
    ps = (
        "Get-BitLockerVolume | Select-Object MountPoint,VolumeType,ProtectionStatus,"
        "LockStatus,EncryptionMethod,VolumeStatus,EncryptionPercentage,"
        "@{Name='KeyProtectors';Expression={($_.KeyProtector | ForEach-Object {$_.KeyProtectorType}) -join ', '}} "
        "| ConvertTo-Json -Compress -Depth 3"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    if out.returncode != 0:
        err = (out.stderr or out.stdout or "").strip()
        raise PermissionError(err or "Necessario executar como Administrador para consultar BitLocker.")
    raw = out.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]

    prot_map = {0: "Desativada", 1: "Ativada", 2: "Desconhecida"}
    lock_map = {0: "Desbloqueado", 1: "Bloqueado"}
    vtype_map = {0: "Sistema (SO)", 1: "Dados Fixos", 2: "Removivel"}
    vstat_map = {
        0: "Totalmente Descriptografado",
        1: "Totalmente Criptografado",
        2: "Criptografia em Andamento",
        3: "Descriptografia em Andamento",
        4: "Criptografia Pausada",
        5: "Descriptografia Pausada",
    }
    enc_map = {
        0: "Nenhuma", 1: "AES 128 c/ Difusor", 2: "AES 256 c/ Difusor",
        3: "AES 128", 4: "AES 256", 6: "XTS-AES 128", 7: "XTS-AES 256",
    }

    parsed = []
    for v in data:
        ps_val = v.get("ProtectionStatus")
        ls_val = v.get("LockStatus")
        vt_val = v.get("VolumeType")
        vs_val = v.get("VolumeStatus")
        em_val = v.get("EncryptionMethod")
        parsed.append({
            "mount": v.get("MountPoint", ""),
            "volume_type": vtype_map.get(vt_val, str(vt_val)),
            "protection": prot_map.get(ps_val, str(ps_val)),
            "lock": lock_map.get(ls_val, str(ls_val)),
            "method": enc_map.get(em_val, str(em_val)),
            "status": vstat_map.get(vs_val, str(vs_val)),
            "pct": v.get("EncryptionPercentage", 0),
            "protectors": v.get("KeyProtectors") or "-",
        })
    return parsed


def get_bitlocker_protectors(mount):
    """Return raw manage-bde -protectors -get output for a volume."""
    m = mount.rstrip("\\")
    out = subprocess.run(
        ["manage-bde", "-protectors", "-get", m],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    return (out.stdout or out.stderr or "").strip()


def decrypt_bitlocker_volume(mount):
    """Start official Windows BitLocker decryption (manage-bde -off)."""
    m = mount.rstrip("\\")
    out = subprocess.run(
        ["manage-bde", "-off", m],
        capture_output=True, text=True, timeout=30, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def suspend_or_resume_bitlocker(mount, suspend=True):
    m = mount.rstrip("\\")
    flag = "-pause" if suspend else "-resume"
    # Note: manage-bde -protectors -disable / -enable suspends/resumes protection
    sub = "-disable" if suspend else "-enable"
    out = subprocess.run(
        ["manage-bde", "-protectors", sub, m],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def optimize_volume(letter, analyze_only=False):
    """Run Windows Optimize-Volume (Analyze or ReTrim/Defrag)."""
    dl = letter[0].upper()
    flag = "-Analyze" if analyze_only else "-ReTrim -Defrag"
    ps = f"Optimize-Volume -DriveLetter {dl} {flag} -Verbose *>&1 | Out-String"
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=120, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


# ===== PARTICOES & CONVERSOES =====

def validate_or_convert_mbr2gpt(disk_num, convert=False):
    """Validate or convert MBR disk to GPT without data loss using Windows mbr2gpt.exe."""
    mode = "/convert" if convert else "/validate"
    out = subprocess.run(
        ["mbr2gpt", mode, f"/disk:{int(disk_num)}", "/allowFullOS"],
        capture_output=True, text=True, timeout=120, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def convert_fat32_to_ntfs(drive_letter):
    """Convert FAT32 volume to NTFS without formatting using native convert.exe."""
    dl = f"{drive_letter[0].upper()}:"
    out = subprocess.run(
        ["cmd", "/c", f"echo N | convert {dl} /FS:NTFS /NoSecurity"],
        capture_output=True, text=True, timeout=300, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def get_partition_supported_size(disk_num, part_num):
    ps = (
        f"Get-PartitionSupportedSize -DiskNumber {int(disk_num)} -PartitionNumber {int(part_num)} "
        "| Select-Object SizeMin,SizeMax | ConvertTo-Json -Compress"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    return json.loads(out.stdout.strip() or "{}")


def resize_partition(disk_num, part_num, new_size_bytes):
    ps = f"Resize-Partition -DiskNumber {int(disk_num)} -PartitionNumber {int(part_num)} -Size {int(new_size_bytes)}"
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=60, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def format_volume_pro(drive_letter, fs="NTFS", label="", cluster_bytes=4096):
    dl = drive_letter[0].upper()
    lbl = label.replace("'", "''")
    ps = (
        f"Format-Volume -DriveLetter {dl} -FileSystem {fs} "
        f"-NewFileSystemLabel '{lbl}' -AllocationUnitSize {int(cluster_bytes)} -Confirm:$false"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=120, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


def set_volume_label(drive_letter, label):
    dl = drive_letter[0].upper()
    lbl = label.replace("'", "''")
    ps = f"Set-Volume -DriveLetter {dl} -NewFileSystemLabel '{lbl}'"
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    return out.returncode, (out.stdout or out.stderr or "").strip()


# ===== BACKUP VHDX MONTAVEL & AGENDAMENTO =====

def _run_diskpart(script_text):
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".txt", text=True)
    try:
        with os.fdopen(fd, "w", encoding="ascii", errors="ignore") as f:
            f.write(script_text)
        out = subprocess.run(
            ["diskpart", "/s", tmp],
            capture_output=True, text=True, timeout=120, creationflags=NO_WIN
        )
        return out.returncode, (out.stdout or out.stderr or "").strip()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def _find_unused_drive_letter():
    used = {d[0].upper() for d in os.listdrives()} if hasattr(os, "listdrives") else set()
    if not used:
        import string
        for ch in string.ascii_uppercase:
            if os.path.exists(f"{ch}:\\"):
                used.add(ch)
    for ch in "ZYXWVUTSRQPONMLKJIHGFED":
        if ch not in used:
            return ch
    return "Z"


def create_or_update_vhdx_backup(src_dir, vhdx_path, max_mb=51200, incremental=True, progress_cb=None, cancel=None):
    """Create or update a mountable .VHDX virtual disk backup using native diskpart + robocopy."""
    letter = _find_unused_drive_letter()
    is_new = not os.path.exists(vhdx_path)
    if is_new:
        if progress_cb:
            progress_cb("Criando disco virtual VHDX dinamico...")
        dp_script = (
            f'create vdisk file="{vhdx_path}" maximum={int(max_mb)} type=expandable\n'
            f'select vdisk file="{vhdx_path}"\n'
            f'attach vdisk\n'
            f'create partition primary\n'
            f'format fs=ntfs quick label="BackupGDD"\n'
            f'assign letter={letter}\n'
        )
    else:
        if progress_cb:
            progress_cb("Montando VHDX existente para backup incremental...")
        dp_script = (
            f'select vdisk file="{vhdx_path}"\n'
            f'attach vdisk\n'
            f'select partition 1\n'
            f'assign letter={letter}\n'
        )

    rc, dp_out = _run_diskpart(dp_script)
    if rc != 0 or not os.path.exists(f"{letter}:\\"):
        return rc, f"Falha ao montar VHDX:\n{dp_out}"

    try:
        dst_dir = f"{letter}:\\Backup"
        os.makedirs(dst_dir, exist_ok=True)
        flags = ["/E", "/XO", "/FFT", "/COPY:DAT", "/R:1", "/W:1", "/NP"] if incremental else ["/MIR", "/COPY:DAT", "/R:1", "/W:1", "/NP"]
        cmd = ["robocopy", src_dir, dst_dir] + flags
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=NO_WIN)
        for line in proc.stdout:
            if cancel and cancel.is_set():
                proc.kill()
                return -1, "Interrompido pelo usuario."
            s = line.strip()
            if s and progress_cb:
                progress_cb(f"VHDX ({letter}:): {s[:90]}")
        rrc = proc.wait()
        return rrc, f"Backup em VHDX concluido (robocopy {rrc})."
    finally:
        _run_diskpart(f'select vdisk file="{vhdx_path}"\ndetach vdisk\n')


def mount_vhdx(vhdx_path):
    letter = _find_unused_drive_letter()
    rc, out = _run_diskpart(f'select vdisk file="{vhdx_path}"\nattach vdisk\nselect partition 1\nassign letter={letter}\n')
    return rc, letter, out


def dismount_vhdx(vhdx_path):
    return _run_diskpart(f'select vdisk file="{vhdx_path}"\ndetach vdisk\n')


def schedule_backup_task(task_name, src_dir, dst_dir, schedule="DAILY", time_str="02:00"):
    """Register automatic robocopy backup in Windows Task Scheduler."""
    tr = f'robocopy "{src_dir}" "{dst_dir}" /E /XO /FFT /R:1 /W:1'
    cmd = ["schtasks", "/Create", "/TN", task_name, "/TR", tr, "/SC", schedule, "/ST", time_str, "/F"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=20, creationflags=NO_WIN)
    return out.returncode, (out.stdout or out.stderr or "").strip()


# ===== LIMPEZA SEGURA (SECURE WIPE) & VSS =====

def wipe_free_space(drive_root, passes=1, progress_cb=None, cancel=None):
    """Overwrite unallocated free space on drive_root with zeros/random data safely."""
    import shutil
    tmp_file = os.path.join(drive_root, f".gdd_wipe_{os.getpid()}.tmp")
    chunk_size = 4 * 1024 * 1024
    reserve = 64 * 1024 * 1024  # keep 64 MB free so Windows never stalls
    try:
        for p in range(1, passes + 1):
            if cancel and cancel.is_set():
                return False, "Interrompido."
            free_b = shutil.disk_usage(drive_root).free
            target_b = max(0, free_b - reserve)
            if target_b <= 0:
                return False, "Espaco livre insuficiente (<64 MB)."
            written = 0
            buf = b"\x00" * chunk_size if p == 1 else os.urandom(chunk_size)
            with open(tmp_file, "wb", buffering=0) as f:
                while written < target_b:
                    if cancel and cancel.is_set():
                        return False, "Interrompido pelo usuario."
                    to_w = min(chunk_size, target_b - written)
                    f.write(buf[:to_w])
                    written += to_w
                    if progress_cb and (written // chunk_size) % 16 == 0:
                        pct = int(written / target_b * 100)
                        progress_cb(pct, f"Passada {p}/{passes}: {pct}% do espaco livre preenchido")
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(tmp_file):
                os.remove(tmp_file)
        return True, f"Limpeza segura concluida ({passes} passada(s))."
    finally:
        try:
            if os.path.exists(tmp_file):
                os.remove(tmp_file)
        except OSError:
            pass


def shred_file(filepath, passes=3):
    """Overwrite file contents before deleting."""
    sz = os.path.getsize(filepath)
    with open(filepath, "r+b", buffering=0) as f:
        for p in range(passes):
            f.seek(0)
            rem = sz
            while rem > 0:
                blk = min(1024 * 1024, rem)
                f.write(os.urandom(blk) if p < passes - 1 else b"\x00" * blk)
                rem -= blk
            f.flush()
            os.fsync(f.fileno())
    os.remove(filepath)


def list_vss_shadows():
    """List Windows Volume Shadow Copies (Previous Versions)."""
    out = subprocess.run(
        ["vssadmin", "list", "shadows"],
        capture_output=True, text=True, timeout=20, creationflags=NO_WIN
    )
    return (out.stdout or out.stderr or "").strip()
