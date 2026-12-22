# Third-party notices

The original `lecture-transcriber` code and documentation are MIT-licensed (see `LICENSE`).
The optional Study Pack layer vendors the following third-party snapshots for offline use.
Each keeps its own license text and copyright notice in its directory.

| Component | Upstream | Pinned commit at vendor time (2026-12-23) | License | Used for |
|---|---|---|---|---|
| `integrations/teach-me-everything/` | <https://github.com/atharva557/teach-me-everything> | `13897696792fa81899d790f4640ce2fcc5e0a018` | MIT (`LICENSE.txt`) | JSON → single-file interactive HTML study book engine/template |
| `integrations/universal-exam-cram-coach/` | <https://github.com/ZeKaiNie/universal-examprep-skill> | `5a9e16c03e220d5d1a1e8117509a75950f86dccb` | MIT (`LICENSE`) | Exam Cram Coach `coach.py` + coach loop for `study_pack.py coach` |
| `integrations/smart-notes/` | <https://github.com/OnePathToFreedom/smart-notes-skill> | `e68a4e25c2d56a81f79b40313882f511a7ba445b` | MIT (`LICENSE`) | Reference workflow for Obsidian notes, `_Index/_Progress`, gap tracking and flashcards |

## What was copied

- **teach-me-everything**: `SKILL.md`, `README.md`, `LICENSE.txt`, `scripts/build.py`,
  `scripts/check_book.py`, `assets/template.html`, `references/*.md`. Upstream
  `examples/`, `screenshots/` and `tests/` are not copied.
- **universal-exam-cram-coach**: the complete skill folder `coach.py`, `coach/*.py`,
  `SKILL.md`, `LICENSE` (skill version 6.0 / edition flash per its SKILL metadata).
- **smart-notes**: `SKILL.md`, `README.md`, `LICENSE` (prompt-only skill).

`UPSTREAM.md` in each integration directory records the same provenance. The
upstream files are unmodified snapshots. Our adapters and generated-schema
enforcement live in `scripts/study_pack.py` and `scripts/study_bridge.py`,
which are original MIT-licensed code from this repository.

The following optional skills are linked in documentation but **not** vendored:
Skill-Anything (<https://github.com/SYuan03/Skill-Anything>, MIT),
study-skill (<https://github.com/mordor-forge/study-skill>), and
exam-review-helper (<https://github.com/daxueren666/exam-review-helper>).
Check each upstream repository for its current license and version before adding it.

No model weights, recordings, transcripts, or textbook contents are distributed
in this repository.
