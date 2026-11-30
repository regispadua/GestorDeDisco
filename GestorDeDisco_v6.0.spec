# -*- mode: python ; coding: utf-8 -*-

SMART_BIN = 'C:/Program Files/smartmontools/bin/smartctl.exe'
DRIVEDB = 'C:/Program Files/smartmontools/bin/drivedb.h'

COMMON_HIDDEN = [
    'matplotlib', 'send2trash', 'psutil', 'pystray', 'pystray._win32',
    'PIL', 'PIL.Image', 'PIL.ImageTk', 'reportlab', 'reportlab.pdfgen',
    'reportlab.platypus', 'reportlab.lib', 'cryptography',
    'cryptography.hazmat.primitives.ciphers.aead',
    'disk_core', 'disk_tools', 'disk_filesystems', 'disk_media',
    'disk_timemachine', 'disk_mft', 'disk_monitor', 'disk_backup',
    'disk_photos', 'disk_report', 'disk_updater',
]

a = Analysis(
    ['disk_manager.py'],
    pathex=[],
    binaries=[(SMART_BIN, '.')],
    datas=[(DRIVEDB, '.')],
    hiddenimports=COMMON_HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='GestorDeDisco_v6.0',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

a_cli = Analysis(
    ['gdd_cli.py'],
    pathex=[],
    binaries=[(SMART_BIN, '.')],
    datas=[(DRIVEDB, '.')],
    hiddenimports=COMMON_HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz_cli = PYZ(a_cli.pure)

exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    a_cli.binaries,
    a_cli.datas,
    [],
    name='gdd',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
