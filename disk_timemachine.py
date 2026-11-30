# -*- coding: utf-8 -*-
"""Time Machine local com Cópias de Sombra do Windows (VSS).

Permite criar, listar, montar, navegar e restaurar arquivos de snapshots VSS
sem depender de programas externos. As operações de criação/montagem exigem
Administrador; a listagem também pode exigir dependendo da politica do Windows.
"""
import json
import os
import shutil
import subprocess

from disk_core import APP_DATA_DIR, NO_WIN, is_admin

TM_DIR = os.path.join(APP_DATA_DIR, "timemachine")


def _ps(script, timeout=60):
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + script
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=NO_WIN,
        )
        text = (out.stdout or "").strip()
        if not text and out.stderr:
            text = "__ERR__ " + out.stderr.strip()
        return text
    except Exception as e:
        return f"__ERR__ {e}"


def _json(text, default=None):
    if not text or text.startswith("__ERR__"):
        return default if default is not None else []
    try:
        data = json.loads(text)
        return [data] if isinstance(data, dict) else data
    except Exception:
        return default if default is not None else []


def vss_supported():
    return os.name == "nt"


def list_snapshots():
    """Lista shadow copies com volume, letra, data e dispositivo de montagem."""
    ps = (
        "$vols=@{}; Get-Volume | ForEach-Object { if($_.Path){ $vols[[string]$_.Path]=[string]$_.DriveLetter } };"
        "$items = Get-CimInstance Win32_ShadowCopy | ForEach-Object {"
        "  $vol=[string]$_.VolumeName; $dev=[string]$_.DeviceObject;"
        "  [PSCustomObject]@{"
        "    ID=[string]$_.ID; VolumeName=$vol; DriveLetter=([string]$vols[$vol]).Trim();"
        "    DeviceObject=$dev; Context=[string]$_.Context; Status=[string]$_.Status;"
        "    InstallDate=if($_.InstallDate){$_.InstallDate.ToString('o')}else{''}"
        "  }"
        "}; @($items) | ConvertTo-Json -Compress -Depth 3"
    )
    return _json(_ps(ps, timeout=90))


def _snapshot_by_id(shadow_id):
    for s in list_snapshots():
        if str(s.get("ID", "")).lower() == str(shadow_id).lower():
            return s
    return None


def create_snapshot(letter):
    """Cria um snapshot VSS do volume (ex.: 'C'). Requer Administrador."""
    letter = (letter or "").strip().rstrip(":").rstrip("\\").upper()
    if len(letter) != 1 or not letter.isalpha():
        return False, "Letra de volume inválida."
    if not is_admin():
        return False, "Criar snapshot VSS exige Administrador."
    volume = f"{letter}:\\"
    ps = (
        f"$class=[WMICLASS]'root\\cimv2:Win32_ShadowCopy';"
        f"$res=$class.Create('{volume}','ClientAccessible');"
        "if($res.ReturnValue -ne 0){ throw ('Falha VSS código ' + $res.ReturnValue) };"
        "Start-Sleep -Milliseconds 900;"
        "$sc=Get-CimInstance Win32_ShadowCopy | Where-Object { $_.ID -eq $res.ShadowID } | Select-Object -First 1;"
        "if(-not $sc){ throw 'Snapshot criado, mas não localizado.' };"
        "[PSCustomObject]@{ID=[string]$sc.ID; DeviceObject=[string]$sc.DeviceObject;"
        " VolumeName=[string]$sc.VolumeName; InstallDate=if($sc.InstallDate){$sc.InstallDate.ToString('o')}else{''}}"
        " | ConvertTo-Json -Compress"
    )
    text = _ps(ps, timeout=180)
    if text.startswith("__ERR__"):
        return False, text[8:].strip()
    data = _json(text, default={})
    if isinstance(data, list):
        data = data[0] if data else {}
    if not data.get("DeviceObject"):
        return False, text or "VSS não retornou o dispositivo do snapshot."
    return True, data


