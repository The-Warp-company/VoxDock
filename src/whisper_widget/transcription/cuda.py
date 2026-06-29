from __future__ import annotations

import ctypes
import os
import site
import sys
from dataclasses import dataclass
from pathlib import Path


_DLL_DIRECTORY_HANDLES: list[object] = []
_DLL_DIRECTORIES_ADDED: set[str] = set()
_NVIDIA_RUNTIME_PACKAGES = ("cuda_runtime", "cuda_nvrtc", "cublas", "cudnn")
_REQUIRED_CUDA_DLLS = (
    "cudart64_12.dll",
    "cublas64_12.dll",
    "cublasLt64_12.dll",
    "cudnn64_8.dll",
)


@dataclass(frozen=True)
class CudaStatus:
    available: bool
    message: str
    gpu_detected: bool = False
    runtime_detected: bool = False


def check_cuda_runtime() -> CudaStatus:
    gpu_detected = _cuda_device_count() > 0
    _add_cuda_dll_directories()

    missing: list[str] = []
    for dll_name in _REQUIRED_CUDA_DLLS:
        try:
            ctypes.WinDLL(dll_name)
        except OSError:
            missing.append(dll_name)

    if missing:
        if gpu_detected:
            return CudaStatus(
                available=False,
                gpu_detected=True,
                runtime_detected=False,
                message=(
                    "NVIDIA GPU detected, but CUDA runtime DLLs are incomplete. Missing "
                    + ", ".join(missing)
                    + ". Reinstall the CUDA-enabled app package or install CUDA 12 runtime and cuDNN 8."
                ),
            )
        return CudaStatus(
            available=False,
            gpu_detected=False,
            runtime_detected=False,
            message=(
                "NVIDIA CUDA is not ready. Missing "
                + ", ".join(missing)
                + ". Using CPU local transcription."
            ),
        )

    return CudaStatus(
        available=True,
        gpu_detected=gpu_detected,
        runtime_detected=True,
        message="NVIDIA CUDA runtime detected.",
    )


def _cuda_device_count() -> int:
    try:
        import ctranslate2
    except Exception:
        return 0

    try:
        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return 0


def _add_cuda_dll_directories() -> None:
    for directory in _candidate_cuda_bin_dirs():
        key = str(directory.resolve()).lower()
        if key in _DLL_DIRECTORIES_ADDED:
            continue
        try:
            handle = os.add_dll_directory(str(directory))
        except (FileNotFoundError, OSError, AttributeError):
            continue
        _DLL_DIRECTORY_HANDLES.append(handle)
        _DLL_DIRECTORIES_ADDED.add(key)


def _candidate_cuda_bin_dirs() -> list[Path]:
    candidates: list[Path] = []
    for env_name in ["CUDA_PATH", "CUDA_HOME"]:
        value = os.environ.get(env_name)
        if value:
            candidates.append(Path(value) / "bin")

    for root in _python_package_roots():
        nvidia_root = root / "nvidia"
        candidates.extend(nvidia_root / package / "bin" for package in _NVIDIA_RUNTIME_PACKAGES)

    cuda_root = Path("C:/Program Files/NVIDIA GPU Computing Toolkit/CUDA")
    if cuda_root.exists():
        candidates.extend(sorted((path / "bin" for path in cuda_root.glob("v12*")), reverse=True))

    return [path for path in _dedupe_paths(candidates) if path.exists()]


def _python_package_roots() -> list[Path]:
    roots: list[Path] = []

    frozen_internal = getattr(sys, "_MEIPASS", None)
    if frozen_internal:
        roots.append(Path(frozen_internal))

    if getattr(sys, "frozen", False):
        executable_dir = Path(sys.executable).resolve().parent
        roots.append(executable_dir)
        roots.append(executable_dir / "_internal")

    roots.extend(Path(path) for path in site.getsitepackages())
    roots.append(Path(sys.prefix) / "Lib" / "site-packages")
    return _dedupe_paths(roots)


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    deduped: list[Path] = []
    for path in paths:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(path)
    return deduped
