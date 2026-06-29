# Releasing VoxDock

Installer builds are release artifacts. Do not commit them to Git.

## 1. Validate

```powershell
python -m compileall -q src tests
python -m pytest -q
```

## 2. Build the app

```powershell
pyinstaller packaging\pyinstaller.spec
```

Expected output:

```text
dist\VoxDock\VoxDock.exe
```

## 3. Build the installer

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

Expected output:

```text
installer\VoxDockSetup-<version>.exe
```

## 4. Generate a checksum

```powershell
$version = "0.11.2"
$installer = "installer\VoxDockSetup-$version.exe"
$hash = (Get-FileHash $installer -Algorithm SHA256).Hash
"$hash  VoxDockSetup-$version.exe" | Out-File "installer\VoxDockSetup-$version.sha256.txt" -Encoding ascii
```

## 5. Publish

Create a GitHub Release named `v<version>` and attach:

- `VoxDockSetup-<version>.exe`
- `VoxDockSetup-<version>.sha256.txt`

Recommended release note:

```text
VoxDock <version>

- Local-first Windows Whisper dictation.
- CPU and NVIDIA GPU transcription options.
- SQLite clipboard history.
- No OpenAI API key or cloud transcription API required.
```
