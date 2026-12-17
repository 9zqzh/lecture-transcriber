"""Dependency-free tests for FunASR preprocessing/planning/rendering helpers."""
from __future__ import annotations

import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import funasr_transcriber as ft  # noqa: E402


def write_pcm_wav(path: Path, rate: int, channels: int, width: int = 2, frames: int = 1600) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        out.writeframes(b"\x00" * (frames * channels * width))


class TestFunASRCore(unittest.TestCase):
    def test_clean_tags_removes_rich_tokens(self) -> None:
        self.assertEqual(ft.clean_tags("<|zh|><|NEUTRAL|><|Speech|>你好，世界"), "你好，世界")
        self.assertEqual(ft.clean_tags("<|zh|>  "), "")

    def test_time_formatting(self) -> None:
        self.assertEqual(ft.short_ts(0), "00:00:00")
        self.assertEqual(ft.short_ts(4149.1), "01:09:09")
        self.assertEqual(ft.srt_ts(3723004), "01:02:03,004")

    def test_wav_spec_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.wav"
            stereo = Path(td) / "stereo.wav"
            wrong_rate = Path(td) / "rate.wav"
            write_pcm_wav(good, 16000, 1)
            write_pcm_wav(stereo, 16000, 2)
            write_pcm_wav(wrong_rate, 44100, 1)
            self.assertTrue(ft.is_wav16k_mono_pcm16(good))
            self.assertFalse(ft.is_wav16k_mono_pcm16(stereo))
            self.assertFalse(ft.is_wav16k_mono_pcm16(wrong_rate))
            bad = Path(td) / "not-a-wave.wav"
            bad.write_text("not audio", encoding="utf-8")
            self.assertFalse(ft.is_wav16k_mono_pcm16(bad))

    def test_boundaries_prefer_nearby_pauses(self) -> None:
        gaps = [(175.0, 180.0), (360.0, 365.0)]
        bounds = ft.plan_boundaries(540.0, 180.0, gaps)
        self.assertEqual(bounds, [(0.0, 177.5), (177.5, 362.5), (362.5, 540.0)])
        self.assertEqual(bounds[0][0], 0.0)
        self.assertEqual(bounds[-1][1], 540.0)
        for left, right in zip(bounds, bounds[1:]):
            self.assertEqual(left[1], right[0])

    def test_boundaries_fall_back_to_uniform_when_no_pauses(self) -> None:
        self.assertEqual(
            ft.plan_boundaries(540.0, 180.0, []),
            [(0.0, 180.0), (180.0, 360.0), (360.0, 540.0)],
        )

    def test_boundaries_ignore_short_or_distant_pauses(self) -> None:
        # 0.1 s is too short; 60 s is far from target 180 s; 250 s is outside ±45 s.
        gaps = [(179.0, 179.1), (59.0, 61.0), (250.0, 252.0)]
        bounds = ft.plan_boundaries(300.0, 180.0, gaps)
        self.assertEqual(bounds[0], (0.0, 180.0))

    def test_write_chunk_slices_pcm_without_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.wav"
            dst = Path(td) / "chunk.wav"
            samples = list(range(16000))
            with wave.open(str(src), "wb") as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000)
                out.writeframes(b"".join(int(x).to_bytes(2, "little", signed=True) for x in samples))
            ft.write_chunk(src, dst, 0.25, 0.5)
            with wave.open(str(dst), "rb") as r:
                self.assertEqual((r.getframerate(), r.getnchannels(), r.getsampwidth()), (16000, 1, 2))
                self.assertEqual(r.getnframes(), 4000)
                first = int.from_bytes(r.readframes(1), "little", signed=True)
                self.assertEqual(first, 4000)

    def test_checkpoint_requires_same_source_model_language_and_chunk_size(self) -> None:
        old = {"input_sha256": "abc", "chunk_seconds": 180.0, "model_dir": r"C:\models\paraformer-zh", "language": "zh", "segments": [{"text": "已识别"}]}
        args = ("abc", 180.0, r"C:\models\paraformer-zh", "zh")
        self.assertTrue(ft.checkpoint_matches(old, *args))
        self.assertFalse(ft.checkpoint_matches(old, "different", *args[1:]))
        self.assertFalse(ft.checkpoint_matches(old, args[0], 90.0, *args[2:]))
        self.assertFalse(ft.checkpoint_matches(old, args[0], args[1], r"C:\models\sensevoice-small", "zh"))
        self.assertFalse(ft.checkpoint_matches(old, args[0], args[1], args[2], "en"))
        self.assertFalse(ft.checkpoint_matches(None, *args))

    def test_markdown_renderer_keeps_raw_text_and_warning(self) -> None:
        meta = {"input_name": "课.m4a", "engine": "FunASR/Paraformer", "model": "paraformer-zh", "language": "zh", "duration": 12.3, "finished_at": "2026-01-01T00:00:00+08:00"}
        rows = [{"start": 1.0, "end": 2.5, "text": "原始文本", "quality_flags": []}]
        rendered = ft.render_md(meta, rows)
        self.assertIn("课.m4a", rendered)
        self.assertIn("原始文本", rendered)
        self.assertIn("00:00:01–00:00:02", rendered)
        self.assertIn("ASR 原始输出", rendered)


if __name__ == "__main__":
    unittest.main()
