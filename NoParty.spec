# -*- mode: python ; coding: utf-8 -*-
import platform
import sys

sys.path.append("")
from jparty.version import version

uname = platform.uname()
arch = uname.machine
iconfile = "resources/icon.ico"

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("jparty/data/*", "data"),
        ("jparty/data/fonts/*", "data/fonts"),
        ("jparty/data/icons/*", "data/icons"),
        ("jparty/buzzer", "buzzer"),
    ],
    hiddenimports=[
        "segno",
        "PyQt6.QtMultimedia",
        "PyQt6.QtMultimediaWidgets",
        "numpy",
        "pyaudiowpatch",
        "_portaudiowpatch",
        "winrt.windows.media.control",
        "winrt.windows.foundation",
        "winrt.windows.foundation.collections",
        "winrt.windows.storage.streams",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NoParty",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=iconfile,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="NoParty",
)

print(f"Built NoParty for {uname.system} ({arch}) version {version}")
