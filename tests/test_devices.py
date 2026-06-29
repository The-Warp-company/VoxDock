from __future__ import annotations

from whisper_widget.audio.devices import AudioInputDevice, clean_device_name


def test_clean_device_name_shortens_bluetooth_driver_path():
    raw = "Headset (@System32\\drivers\\bthhfenum.sys,#2;%1 Hands-Free%0\r\n;(WH-1000XM5))"

    assert clean_device_name(raw) == "Headset (WH-1000XM5)"


def test_display_name_uses_short_name_only():
    device = AudioInputDevice(
        id=36,
        name="Headset (WH-1000XM5)",
        hostapi="Windows WASAPI",
        max_input_channels=1,
        default_samplerate=16000,
        short_name="Headset (WH-1000XM5)",
    )

    assert device.display_name == "Headset (WH-1000XM5)"
    assert "WASAPI" in device.detail_name
