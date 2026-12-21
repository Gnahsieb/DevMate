# -*- mode: python ; coding: utf-8 -*-
import sys

folder_build = '--onedir' in sys.argv[1:]

a = Analysis(
    ['manager.py'],
    pathex=['vendor-stable', 'vendor-stable/win32', 'vendor-stable/win32/lib'],
    binaries=[],
    datas=[('qml', 'qml'), ('project-manager-icon.png', '.'), ('project-manager.ico', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Windows 11 supplies the Universal CRT. The build host also exposes a private
# libheif copy on PATH, which must not be loaded by this Windows application.
a.binaries = [entry for entry in a.binaries if entry[0].lower() != 'ucrtbase.dll']
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [] if folder_build else a.binaries,
    [] if folder_build else a.datas,
    exclude_binaries=folder_build,
    name='项目管理器',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    # The app is installed in the current user's profile.
    runtime_tmpdir=None if folder_build else r'%LOCALAPPDATA%\ProjectManager\Runtime',
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['project-manager.ico'],
)

if folder_build:
    app = COLLECT(exe, a.binaries, a.datas, name='DevMate', upx=False)
