# Privacy

VoxDock is designed as a local-first dictation app.

## What stays local

- Microphone audio is captured on the local Windows machine.
- Transcription runs through local `faster-whisper`.
- Copied text history is stored in a local SQLite database under `%APPDATA%\VoxDock\`.
- Temporary audio files are deleted after transcription.

## Network behavior

VoxDock does not use the OpenAI API and does not require an OpenAI API key.

If a selected Whisper model is not already cached or bundled, `faster-whisper` may download model files from its configured model source. After the model is present locally, transcription runs on the machine.

## Local data location

```text
%APPDATA%\VoxDock\
```

On first launch, VoxDock can migrate settings, clipboard history, and cached models from:

```text
%APPDATA%\LocalWhisperWidget\
```

## Removing local data

Uninstalling the app removes the installed program files. Local settings, cached models, and clipboard history may remain under `%APPDATA%\VoxDock\` unless removed manually.
