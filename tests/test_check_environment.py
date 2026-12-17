"""Tests for the standard-library environment/model self-check."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_environment as ce  # noqa: E402


def stage_model(root: Path, name: str) -> None:
    folder = root / name
    folder.mkdir(parents=True)
    for filename in ce.MODEL_FILES[name]:
        (folder / filename).write_bytes(b"placeholder")


def probe_all(name: str) -> str | None:
    return {
        "funasr": "1.4.29", "torch": "2.16.0+cpu", "torchaudio": "2.11.1+cpu",
        "faster_whisper": "1.2.1", "ctranslate2": "4.9.3",
        "modelscope": "1.40.3", "soundfile": "0.14.0",
    }.get(name)


def fake_ffmpeg() -> tuple[str | None, str | None]:
    return r"C:\fake\ffmpeg.exe", "ffmpeg version test"


class TestEnvironmentCheck(unittest.TestCase):
    def test_all_expected_assets_are_ready(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            for name in ce.MODEL_FILES:
                stage_model(models, name)
            report = ce.collect_report(models, version_probe=probe_all, ffmpeg_probe=fake_ffmpeg, python_version="3.11.9")
            self.assertTrue(report["ready_funasr_paraformer"])
            self.assertTrue(report["optional"]["sensevoice_ready"])
            self.assertTrue(report["optional"]["faster_whisper_ready"])
            self.assertEqual(report["models"]["paraformer-zh"]["missing"], [])

    def test_core_not_ready_when_model_folder_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            stage_model(models, "sensevoice-small")
            report = ce.collect_report(models, version_probe=probe_all, ffmpeg_probe=fake_ffmpeg, python_version="3.11.9")
            self.assertFalse(report["ready_funasr_paraformer"])
            self.assertIn("model.pt", report["models"]["paraformer-zh"]["missing"])
            self.assertFalse(report["optional"]["faster_whisper_ready"])

    def test_missing_ffmpeg_or_old_python_blocks_core(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            stage_model(models, "paraformer-zh")
            no_ffmpeg = ce.collect_report(models, version_probe=probe_all, ffmpeg_probe=lambda: (None, None), python_version="3.11.9")
            self.assertFalse(no_ffmpeg["ready_funasr_paraformer"])
            self.assertFalse(no_ffmpeg["checks"]["ffmpeg"])
            old_python = ce.collect_report(models, version_probe=probe_all, ffmpeg_probe=fake_ffmpeg, python_version="3.10.12")
            self.assertFalse(old_python["checks"]["python"])
            self.assertFalse(old_python["ready_funasr_paraformer"])

    def test_missing_optional_engine_does_not_block_core(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            models = Path(td) / "models"
            stage_model(models, "paraformer-zh")
            def partial(name: str) -> str | None:
                return probe_all(name) if name in {"funasr", "torch", "torchaudio"} else None
            report = ce.collect_report(models, version_probe=partial, ffmpeg_probe=fake_ffmpeg, python_version="3.11.9")
            self.assertTrue(report["ready_funasr_paraformer"])
            self.assertFalse(report["packages"]["faster_whisper"]["installed"])
            self.assertFalse(report["optional"]["faster_whisper_ready"])

    def test_probe_exception_is_reported_not_raised(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            def bad_probe(name: str) -> str | None:
                raise RuntimeError("broken metadata")
            report = ce.collect_report(Path(td), version_probe=bad_probe, ffmpeg_probe=fake_ffmpeg, python_version="3.11.9")
            self.assertEqual(report["packages"]["funasr"]["error"], "RuntimeError")
            self.assertFalse(report["ready_funasr_paraformer"])


if __name__ == "__main__":
    unittest.main()
