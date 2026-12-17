# Changelog

All notable changes to this project are documented here. Format follows Keep a Changelog ideas; dates are ISO-8601.

## [1.0.0] - 2026-12-17

First public release of the reusable **Lecture Transcriber** skill.

### Added

- `scripts/funasr_transcriber.py`: offline long-audio transcription for local FunASR Paraformer-zh (Chinese primary) and SenseVoiceSmall (second opinion), with automatic model type detection, ffmpeg 16 kHz/mono/16-bit PCM normalization, silence-aware chunk planning, atomic per-chunk checkpoints, and JSON/Markdown/TXT/SRT outputs.
- `scripts/lecture_transcriber.py`: faster-whisper CTranslate2 CPU int8 path for multilingual/fallback transcription, with local turbo alias resolution, segment quality proxy flags, progress checkpoints and outputs.
- `scripts/check_environment.py`: standard-library self-check for Python, ffmpeg, package metadata, required model files and optional engines.
- `references/prompt-zh-architecture.txt`: example computer architecture terminology prompt, no textbook contents.
- Dependency-free unit tests for boundary planning, WAV checks, checkpoint compatibility (same input/model/language/chunk size), alias resolution, timestamp/SRT rendering, input filtering and environment diagnostics.
- Public-project documentation: README, SKILL.md, design/data contract, model provenance/license hints, sanitized validation notes, contribution/security guidance and GitHub Actions test workflow.

### Reliability and privacy notes

- Original machine transcripts are kept separate from reviewed study notes; no silent term rewriting.
- `.venv`, `models`, audio, transcripts, logs and outputs are ignored; repository ships no weights or private recordings.
- Known limits: CPU 长录音速度取决于负载；中文口语/口音/噪声仍会产生大量同音术语误识；Paraformer output may be unpunctuated with chunk-level timing only.
