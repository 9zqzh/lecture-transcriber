"""Dependency-free tests for the optional study bridge (no models needed)."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import study_bridge as sb  # noqa: E402


def make_transcript(path: Path) -> Path:
    payload = {
        "meta": {
            "engine": "FunASR/Paraformer",
            "input_name": "lecture.wav",
            "duration": 48.0,
            "input_sha256": "input-digest",
        },
        "segments": [
            {"id": 1, "start": 0.0, "end": 12.5, "text": "第一段：堆站是后进先出。"},
            {"id": 2, "start": 12.5, "end": 25.0, "text": "第二段：Cache 写回法只写缓存。"},
            {"id": 3, "start": 25.0, "end": 48.0, "text": "第三段：重点记住，写分配配合写回。"},
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def valid_claim(**overrides):
    claim = {
        "claim_id": "C001",
        "chapter": "第1章 示例章节",
        "topic": "Cache 写策略",
        "importance": "high",
        "status": "aligned",
        "teacher_segments": [2],
        "quote": "Cache 写回法只写缓存。",
        "textbook": [
            {"file": "教材.pdf", "page": 12, "section": "1.2", "quote": "教材原句示例"}
        ],
        "note": "示例备注",
    }
    claim.update(overrides)
    return claim


def write_claims(study_dir: Path, label: str, claims: list[dict]) -> Path:
    path = study_dir / "claims" / f"{label}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in claims) + "\n",
        encoding="utf-8",
    )
    return path


class TestStudyBridge(unittest.TestCase):
    def test_init_is_idempotent_and_creates_glossary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study_dir = Path(td) / "study"
            first = sb.init_study(study_dir)
            second = sb.init_study(study_dir)
            self.assertEqual(first["schema"], sb.SCHEMA)
            self.assertEqual(second["schema"], sb.SCHEMA)
            self.assertEqual(second["lectures"], [])
            self.assertTrue((study_dir / "lecture-notes").is_dir())
            self.assertTrue((study_dir / "claims").is_dir())
            self.assertEqual(
                (study_dir / "glossary.csv").read_text(encoding="utf-8"),
                sb.GLOSSARY_HEADER,
            )
        self.assertEqual(sb.hms(0), "00:00:00")
        self.assertEqual(sb.hms(3725.9), "01:02:05")

    def test_export_creates_anchored_notes_without_touching_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            before = hashlib.sha256(transcript.read_bytes()).hexdigest()
            study_dir = Path(td) / "study"
            record = sb.export_transcript(transcript, study_dir, "lec01", "第1讲 示例")
            after = hashlib.sha256(transcript.read_bytes()).hexdigest()
            self.assertEqual(before, after)
            self.assertEqual(record["label"], "lec01")
            self.assertEqual(record["segment_count"], 3)
            self.assertEqual(record["duration_seconds"], 48.0)
            notes = (study_dir / "lecture-notes" / "lec01.md").read_text(encoding="utf-8")
            self.assertIn("# lec01 · 第1讲 示例 — 课堂转写原文", notes)
            self.assertIn("### [00:00:00–00:00:12] · seg 1", notes)
            self.assertIn("### [00:00:12–00:00:25] · seg 2", notes)
            self.assertIn("Cache 写回法只写缓存。", notes)
            self.assertIn("机器转写原文，未校订", notes)
            manifest = json.loads((study_dir / sb.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertEqual(manifest["lectures"][0]["label"], "lec01")
            self.assertEqual(manifest["lectures"][0]["source_sha256"], before)
            self.assertEqual(manifest["lectures"][0]["claims_file"], "claims/lec01.jsonl")

    def test_export_overwrite_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            with self.assertRaises(sb.StudyError):
                sb.export_transcript(transcript, study_dir, "lec01")
            record = sb.export_transcript(transcript, study_dir, "lec01", title="新标题", overwrite=True)
            self.assertEqual(record["title"], "新标题")
            manifest = json.loads((study_dir / sb.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["lectures"]), 1)

    def test_valid_claim_passes_and_whitespace_is_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            claim = valid_claim(quote="Cache  写回法只写缓存。")
            write_claims(study_dir, "lec01", [claim])
            result = sb.inspect_study(study_dir)
            report = result["reports"][0]
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["warnings"], [])
            self.assertEqual(report["verified_quotes"], 1)
            self.assertEqual(report["status_counts"]["aligned"], 1)
            self.assertEqual(report["claims"][0]["_start"], 12.5)
            self.assertEqual(report["claims"][0]["_end"], 25.0)

    def test_quote_must_exist_in_listed_segments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            write_claims(study_dir, "lec01", [valid_claim(quote="这是编造的原话")])
            report = sb.inspect_study(study_dir)["reports"][0]
            self.assertTrue(any("quote not found" in e for e in report["errors"]))
            self.assertEqual(report["verified_quotes"], 0)

    def test_unknown_segment_and_duplicate_claim_id_are_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            bad1 = valid_claim(teacher_segments=[999])
            bad2 = valid_claim(topic="重复编号的第二个考点")
            write_claims(study_dir, "lec01", [bad1, bad2])
            report = sb.inspect_study(study_dir)["reports"][0]
            joined = "\n".join(report["errors"])
            self.assertIn("unknown teacher segment id 999", joined)
            self.assertIn("duplicate claim_id", joined)

    def test_claims_file_missing_is_a_warning_not_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            result = sb.inspect_study(study_dir)
            self.assertEqual(result["totals"]["errors"], 0)
            self.assertEqual(result["totals"]["warnings"], 1)
            self.assertIn("claims file not found", result["reports"][0]["warnings"][0])

    def test_status_consistency_warning_and_strict_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            write_claims(study_dir, "lec01", [valid_claim(textbook=[])])
            result = sb.inspect_study(study_dir)
            self.assertEqual(result["totals"]["errors"], 0)
            self.assertTrue(any("no textbook reference" in w for w in result["reports"][0]["warnings"]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(sb.main(["check", "--study-dir", str(study_dir)]), 0)
                self.assertEqual(sb.main(["check", "--study-dir", str(study_dir), "--strict"]), 1)

    def test_outline_renders_from_validated_claims(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01", "第1讲 示例")
            second = valid_claim(
                claim_id="C002",
                chapter="第2章 另一个章节",
                topic="写分配",
                importance="medium",
                status="teacher_only",
                teacher_segments=[3],
                quote="重点记住，写分配配合写回。",
                textbook=[],
            )
            write_claims(study_dir, "lec01", [valid_claim(), second])
            result = sb.inspect_study(study_dir)
            self.assertEqual(result["totals"]["errors"], 0)
            text = sb.render_outline(result)
            self.assertIn("# 课堂 × 教材对齐大纲", text)
            self.assertIn("| lec01 | C001 | 第1章 示例章节 | Cache 写策略 |", text)
            self.assertIn("[00:00:12–00:00:25]", text)
            self.assertIn("#### C001 · Cache 写策略 · 重要度：高", text)
            self.assertIn("**老师原话**（lec01 [00:00:12–00:00:25] · seg 2）", text)
            self.assertIn("《教材.pdf》 p.12 §1.2 — “教材原句示例”", text)
            self.assertIn("### 第2章 另一个章节", text)
            self.assertIn("textbook_only", text)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = sb.main(["outline", "--study-dir", str(study_dir)])
            self.assertEqual(rc, 0)
            outline = (study_dir / "outline.md").read_text(encoding="utf-8")
            self.assertEqual(outline, text)

    def test_outline_refuses_invalid_claims(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            study_dir = Path(td) / "study"
            sb.export_transcript(transcript, study_dir, "lec01")
            write_claims(study_dir, "lec01", [valid_claim(quote="这不是原话")])
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = sb.main(["outline", "--study-dir", str(study_dir)])
            self.assertEqual(rc, 1)
            self.assertFalse((study_dir / "outline.md").exists())
            self.assertIn("Refusing to render", err.getvalue())

    def test_export_rejects_path_like_label(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transcript = make_transcript(Path(td) / "lecture.json")
            with self.assertRaises(sb.StudyError):
                sb.export_transcript(transcript, Path(td) / "study", "../evil")


if __name__ == "__main__":
    unittest.main()
