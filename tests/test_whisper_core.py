"""Dependency-free tests for faster-whisper adapter helpers."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lecture_transcriber as lt  # noqa: E402


class TestWhisperCore(unittest.TestCase):
    def test_alias_resolves_to_bundled_cache_folder_name(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td)
            model = cache / "faster-whisper-large-v3-turbo"
            model.mkdir()
            (model / "model.bin").write_bytes(b"placeholder")
            self.assertEqual(lt.resolve_model("large-v3-turbo", cache), str(model))
            self.assertEqual(lt.resolve_model("turbo", cache), str(model))

    def test_direct_local_directory_is_not_rewritten(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "my-model"
            model.mkdir()
            (model / "model.bin").write_bytes(b"placeholder")
            self.assertEqual(lt.resolve_model(str(model), Path(td) / "cache"), str(model.resolve()))

    def test_unknown_model_name_is_returned_for_hub_download(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(lt.resolve_model("some-org/custom-ct2", Path(td)), "some-org/custom-ct2")

    def test_time_formatting(self) -> None:
        self.assertEqual(lt.stamp(0), "00:00:00,000")
        self.assertEqual(lt.stamp(3661.234), "01:01:01,234")
        self.assertEqual(lt.short_stamp(3661.234), "01:01:01")

    def test_safe_stem_is_filesystem_friendly(self) -> None:
        self.assertEqual(lt.safe_stem(Path("Lecture 01 (final).m4a")), "Lecture_01_final")
        self.assertEqual(lt.safe_stem(Path("课 程：第一章.m4a")), "课_程_第一章")

    def test_srt_renderer(self) -> None:
        rows = [{"start": 0.0, "end": 1.5, "text": "第一句"}, {"start": 1.5, "end": 3.0004, "text": "第二句"}]
        rendered = lt.render_srt(rows)
        self.assertIn("1\n00:00:00,000 --> 00:00:01,500\n第一句", rendered)
        self.assertIn("2\n00:00:01,500 --> 00:00:03,000\n第二句", rendered)

    def test_markdown_renderer_flags_suspicious_segment(self) -> None:
        meta = {"input_name": "lecture.wav", "engine": "faster-whisper", "model": "turbo", "language": "zh", "duration": 65.0, "finished_at": "2026-01-01T00:00:00+08:00"}
        rows = [
            {"start": 0.0, "end": 30.0, "text": "正常", "quality_flags": []},
            {"start": 30.0, "end": 60.0, "text": "可疑", "quality_flags": ["low_avg_logprob"]},
        ]
        rendered = lt.render_markdown(meta, rows)
        self.assertIn("00:00:30–00:01:00 ⚠", rendered)
        self.assertIn("ASR 原始输出", rendered)

    def test_expand_inputs_filters_directory_by_supported_extension(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for name in ("a.wav", "b.MP3", "notes.txt"):
                (folder / name).write_bytes(b"placeholder")
            result = lt.expand_inputs([td])
            self.assertEqual([p.name for p in result], ["a.wav", "b.MP3"])
            with self.assertRaises(FileNotFoundError):
                lt.expand_inputs([str(folder / "missing.m4a")])


if __name__ == "__main__":
    unittest.main()
