# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import site
import shutil
import sys


ROOT = Path.cwd()
MODEL_CACHE_ROOTS = [
    Path.home()
    / "AppData"
    / "Roaming"
    / app_name
    / "models"
    / "models--Systran--faster-whisper-base.en"
    / "snapshots"
    for app_name in ("VoxDock", "LocalWhisperWidget")
]

binaries = []
datas = [(str(ROOT / "src" / "whisper_widget" / "ui" / "styles.qss"), "whisper_widget/ui")]
for model_cache in MODEL_CACHE_ROOTS:
    if model_cache.exists():
        snapshots = sorted(model_cache.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True)
        if snapshots:
            generated_model = ROOT / "build_assets" / "models" / "base.en"
            generated_model.mkdir(parents=True, exist_ok=True)
            for name in ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]:
                source = (snapshots[0] / name).resolve()
                if source.exists():
                    shutil.copy2(source, generated_model / name)
            datas.append((str(generated_model), "models/base.en"))
            break


def site_package_roots():
    roots = [Path(path) for path in site.getsitepackages()]
    roots.append(Path(sys.prefix) / "Lib" / "site-packages")
    deduped = []
    seen = set()
    for root in roots:
        key = str(root).lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(root)
    return deduped


for root in site_package_roots():
    nvidia_root = root / "nvidia"
    for package in ["cuda_runtime", "cuda_nvrtc", "cublas", "cudnn"]:
        dll_dir = nvidia_root / package / "bin"
        if dll_dir.exists():
            for dll in dll_dir.glob("*.dll"):
                binaries.append((str(dll), f"nvidia/{package}/bin"))

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(ROOT), str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoxDock",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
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
    upx=True,
    upx_exclude=[],
    name="VoxDock",
)
