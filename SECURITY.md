# Security Policy

## Supported versions

The latest public release is the supported version.

## Reporting a vulnerability

Please open a private security advisory on GitHub if available for the repository, or contact the maintainer directly.

Do not include private audio, transcripts, or local database files in public issues.

## Privacy-sensitive areas

VoxDock handles microphone audio, generated transcripts, and copied text history. Changes in these areas should be reviewed carefully:

- audio capture and temporary WAV file handling
- SQLite clipboard history
- model download and model cache paths
- system tray and single-instance behavior
- installer packaging
