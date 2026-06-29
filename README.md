# VoxDock

**VoxDock** is a local-first Windows dictation dock built by **The WarP Company**.

It captures microphone audio, transcribes it locally with Whisper through `faster-whisper`, lets you edit and copy the current transcript, and keeps a private SQLite clipboard history. It does not require an OpenAI API key or a cloud transcription API.

## Download

For normal Windows users, download the installer from the latest GitHub Release:

**[Download VoxDock for Windows](https://github.com/The-Warp-company/VoxDock/releases/download/v0.11.2/VoxDockSetup-0.11.2.exe)**

You can also open the full release page:

**[VoxDock 0.11.2 Release](https://github.com/The-Warp-company/VoxDock/releases/tag/v0.11.2)**

The green GitHub **Code > Download ZIP** button downloads the source code, not the Windows installer.

## Features

- Floating Windows desktop dock with full, medium, and minimized modes.
- Single-instance behavior with system tray support.
- Connected microphone/headset selection.
- Manual Start/Finish dictation, so intentional pauses do not end the session.
- Live microphone waveform and transcription/model status.
- Local Whisper transcription through `faster-whisper`.
- CPU and NVIDIA GPU transcription options.
- Editable current transcript in full and medium modes.
- Copy current transcript to the Windows clipboard.
- Local clipboard history with search, sorting, multi-select delete, and tag-based organization.
- SQLite history stored locally under `%APPDATA%\VoxDock\`.
- Temporary WAV files are deleted after transcription.
- No OpenAI API key and no cloud transcription API.

## Privacy

Audio and copied text stay on the local machine during normal use. If a selected model is not already bundled or cached, `faster-whisper` may download the model files once. After that, transcription runs locally.

See [docs/PRIVACY.md](docs/PRIVACY.md) for more detail.

## Install

Download the latest `VoxDockSetup-<version>.exe` from [GitHub Releases](https://github.com/The-Warp-company/VoxDock/releases).

Installer builds are intentionally not committed to the source repository because they are large binary artifacts. Release assets should include:

- `VoxDockSetup-<version>.exe`
- `VoxDockSetup-<version>.sha256.txt`

The installer includes the bundled `base.en` Whisper model and CUDA runtime DLLs used by the app, so the default model can run locally after installation without an OpenAI API key or a system-wide CUDA Toolkit install.

## Run From Source

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python run.py
```

For NVIDIA GPU development:

```powershell
pip install -e ".[dev,cuda]"
```

Runtime data is stored under:

```text
%APPDATA%\VoxDock\
```

VoxDock migrates settings, local clipboard history, and cached models from the previous `%APPDATA%\LocalWhisperWidget\` data folder on first launch.

## Test

```powershell
python -m compileall -q src tests
python -m pytest -q
```

## Package

```powershell
pyinstaller packaging\pyinstaller.spec
```

Expected executable:

```text
dist\VoxDock\VoxDock.exe
```

## Build Installer

The Windows installer is built with Inno Setup 6:

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

Installer output:

```text
installer\VoxDockSetup-0.11.2.exe
installer\VoxDockSetup-0.11.2.sha256.txt
```

See [docs/RELEASING.md](docs/RELEASING.md) for the release checklist.

## License

MIT. See [LICENSE](LICENSE).
