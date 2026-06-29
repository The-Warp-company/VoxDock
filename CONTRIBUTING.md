# Contributing

Thanks for considering a contribution to VoxDock.

## Development setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

For NVIDIA GPU development, install the CUDA extras:

```powershell
pip install -e ".[dev,cuda]"
```

Run the app locally:

```powershell
python run.py
```

Run tests:

```powershell
python -m pytest -q
```

## Pull requests

- Keep changes focused.
- Do not commit packaged installers, build output, virtual environments, local SQLite files, or downloaded model binaries.
- Include tests when changing storage, settings migration, audio device filtering, transcription queue behavior, or window state logic.
- Keep the app local-first. Cloud transcription APIs should not be introduced without a clear privacy discussion.
