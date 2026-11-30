# -*- coding: utf-8 -*-
"""Analise de sistemas de arquivos nao nativos do Windows (Linux/macOS) e leitor ext2/3/4.

Le apenas alguns KB de cada particao para identificar superblocos, e permite
navegar e extrair arquivos de volumes ext2/ext3/ext4 e de imagens .img sem
instalar drivers ou o WSL.
"""
import os
import json
import stat
import subprocess
import time
import ctypes

from disk_core import NO_WIN

SECTOR = 512

FS_EXT2 = "ext2"
FS_EXT3 = "ext3"
FS_EXT4 = "ext4"
FS_BTRFS = "Btrfs"
FS_XFS = "XFS"
FS_F2FS = "F2FS"
FS_SWAP = "Linux Swap"
FS_LUKS = "LUKS (criptografado)"
FS_APFS = "APFS (macOS)"
FS_HFS = "HFS+ (macOS)"
FS_ISO = "ISO 9660"
FS_UDF = "UDF"
FS_NTFS = "NTFS"
FS_EXFAT = "exFAT"
FS_FAT32 = "FAT32"
FS_FAT = "FAT"
FS_REFS = "ReFS"
FS_UNKNOWN = "Desconhecido"

GPT_HINTS = {
    "0fc63daf-8483-4772-8e79-3d69d8477de4": "Linux (ext4/Btrfs/XFS)",
    "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f": "Linux Swap",
    "e6d6d379-f507-44c2-a23c-238f2a3df928": "Linux LVM",
    "7c3457ef-0000-11aa-aa11-00306543ecac": "APFS (macOS)",
    "48465300-0000-11aa-aa11-00306543ecac": "HFS+ (macOS)",
}

MBR_HINTS = {
    "0x83": "Linux",
    "0x82": "Linux Swap",
    "0xaf": "HFS+ (macOS)",
    "0xa8": "APFS (macOS)",
}


def volume_info_windows(letter):
    """Info do volume sem Admin (GetVolumeInformation/GetDiskFreeSpaceEx)."""
    if not letter:
        return None
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        root = f"{letter.rstrip(':')}:\\"
        name = ctypes.create_unicode_buffer(261)
        fsname = ctypes.create_unicode_buffer(261)
        serial = ctypes.c_uint()
        maxlen = ctypes.c_uint()
        flags = ctypes.c_uint()
        ok = k32.GetVolumeInformationW(root, name, 261, ctypes.byref(serial),
                                       ctypes.byref(maxlen), ctypes.byref(flags), fsname, 261)
        if not ok:
            return None
        free = ctypes.c_ulonglong()
        total = ctypes.c_ulonglong()
        total_free = ctypes.c_ulonglong()
        k32.GetDiskFreeSpaceExW(root, ctypes.byref(free), ctypes.byref(total),
                                ctypes.byref(total_free))
        fs = fsname.value or FS_UNKNOWN
        return {
            "fs": fs, "label": name.value, "uuid": f"{serial.value:08X}",
            "block_size": 0, "total": total.value, "free": total_free.value,
            "features": [], "encrypted": False,
            "detail": "Volume do Windows", "probed": True,
        }
    except Exception:
        return None


def _u16(b, o):
    return int.from_bytes(b[o:o + 2], "little")


def _u32(b, o):
    return int.from_bytes(b[o:o + 4], "little")


def _u64(b, o):
    return int.from_bytes(b[o:o + 8], "little")


def _u16be(b, o):
    return int.from_bytes(b[o:o + 2], "big")


def _u32be(b, o):
    return int.from_bytes(b[o:o + 4], "big")


def _u64be(b, o):
    return int.from_bytes(b[o:o + 8], "big")


def _text(b):
    return b.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()


