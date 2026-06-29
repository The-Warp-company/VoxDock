from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AudioInputDevice:
    id: int
    name: str
    hostapi: str
    max_input_channels: int
    default_samplerate: float
    short_name: str

    @property
    def display_name(self) -> str:
        return self.short_name

    @property
    def detail_name(self) -> str:
        return f"{self.name} ({self.hostapi}, {int(self.default_samplerate)} Hz)"


def _load_sounddevice() -> Any | None:
    try:
        import sounddevice as sd
    except Exception:
        return None
    return sd


def list_input_devices() -> list[AudioInputDevice]:
    sd = _load_sounddevice()
    if sd is None:
        return []

    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return []

    raw_inputs: list[AudioInputDevice] = []
    for index, device in enumerate(devices):
        try:
            max_input_channels = int(device.get("max_input_channels", 0))
        except AttributeError:
            max_input_channels = int(device["max_input_channels"])

        if max_input_channels <= 0:
            continue

        hostapi_index = int(device.get("hostapi", 0))
        hostapi_name = "Unknown"
        if 0 <= hostapi_index < len(hostapis):
            hostapi_name = str(hostapis[hostapi_index].get("name", "Unknown"))

        raw_name = str(device.get("name", f"Input {index}"))
        raw_inputs.append(
            AudioInputDevice(
                id=index,
                name=raw_name,
                hostapi=hostapi_name,
                max_input_channels=max_input_channels,
                default_samplerate=float(device.get("default_samplerate", 0.0)),
                short_name=clean_device_name(raw_name),
            )
        )

    return _filter_preferred_devices(raw_inputs, sd)


def get_default_input_device() -> AudioInputDevice | None:
    sd = _load_sounddevice()
    inputs = list_input_devices()
    if not inputs:
        return None

    if sd is None:
        return inputs[0]

    try:
        default_device = sd.default.device
        input_id = default_device[0] if isinstance(default_device, (list, tuple)) else default_device
        input_id = int(input_id)
    except Exception:
        input_id = -1

    for device in inputs:
        if device.id == input_id:
            return device

    return inputs[0]


def get_input_device_by_id(device_id: int | None) -> AudioInputDevice | None:
    if device_id is None:
        return get_default_input_device()

    for device in list_input_devices():
        if device.id == device_id:
            return device
    return None


def clean_device_name(name: str) -> str:
    clean = re.sub(r"\s+", " ", name.replace("\r", " ").replace("\n", " ")).strip()
    clean = re.sub(r"\s*\([^)]*$", "", clean).strip() if clean.count("(") > clean.count(")") else clean

    if "@System32" in clean:
        prefix = clean.split("(", 1)[0].strip() or "Headset"
        matches = re.findall(r"\(([^()]+)\)", clean)
        product = _clean_parenthetical(matches[-1]) if matches else ""
        return f"{prefix} ({product})" if product else prefix

    return clean


def _clean_parenthetical(value: str) -> str:
    value = value.replace(";", " ").replace("%0", " ").replace("%1", " ")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _filter_preferred_devices(devices: list[AudioInputDevice], sd: Any) -> list[AudioInputDevice]:
    usable = [device for device in devices if _is_probable_microphone(device) and _can_open_device(sd, device)]
    if not usable:
        usable = [device for device in devices if _can_open_device(sd, device)]

    wasapi = [device for device in usable if device.hostapi == "Windows WASAPI"]
    preferred = wasapi or [device for device in usable if device.hostapi in {"MME", "Windows DirectSound"}] or usable

    deduped: dict[str, AudioInputDevice] = {}
    for device in sorted(preferred, key=_device_sort_key):
        deduped.setdefault(_dedupe_key(device), device)

    return list(deduped.values())


def _is_probable_microphone(device: AudioInputDevice) -> bool:
    name = device.short_name.lower()
    if any(blocked in name for blocked in ["stereo mix", "line in", "sound mapper", "capture driver"]):
        return False
    if name.startswith("input ") and "microphone" not in name and "headset" not in name:
        return False
    return any(term in name for term in ["microphone", "mic", "headset", "headphones", "broadcast"])


def _can_open_device(sd: Any, device: AudioInputDevice) -> bool:
    sample_rates = [16000, int(device.default_samplerate) if device.default_samplerate else 0]
    for sample_rate in dict.fromkeys(rate for rate in sample_rates if rate > 0):
        try:
            sd.check_input_settings(
                device=device.id,
                channels=1,
                samplerate=sample_rate,
                dtype="float32",
            )
            return True
        except Exception:
            continue
    return False


def _dedupe_key(device: AudioInputDevice) -> str:
    key = device.short_name.lower()
    key = re.sub(r"\b(microphone|mic|headset|headphones)\b", "", key)
    key = re.sub(r"[^a-z0-9]+", "", key)
    return key or str(device.id)


def _device_sort_key(device: AudioInputDevice) -> tuple[int, str]:
    name = device.short_name.lower()
    headset_rank = 0 if any(term in name for term in ["headset", "headphones", "wh-"]) else 1
    broadcast_rank = 1 if "broadcast" in name else 0
    return (headset_rank, broadcast_rank, device.short_name.lower())