def delete_snapshot(shadow_id):
    """Remove um snapshot VSS pelo ID."""
    if not is_admin():
        return False, "Excluir snapshot exige Administrador."
    sid = str(shadow_id).replace("'", "")
    ps = (
        f"$s=Get-CimInstance Win32_ShadowCopy | Where-Object {{ $_.ID -eq '{sid}' }};"
        "if(-not $s){ throw 'Snapshot não encontrado.' };"
        "$s | Remove-CimInstance -ErrorAction Stop; 'OK'"
    )
    text = _ps(ps, timeout=120)
    return text == "OK", text


def mount_point_for(shadow_id):
    safe = "".join(c for c in str(shadow_id) if c.isalnum())[-24:] or "snapshot"
    return os.path.join(TM_DIR, safe)


def mount_snapshot(device_object, mount_dir=None, shadow_id=None):
    """Monta um snapshot em uma pasta via link simbolico de diretorio."""
    if not is_admin():
        return False, "Montar snapshot exige Administrador."
    if not device_object:
        return False, "Dispositivo do snapshot ausente."
    mount_dir = mount_dir or mount_point_for(shadow_id or device_object)
    os.makedirs(TM_DIR, exist_ok=True)
    if os.path.isdir(mount_dir):
        return True, mount_dir
    target = device_object.rstrip("\\") + "\\"
    try:
        out = subprocess.run(
            ["cmd", "/c", "mklink", "/d", mount_dir, target],
            capture_output=True, text=True, timeout=30, creationflags=NO_WIN,
        )
    except Exception as e:
        return False, str(e)
    if out.returncode != 0 or not os.path.isdir(mount_dir):
        msg = (out.stdout or "") + (out.stderr or "")
        return False, msg.strip() or "Não foi possível montar o snapshot."
    return True, mount_dir


def unmount_snapshot(mount_dir):
    if not mount_dir or not os.path.exists(mount_dir):
        return True, "Nada para desmontar."
    try:
        out = subprocess.run(["cmd", "/c", "rmdir", mount_dir],
                             capture_output=True, text=True, timeout=30, creationflags=NO_WIN)
        if out.returncode == 0 and not os.path.exists(mount_dir):
            return True, "Snapshot desmontado."
    except Exception:
        pass
    try:
        os.rmdir(mount_dir)
        return True, "Snapshot desmontado."
    except Exception as e:
        return False, str(e)


def restore_file(mount_dir, relative_path, destination):
    """Restaura um arquivo de um snapshot montado, preservando metadados."""
    if not mount_dir or not os.path.isdir(mount_dir):
        return False, "Monte o snapshot antes de restaurar."
    src = os.path.abspath(os.path.join(mount_dir, relative_path))
    root = os.path.abspath(mount_dir)
    if not src.startswith(root + os.sep) and src != root:
        return False, "Caminho fora do snapshot (bloqueado por segurança)."
    if not os.path.isfile(src):
        return False, "Arquivo não encontrado no snapshot."
    try:
        os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
        shutil.copy2(src, destination)
        return True, f"Arquivo restaurado em {destination}"
    except Exception as e:
        return False, str(e)


def create_restore_point(description="Gestor de Disco - antes de alteracoes"):
    """Cria um ponto de restauração do sistema (quando habilitado)."""
    if not is_admin():
        return False, "Criar ponto de restauração exige Administrador."
    safe = str(description).replace("'", "")[:120]
    ps = (
        f"Checkpoint-Computer -Description '{safe}' -RestorePointType 'MODIFY_SETTINGS' "
        "-ErrorAction Stop; 'OK'"
    )
    text = _ps(ps, timeout=300)
    return text == "OK", text


def list_restore_points():
    ps = (
        "Get-ComputerRestorePoint -ErrorAction SilentlyContinue | ForEach-Object {"
        " [PSCustomObject]@{SequenceNumber=$_.SequenceNumber;"
        " Description=[string]$_.Description;"
        " CreationTime=if($_.CreationTime){$_.CreationTime.ToString('o')}else{''};"
        " RestorePointType=[string]$_.RestorePointType} } | ConvertTo-Json -Compress -Depth 3"
    )
    return _json(_ps(ps, timeout=60))