class RawSource:
    """Le um arquivo, imagem ou dispositivo fisico do Windows (\\\\.\\PhysicalDriveN)."""

    def __init__(self, path, size=None):
        self.path = path
        self.size = size
        self.raw = path.startswith("\\\\.\\") or path.startswith("//./")
        self.fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        if self.size is None:
            try:
                self.size = os.lseek(self.fd, 0, os.SEEK_END)
            except Exception:
                self.size = None

    def read(self, offset, size):
        if offset < 0 or size <= 0:
            return b""
        if self.raw:
            start = offset - (offset % SECTOR)
            end = ((offset + size + SECTOR - 1) // SECTOR) * SECTOR
            skip = offset - start
        else:
            start, end, skip = offset, offset + size, 0
        try:
            os.lseek(self.fd, start, os.SEEK_SET)
        except Exception:
            return b""
        chunks = []
        remaining = end - start
        while remaining > 0:
            try:
                b = os.read(self.fd, min(remaining, 8 * 1024 * 1024))
            except OSError:
                break
            if not b:
                break
            chunks.append(b)
            remaining -= len(b)
        data = b"".join(chunks)
        return data[skip:skip + size]

    def close(self):
        try:
            os.close(self.fd)
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _probe_ext(sb):
    if _u16(sb, 56) != 0xEF53:
        return None
    compat = _u32(sb, 92)
    incompat = _u32(sb, 96)
    ro_compat = _u32(sb, 100)
    log_bs = _u32(sb, 24)
    if log_bs > 6:
        return None
    bs = 1024 << log_bs
    blocks = _u32(sb, 4) | ((_u32(sb, 0x150) << 32) if (incompat & 0x80) else 0)
    free = _u32(sb, 12) | ((_u32(sb, 0x158) << 32) if (incompat & 0x80) else 0)
    if incompat & 0x40 or incompat & 0x80 or incompat & 0x200:
        kind = FS_EXT4
    elif compat & 0x4:
        kind = FS_EXT3
    else:
        kind = FS_EXT2
    feats = []
    if compat & 0x4:
        feats.append("journal")
    if compat & 0x20:
        feats.append("dir_index")
    if incompat & 0x2:
        feats.append("filetype")
    if incompat & 0x40:
        feats.append("extents")
    if incompat & 0x80:
        feats.append("64bit")
    if incompat & 0x200:
        feats.append("flex_bg")
    if ro_compat & 0x400:
        feats.append("metadata_csum")
    if ro_compat & 0x8:
        feats.append("huge_file")
    return {
        "fs": kind,
        "label": _text(sb[120:136]),
        "uuid": _format_uuid(sb[104:120]),
        "block_size": bs,
        "total": blocks * bs,
        "free": free * bs,
        "features": feats,
        "encrypted": False,
        "detail": f"inodes={_u32(sb, 0)} blocos/grupo={_u32(sb, 32) or '-'}",
    }


def _format_uuid(b):
    if len(b) < 16 or not any(b):
        return ""
    h = b.hex()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _probe_btrfs(sb):
    if sb[0x40:0x48] != b"_BHRfS_M":
        return None
    sectorsize = _u32(sb, 0x90)
    nodesize = _u32(sb, 0x94)
    total = _u64(sb, 0x70)
    used = _u64(sb, 0x78)
    fsid = _format_uuid(sb[0x20:0x30])
    return {
        "fs": FS_BTRFS,
        "label": _text(sb[0x12B:0x22B]),
        "uuid": fsid,
        "block_size": sectorsize,
        "total": total or (_u64(sb, 0x48) * sectorsize),
        "free": max(0, (total - used)) if total else 0,
        "features": [f"nodesize={nodesize}"] if nodesize else [],
        "encrypted": False,
        "detail": f"dispositivos={_u64(sb, 0x88)}",
    }


def _probe_xfs(sb):
    if sb[0:4] != b"XFSB":
        return None
    bs = _u32be(sb, 4)
    blocks = _u64be(sb, 8)
    free_blocks = _u64be(sb, 144)
    version = _u16be(sb, 100)
    feats = ["v5" if version & 0x000F >= 5 else f"v{version & 0x000F}"]
    if version & 0x0100:
        feats.append("attr2")
    if version & 0x0800:
        feats.append("crc")
    return {
        "fs": FS_XFS,
        "label": _text(sb[108:120]),
        "uuid": _format_uuid(sb[32:48]),
        "block_size": bs,
        "total": blocks * bs,
        "free": free_blocks * bs,
        "features": feats,
        "encrypted": False,
        "detail": f"inodes={_u64be(sb, 128)} livre={_u64be(sb, 136)}",
    }


def _probe_f2fs(sb):
    if _u32(sb, 0) != 0xF2F52010:
        return None
    bs = 1 << _u32(sb, 10) if _u32(sb, 10) < 32 else 4096
    blocks = _u64(sb, 16)
    return {
        "fs": FS_F2FS,
        "label": _text(sb[108:124]),
        "uuid": _format_uuid(sb[88:104]),
        "block_size": bs,
        "total": blocks * bs,
        "free": 0,
        "features": [f"secoes={_u32(sb, 24)}"],
        "encrypted": False,
        "detail": "free space nao exposto no superbloco",
    }


def _probe_luks(sb):
    if sb[0:6] != b"LUKS\xba\xbe":
        return None
    version = _u16be(sb, 6)
    label = ""
    if version == 2:
        label = _text(sb[24:72])
        uuid = _text(sb[168:208])
        cipher = _text(sb[72:104])
    else:
        cipher = _text(sb[8:40])
        label = ""
        uuid = _text(sb[168:208])
    return {
        "fs": FS_LUKS,
        "label": label,
        "uuid": uuid,
        "block_size": 0,
        "total": 0,
        "free": 0,
        "features": [f"LUKS{version}", cipher or "XTS"],
        "encrypted": True,
        "detail": "Volume criptografado: precisa da senha/chave para leitura",
    }


def _probe_apfs(sb):
    if sb[32:36] != b"NXSB":
        return None
    bs = _u32(sb, 36)
    blocks = _u64(sb, 40)
    return {
        "fs": FS_APFS,
        "label": "Container APFS",
        "uuid": _format_uuid(sb[72:88]),
        "block_size": bs,
        "total": blocks * bs,
        "free": 0,
        "features": [],
        "encrypted": False,
        "detail": f"volumes={_u32(sb, 180) or '?'} (possivel FileVault por volume)",
    }


def _probe_hfs(sb):
    sig = _u16be(sb, 0)
    if sig not in (0x482B, 0x4858):
        return None
    bs = _u32be(sb, 40)
    total = _u32be(sb, 44)
    free = _u32be(sb, 48)
    name_len = _u16be(sb, 112)
    name = ""
    if 0 < name_len <= 255:
        try:
            name = sb[114:114 + name_len * 2].decode("utf-16-be", "replace")
        except Exception:
            name = ""
    feats = ["HFSX (case-sensitive)" if sig == 0x4858 else "HFS+"]
    return {
        "fs": FS_HFS,
        "label": name,
        "uuid": "",
        "block_size": bs,
        "total": total * bs,
        "free": free * bs,
        "features": feats,
        "encrypted": False,
        "detail": f"arquivos={_u32be(sb, 32)} pastas={_u32be(sb, 36)}",
    }


def _probe_iso(sb):
    if sb[1:6] != b"CD001":
        return None
    label = sb[40:72].decode("ascii", "replace").split("\x00", 1)[0].strip()
    blocks = _u32(sb, 80)
    bs = _u16(sb, 128) or 2048
    return {
        "fs": FS_ISO,
        "label": label,
        "uuid": "",
        "block_size": bs,
        "total": blocks * bs,
        "free": 0,
        "features": ["Joliet" if b"%/" in sb else "ISO 9660"],
        "encrypted": False,
        "detail": "Imagem somente leitura",
    }


def _probe_ntfs(hdr):
    if hdr[3:11] != b"NTFS    ":
        return None
    sector = _u16(hdr, 11) or 512
    spc = hdr[13] or 1
    total_sectors = _u64(hdr, 40)
    return {
        "fs": FS_NTFS,
        "label": "",
        "uuid": "",
        "block_size": sector * spc,
        "total": total_sectors * sector,
        "free": 0,
        "features": [],
        "encrypted": False,
        "detail": "Volume NTFS do Windows",
    }


def _probe_exfat(hdr):
    if hdr[3:11] != b"EXFAT   ":
        return None
    sector = 1 << hdr[108] if hdr[108] < 16 else 512
    spc = 1 << hdr[109] if hdr[109] < 16 else 1
    length = _u64(hdr, 72)
    label = hdr[120:142].decode("utf-16-le", "replace").strip("\x00 ")
    return {
        "fs": FS_EXFAT,
        "label": label,
        "uuid": "",
        "block_size": sector * spc,
        "total": length * sector,
        "free": 0,
        "features": [],
        "encrypted": False,
        "detail": "Volume exFAT",
    }


def _probe_fat(hdr):
    label = hdr[71:82].decode("latin-1", "replace").strip()
    fstype = hdr[82:90].decode("latin-1", "replace").strip()
    if not fstype.startswith("FAT"):
        fstype = hdr[54:62].decode("latin-1", "replace").strip()
        label = hdr[43:54].decode("latin-1", "replace").strip()
        if not fstype.startswith("FAT"):
            return None
    sector = _u16(hdr, 11) or 512
    spc = hdr[13] or 1
    total = _u16(hdr, 19) or _u32(hdr, 32)
    kind = FS_FAT32 if fstype == "FAT32" else FS_FAT
    return {
        "fs": kind,
        "label": label,
        "uuid": "",
        "block_size": sector * spc,
        "total": total * sector,
        "free": 0,
        "features": [fstype],
        "encrypted": False,
        "detail": "Volume FAT",
    }


def _probe_swap(sb):
    if sb[4086:4096] != b"SWAPSPACE2":
        return None
    return {
        "fs": FS_SWAP,
        "label": _text(sb[1052:1068]),
        "uuid": _format_uuid(sb[1036:1052]),
        "block_size": 4096,
        "total": 0,
        "free": 0,
        "features": ["swap"],
        "encrypted": False,
        "detail": f"versao={_u32(sb, 1024)}",
    }


def _probe_udf(sb):
    ident = sb[1:6]
    if ident not in (b"NSR02", b"NSR03"):
        return None
    return {
        "fs": FS_UDF,
        "label": "",
        "uuid": "",
        "block_size": 2048,
        "total": 0,
        "free": 0,
        "features": [ident.decode()],
        "encrypted": False,
        "detail": "UDF (DVD/Blu-ray)",
    }


def probe_volume(source, offset=0):
    """Detecta o sistema de arquivos de uma particao/imagem a partir do superbloco."""
    try:
        hdr = source.read(offset, 512)
        sb = source.read(offset + 1024, 2048)
        swap = source.read(offset, 4096)
        btr = source.read(offset + 0x10000, 0x300)
        iso = source.read(offset + 0x8000, 2048)
        apfs = source.read(offset, 4096)
    except Exception as e:
        return {"fs": FS_UNKNOWN, "label": "", "error": str(e), "encrypted": False}
    for fn, data in (
        (_probe_ext, sb),
        (_probe_swap, swap),
        (_probe_f2fs, sb),
        (_probe_btrfs, btr),
        (_probe_xfs, hdr),
        (_probe_apfs, apfs),
        (_probe_hfs, sb),
        (_probe_luks, apfs),
        (_probe_iso, iso),
        (_probe_udf, iso),
        (_probe_ntfs, hdr),
        (_probe_exfat, hdr),
        (_probe_fat, hdr),
    ):
        try:
            info = fn(data)
        except Exception:
            info = None
        if info:
            info.setdefault("features", [])
            info.setdefault("detail", "")
            info.setdefault("encrypted", False)
            info.setdefault("uuid", "")
            info.setdefault("label", "")
            info["probed"] = True
            return info
    return {
        "fs": FS_UNKNOWN, "label": "", "uuid": "", "block_size": 0,
        "total": 0, "free": 0, "features": [], "encrypted": False,
        "detail": "Assinatura nao reconhecida", "probed": True,
    }


# ---------------------------------------------------------------------------
# Leitor ext2 / ext3 / ext4 (somente leitura)
# ---------------------------------------------------------------------------
INODE_DIR = 0x4000
INODE_REG = 0x8000
INODE_LNK = 0xA000

FTYPE_NAMES = {1: "Arquivo", 2: "Pasta", 3: "Char dev", 4: "Block dev",
               5: "FIFO", 6: "Socket", 7: "Link"}


def _mode_kind(mode):
    if mode & 0xF000 == INODE_DIR:
        return "Pasta"
    if mode & 0xF000 == INODE_REG:
        return "Arquivo"
    if mode & 0xF000 == INODE_LNK:
        return "Link"
    return "Especial"


class ExtVolume:
    """Navegador somente-leitura de ext2/ext3/ext4, inclusive imagens .img."""

    def __init__(self, source, offset=0):
        self.src = source
        self.base = offset
        sb = source.read(offset + 1024, 1024)
        if len(sb) < 256 or _u16(sb, 56) != 0xEF53:
            raise ValueError("Nao e um volume ext2/ext3/ext4 valido.")
        self.sb = sb
        self.compat = _u32(sb, 92)
        self.incompat = _u32(sb, 96)
        self.ro_compat = _u32(sb, 100)
        self.block_size = 1024 << _u32(sb, 24)
        self.inodes_count = _u32(sb, 0)
        self.blocks_count = _u32(sb, 4)
        self.free_blocks = _u32(sb, 12)
        self.inodes_per_group = _u32(sb, 40) or 1
        self.inode_size = _u16(sb, 88) or 128
        self.first_data_block = _u32(sb, 20)
        self.desc_size = _u16(sb, 254) if (self.incompat & 0x80) else 32
        if self.desc_size < 32:
            self.desc_size = 32
        self.gdt_block = 2 if self.block_size == 1024 else 1
        blocks_per_group = _u32(sb, 32) or 8192
        self.group_count = max(1, (self.blocks_count - self.first_data_block + blocks_per_group - 1) // blocks_per_group)
        self._gd_cache = {}
        self.label = _text(sb[120:136])
        self.uuid = _format_uuid(sb[104:120])
        if self.incompat & 0x40 or self.incompat & 0x80 or self.incompat & 0x200:
            self.kind = FS_EXT4
        elif self.compat & 0x4:
            self.kind = FS_EXT3
        else:
            self.kind = FS_EXT2

    # -- group descriptors / inodes --
    def _group_desc(self, group):
        if group in self._gd_cache:
            return self._gd_cache[group]
        off = self.base + self.gdt_block * self.block_size + group * self.desc_size
        gd = self.src.read(off, self.desc_size)
        if len(gd) < 32:
            raise IOError("Nao foi possivel ler o descritor de grupo.")
        self._gd_cache[group] = gd
        return gd

    def _inode_table_block(self, group):
        gd = self._group_desc(group)
        lo = _u32(gd, 8)
        hi = _u32(gd, 40) if self.desc_size >= 64 else 0
        return lo | (hi << 32)

    def inode(self, ino):
        if ino < 1 or ino > self.inodes_count:
            raise ValueError(f"Inode invalido: {ino}")
        group = (ino - 1) // self.inodes_per_group
        index = (ino - 1) % self.inodes_per_group
        off = self.base + self._inode_table_block(group) * self.block_size + index * self.inode_size
        raw = self.src.read(off, self.inode_size)
        if len(raw) < 100:
            raise IOError("Nao foi possivel ler o inode.")
        return raw

    @staticmethod
    def _inode_size(raw):
        mode = _u16(raw, 0)
        size = _u32(raw, 4)
        if mode & 0xF000 == INODE_REG and len(raw) >= 112:
            size |= _u32(raw, 108) << 32
        return size

    def volume_info(self):
        bs = self.block_size
        return {
            "fs": self.kind,
            "label": self.label,
            "uuid": self.uuid,
            "block_size": bs,
            "total": self.blocks_count * bs,
            "free": self.free_blocks * bs,
            "features": [n for n, f in (("journal", self.compat & 0x4), ("dir_index", self.compat & 0x20),
                                         ("extents", self.incompat & 0x40), ("64bit", self.incompat & 0x80),
                                         ("flex_bg", self.incompat & 0x200), ("metadata_csum", self.ro_compat & 0x400)) if f],
            "encrypted": False,
            "detail": f"inodes={self.inodes_count} blocos={self.blocks_count}",
        }

    # -- extent / block maps --
    def _extent_runs(self, raw, node_block, depth, out, limit):
        data = self.src.read(self.base + node_block * self.block_size, self.block_size)
        if len(data) < 12 or _u16(data, 0) != 0xF30A:
            return
        entries = _u16(data, 2)
        for i in range(entries):
            eo = 12 + i * 12
            if eo + 12 > len(data):
                break
            if depth == 0:
                logical = _u32(data, eo)
                length = _u16(data, eo + 4)
                unwritten = length > 32768
                if unwritten:
                    length -= 32768
                start = ((_u16(data, eo + 6)) << 32) | _u32(data, eo + 8)
                if length <= 0:
                    continue
                out.append((logical * self.block_size, start * self.block_size,
                            length * self.block_size, unwritten))
                if len(out) > limit:
                    return
            else:
                child = _u32(data, eo + 4) | (_u16(data, eo + 8) << 32)
                self._extent_runs(raw, child, depth - 1, out, limit)

    def _pointer_block(self, block):
        if not block:
            return []
        data = self.src.read(self.base + block * self.block_size, self.block_size)
        return [_u32(data, i * 4) for i in range(len(data) // 4)]

    def _blockmap_runs(self, raw, size, out):
        bs = self.block_size
        iblocks = [_u32(raw, 40 + i * 4) for i in range(15)]
        blocks_needed = (size + bs - 1) // bs
        for i in range(min(12, blocks_needed)):
            if iblocks[i]:
                out.append((i * bs, iblocks[i] * bs, bs, False))
        per = bs // 4
        produced = 12

        def emit(indirect, level):
            nonlocal produced
            pointers = self._pointer_block(indirect)
            for p in pointers:
                if produced >= blocks_needed:
                    return
                if level == 1:
                    if p:
                        out.append((produced * bs, p * bs, bs, False))
                    produced += 1
                else:
                    if p:
                        emit(p, level - 1)

        if blocks_needed > 12 and iblocks[12]:
            emit(iblocks[12], 1)
        if blocks_needed > 12 + per and iblocks[13]:
            emit(iblocks[13], 2)
        if blocks_needed > 12 + per + per * per and iblocks[14]:
            emit(iblocks[14], 3)

    def runs(self, raw):
        size = self._inode_size(raw)
        out = []
        if self.incompat & 0x40 and _u16(raw, 40) == 0xF30A:
            depth = _u16(raw, 46)
            out = self._extent_runs_inline(raw, depth, out)
        else:
            self._blockmap_runs(raw, size, out)
        out.sort()
        return size, out

    def _extent_runs_inline(self, raw, depth, out):
        data = raw[40:100]
        if len(data) < 12 or _u16(data, 0) != 0xF30A:
            return out
        entries = _u16(data, 2)
        for i in range(entries):
            eo = 12 + i * 12
            if eo + 12 > len(data):
                break
            if depth == 0:
                logical = _u32(data, eo)
                length = _u16(data, eo + 4)
                unwritten = length > 32768
                if unwritten:
                    length -= 32768
                start = (_u16(data, eo + 6) << 32) | _u32(data, eo + 8)
                if length > 0:
                    out.append((logical * self.block_size, start * self.block_size,
                                length * self.block_size, unwritten))
            else:
                child = _u32(data, eo + 4) | (_u16(data, eo + 8) << 32)
                self._extent_runs(raw, child, depth - 1, out, 4096)
        return out

    def read_data(self, raw, max_bytes=None):
        size, runs = self.runs(raw)
        limit = size if max_bytes is None else min(size, max_bytes)
        buf = bytearray(limit)
        for logical, phys, length, unwritten in runs:
            if logical >= limit:
                break
            n = min(length, limit - logical)
            if unwritten:
                continue
            chunk = self.src.read(self.base + phys, n)
            buf[logical:logical + len(chunk)] = chunk
        return bytes(buf)

    # -- directories --
    def listdir(self, ino):
        raw = self.inode(ino)
        if _u16(raw, 0) & 0xF000 != INODE_DIR:
            raise ValueError("O inode nao e uma pasta.")
        data = self.read_data(raw)
        entries = []
        pos = 0
        while pos + 8 <= len(data):
            child = _u32(data, pos)
            rec_len = _u16(data, pos + 4)
            name_len = data[pos + 6]
            ftype = data[pos + 7]
            if rec_len < 8 or rec_len > len(data) - pos:
                break
            if child and name_len and pos + 8 + name_len <= len(data):
                name = data[pos + 8:pos + 8 + name_len].decode("utf-8", "replace")
                if name not in (".", ".."):
                    try:
                        iraw = self.inode(child)
                        isize = self._inode_size(iraw)
                        mode = _u16(iraw, 0)
                        kind = _mode_kind(mode) if ftype == 0 else FTYPE_NAMES.get(ftype, "?")
                    except Exception:
                        isize, kind = 0, "?"
                    entries.append({"name": name, "inode": child, "type": kind, "size": isize})
            pos += rec_len
        entries.sort(key=lambda e: (e["type"] != "Pasta", e["name"].lower()))
        return entries

    def read_file(self, ino):
        raw = self.inode(ino)
        if _u16(raw, 0) & 0xF000 == INODE_LNK and _u32(raw, 28) == 0:
            return raw[40:40 + self._inode_size(raw)].split(b"\x00", 1)[0]
        return self.read_data(raw)

    def extract(self, ino, dest_path, progress_cb=None):
        raw = self.inode(ino)
        kind = _mode_kind(_u16(raw, 0))
        if kind == "Link":
            target = self.read_file(ino).decode("utf-8", "replace")
            try:
                with open(dest_path + ".symlink.txt", "w", encoding="utf-8") as f:
                    f.write(f"Link simbolico para: {target}\n")
            except Exception:
                pass
            return 0
        size, runs = self.runs(raw)
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)) or ".", exist_ok=True)
        written = 0
        with open(dest_path, "wb") as f:
            for logical, phys, length, unwritten in runs:
                if logical >= size:
                    break
                n = min(length, size - logical)
                if not unwritten:
                    offset = 0
                    while offset < n:
                        piece = min(n - offset, 32 * 1024 * 1024)
                        data = self.src.read(self.base + phys + offset, piece)
                        f.write(data)
                        written += len(data)
                        offset += piece
                if progress_cb:
                    progress_cb(min(100, int(written * 100 / max(1, size))))
        return written


# ---------------------------------------------------------------------------
# Enumeracao de discos/particoes e imagens
# ---------------------------------------------------------------------------
def list_all_partitions():
    """Todas as particoes, com ou sem letra, incluindo as de Linux/macOS."""
    ps = (
        "$disks=@{}; Get-Disk | ForEach-Object { $disks[[string]$_.Number]=$_ };"
        "Get-Partition | ForEach-Object {"
        "  $d=$disks[[string]$_.DiskNumber];"
        "  [PSCustomObject]@{"
        "    DiskNumber=$_.DiskNumber; PartitionNumber=$_.PartitionNumber;"
        "    DriveLetter=([string]$_.DriveLetter).Trim([char]0).Trim();"
        "    Size=$_.Size; Offset=$_.Offset; Type=$_.Type;"
        "    MbrType=$_.MbrType; GptType=[string]$_.GptType;"
        "    Style=if($d){$d.PartitionStyle}else{''};"
        "    Model=if($d){$d.FriendlyName}else{''};"
        "    BusType=if($d){$d.BusType}else{''};"
        "    IsBoot=if($d){$d.IsBoot}else{$false}"
        "  }"
        "} | ConvertTo-Json -Compress -Depth 4"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=30, creationflags=NO_WIN)
        data = json.loads(out.stdout.strip() or "[]")
        return [data] if isinstance(data, dict) else data
    except Exception:
        return []


def analyze_disks(partitions=None, progress_cb=None):
    """Le o superbloco de cada particao. Precisa de Administrador para discos fisicos."""
    parts = partitions if partitions is not None else list_all_partitions()
    results = []
    handles = {}
    total = len(parts)
    for i, p in enumerate(parts):
        dn = p.get("DiskNumber")
        off = p.get("Offset") or 0
        item = dict(p)
        item["fs"] = FS_UNKNOWN
        item["label"] = ""
        item["total"] = 0
        item["free"] = 0
        item["features"] = []
        item["encrypted"] = False
        item["error"] = ""
        try:
            dev = f"\\\\.\\PhysicalDrive{int(dn)}"
            if dev not in handles:
                handles[dev] = RawSource(dev)
            info = probe_volume(handles[dev], int(off))
            item.update(info)
            if info.get("fs") == FS_UNKNOWN:
                fs_guess = p.get("Type") or ""
                if "Linux" in fs_guess:
                    item["error"] = "Particao Linux sem superbloco reconhecido"
        except Exception as e:
            letter = (p.get("DriveLetter") or "").strip()
            hint = volume_info_windows(letter) if letter else None
            if hint:
                item.update(hint)
            else:
                gpt = str(p.get("GptType") or "").strip("{}").lower()
                mbr = str(p.get("MbrType") or "").strip().lower()
                guess = GPT_HINTS.get(gpt) or MBR_HINTS.get(mbr)
                if guess:
                    item["fs"] = guess
                    item["detail"] = "Tipo da particao indica este sistema (superbloco exige Administrador)"
                elif isinstance(e, PermissionError):
                    item["error"] = "Necessita Administrador para ler o disco fisico"
                else:
                    item["error"] = str(e)
        results.append(item)
        if progress_cb:
            progress_cb(int((i + 1) * 100 / max(1, total)), f"Analisando particao {i + 1} de {total}...")
    for h in handles.values():
        h.close()
    return results


def probe_image(path):
    with RawSource(path) as src:
        info = probe_volume(src, 0)
        if info.get("fs") in (FS_EXT2, FS_EXT3, FS_EXT4):
            info["ext"] = ExtVolume(src, 0).volume_info()
    return info


def open_ext(path, offset=0):
    """Abre um volume/imagem ext para navegacao (mantem o arquivo aberto)."""
    src = RawSource(path)
    try:
        return ExtVolume(src, offset), src
    except Exception:
        src.close()
        raise


def _safe_name(name):
    for ch in '\\/:*?"<>|':
        name = name.replace(ch, "_")
    return name.rstrip(". ") or "_"


def extract_tree(vol, ino, name, dest_dir, progress_cb=None, counter=None):
    """Extrai um arquivo ou pasta recursivamente de um volume ext."""
    if counter is None:
        counter = {"files": 0, "bytes": 0}
    info = vol.inode(ino)
    kind = _mode_kind(_u16(info, 0))
    target = os.path.join(dest_dir, _safe_name(name))
    if kind == "Pasta":
        os.makedirs(target, exist_ok=True)
        for entry in vol.listdir(ino):
            extract_tree(vol, entry["inode"], entry["name"], target, progress_cb, counter)
    elif kind == "Arquivo":
        written = vol.extract(ino, target, progress_cb)
        counter["files"] += 1
        counter["bytes"] += written
    elif kind == "Link":
        try:
            link = vol.read_file(ino).decode("utf-8", "replace")
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            with open(target + ".symlink.txt", "w", encoding="utf-8") as f:
                f.write(f"Link simbolico para: {link}\n")
            counter["files"] += 1
        except Exception:
            pass
    return counter

