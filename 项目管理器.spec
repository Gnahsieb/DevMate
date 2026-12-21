# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['manager.py'],
    pathex=['vendor-stable'],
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
    a.binaries,
    a.datas,
    [],
    name='项目管理器',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    # The app is installed in the current user's profile.
    runtime_tmpdir=r'%LOCALAPPDATA%\ProjectManager\Runtime',
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['project-manager.ico'],
)
