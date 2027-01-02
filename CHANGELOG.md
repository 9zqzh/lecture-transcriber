# Changelog

All notable changes to this project are documented here. Format follows Keep a Changelog ideas; dates are ISO-8601.

## [Unreleased]

### Added

- `references/review-pack-playbook.md`: a reusable Review Pack playbook for turning teacher transcripts/PPTs/textbooks/mock papers into a multi-format final-exam package (detailed outline, sprint notes, flashcards, three mock exams). It records the confirmation gate, source hierarchy, JSON question/card schemas, single-source build chain, interactive-exam browser checks, in-place update rules and privacy boundary; `SKILL.md` and `README.md` link it.
- `examples/xigai-review/`: a complete 习近平新时代中国特色社会主义思想概论 final-exam review pack — detailed review outline (Markdown + Word), concise sprint memorization edition (Markdown + Word), 61 flashcards (Markdown + Word + interactive HTML), and three 100-point mock papers with answers (Markdown + Word + three self-grading interactive HTML exams). Mock questions are AI-written, not past papers.

## [1.1.0] - 2026-12-23

### Added

- `scripts/study_bridge.py` (standard library only): `init` / `export` / `check` / `outline` for the optional Study Bridge. `export` reads a transcript JSON and writes time-anchored `lecture-notes/<label>.md` plus a `study_manifest.json` record without editing the transcript. `check` validates claim cards (quote verbatim in the listed segments, known seg ids, required fields, duplicate ids, status/importance enums) and warns on source inconsistencies. `outline` renders the classroom×textbook aligned outline (`outline.md`).
- `references/study-workflow.md`: evidence boundaries, claim-card schema, quality gates, and handoff recipes for three external MIT study skills — Exam Cram Coach, Smart Notes and teach-me-everything (plus optional Skill-Anything / study-skill).
- `templates/study/claim-cards.example.jsonl`, `templates/study/glossary.example.csv`.
- `tests/test_study_bridge.py`: offline tests for export, overwrite guard, quote validation, warnings/strict mode, outline rendering and CLI exit codes.
- `scripts/study_pack.py` (standard library only): `check` validates AI question cards and flashcards against `claims` (answer indices, required fields, claim links); `exam` renders `mock-exam.md`, `mock-exam-answers.md` and `mistake-log.csv` (always marked AI-written, not past papers); `cards` writes Obsidian Spaced Repetition Markdown and Anki TSV; `notes` writes an Obsidian skeleton (`_Index.md`, `_Progress.md`, per-chapter notes); `book` converts claims + questions + flashcards into teach-me-everything JSON and builds a single-file interactive HTML study book; `coach` copies lecture notes/materials and runs the vendored Exam Cram Coach `coach.py setup`.
- `tests/test_study_pack.py`: offline tests for question/flashcard validation, mock exam + answer key, cards, notes, HTML book build and coach handoff.
- `integrations/teach-me-everything/` (MIT snapshot, commit `1389769…`), `integrations/universal-exam-cram-coach/` (MIT, v6.0, commit `5a9e16c…`), `integrations/smart-notes/` (MIT, commit `e68a4e2…`), each with `UPSTREAM.md`; `THIRD_PARTY_NOTICES.md` records provenance and licenses.

### Changed

- `SKILL.md` description/triggers and a new optional “转写之后：复习桥接层” section; `README.md` and `docs/ARCHITECTURE.md` document the bridge and Study Pack outputs. `references/study-workflow.md` covers questions.jsonl/flashcards.jsonl schemas, generation badges and the vendored three-skill handoff. Transcription scripts and their JSON output contract are unchanged.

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
