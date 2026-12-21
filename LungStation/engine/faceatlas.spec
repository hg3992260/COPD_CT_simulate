# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: freeze the Face-Atlas engine into resources/engine/.

Run from the repository root:

    pyinstaller --noconfirm --clean engine/faceatlas.spec
"""

import os
import sys

sys.setrecursionlimit(20000)

from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
hiddenimports = []

# VTK (volume rendering) + the numeric stack used by the bundled face-atlas skill.
for pkg in (
    "vtkmodules",
    "numpy",
    "scipy",
    "nibabel",
    "sklearn",
    "skimage",
    "matplotlib",
    "pydicom",
    "PIL",
):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    except Exception:                                   # noqa: BLE001
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

hiddenimports += [
    "faceatlas",
    "faceatlas.dcm",
    "faceatlas.mpr",
    "faceatlas.presets",
    "faceatlas.presets_slicer",
    "faceatlas.tools",
    "faceatlas.volume",
    "faceatlas.vr",
    "faceatlas.server",
    "faceatlas.session",
    "faceatlas.skill",
    "faceatlas.skillrun",
    "faceatlas.vgconvert",
    "faceatlas.history",
    "faceatlas.mcp",
    "faceatlas.mcp_stdio",
    "faceatlas.scriptrun",
]

# Conda keeps the C runtimes of _ctypes / _ssl / _sqlite3 / pyexpat in
# ``<base>/Library/bin``, which PyInstaller does not search when the build runs
# from a venv.  Without them the frozen exe dies before main():
#     ImportError: DLL load failed while importing _ctypes
for _lib in (
    "ffi.dll",                  # _ctypes
    "libexpat.dll",             # pyexpat
    "libssl-3-x64.dll",         # _ssl
    "libcrypto-3-x64.dll",      # _ssl
    "sqlite3.dll",              # _sqlite3
    "LIBBZ2.dll",               # _bz2
    "liblzma.dll",              # _lzma
):
    _path = os.path.join(sys.base_prefix, "Library", "bin", _lib)
    if os.path.isfile(_path):
        binaries.append((_path, "."))
    else:
        print(f"[faceatlas.spec] WARNING: {_lib} not found under {sys.base_prefix}")

a = Analysis(
    ["faceatlas_entry.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "PyQt5", "PySide6", "PySide2", "notebook", "IPython", "jupyter",
        "torch", "torchvision", "torchaudio", "tensorboard", "dask", "distributed",
        "pandas", "numba", "pyarrow", "cv2", "onnx", "onnxruntime",
        "sklearn.tests", "scipy.tests", "matplotlib.tests", "nibabel.tests",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="faceatlas",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,          # engine talks over stdout (FA_READY) and stdio (MCP)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="faceatlas",
)
