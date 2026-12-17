#!/usr/bin/env python3
"""Check whether the local lecture-transcriber runtime and model files are ready.

Uses only the standard library. Exit code 0 means the recommended FunASR
Paraformer path has its dependencies and expected model files. faster-whisper
and SenseVoice are reported as optional capabilities.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping

SKILL_ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 11)

MODEL_FILES = {
    "paraformer-zh": [
        "model.pt", "config.yaml", "configuration.json",
        "tokens.json", "seg_dict", "am.mvn",
    ],
    "sensevoice-small": [
        "model.pt", "config.yaml", "configuration.json", "am.mvn",
        "tokens.json", "chn_jpn_yue_eng_ko_spectok.bpe.model",
    ],
    "faster-whisper-large-v3-turbo": [
        "model.bin", "config.json", "preprocessor_config.json",
        "tokenizer.json", "vocabulary.json",
    ],
}

REQUIRED_PACKAGES = ["funasr", "torch", "torchaudio"]
OPTIONAL_PACKAGES = ["faster_whisper", "ctranslate2", "modelscope", "soundfile"]


def package_version(distribution_name: str) -> str | None:
    try:
        return importlib.metadata.version(distribution_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def ffmpeg_info() -> tuple[str | None, str | None]:
    executable = shutil.which("ffmpeg")
    if not executable:
        return None, None
    try:
        proc = subprocess.run(
            [executable, "-version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return executable, None
    first = next((line.strip() for line in proc.stdout.splitlines() if line.strip()), None)
    return executable, first


def model_report(models_root: Path) -> dict[str, dict]:
    report: dict[str, dict] = {}
    for name, files in MODEL_FILES.items():
        folder = models_root / name
        missing = [name_ for name_ in files if not (folder / name_).is_file()]
        report[name] = {
            "path": str(folder),
            "exists": folder.is_dir(),
            "missing": missing,
            "ready": not missing,
        }
    return report


def collect_report(
    models_root: Path,
    *,
    version_probe: Callable[[str], str | None] = package_version,
    ffmpeg_probe: Callable[[], tuple[str | None, str | None]] = ffmpeg_info,
    python_version: str | None = None,
) -> dict:
    pyver = python_version or platform.python_version()
    major_minor = tuple(int(part) for part in pyver.split(".")[:2])
    tools = {}
    for name in REQUIRED_PACKAGES + OPTIONAL_PACKAGES:
        try:
            version = version_probe(name)
        except Exception as exc:  # metadata backends can raise nonstandard errors
            version = None
            tools[name] = {"installed": False, "version": None, "error": type(exc).__name__}
        else:
            tools[name] = {"installed": version is not None, "version": version}
    ffmpeg_path, ffmpeg_version = ffmpeg_probe()
    models = model_report(Path(models_root))
    has_required_packages = all(tools[name]["installed"] for name in REQUIRED_PACKAGES)
    checks = {
        "python": major_minor >= MIN_PYTHON,
        "ffmpeg": bool(ffmpeg_path),
        "funasr_runtime": has_required_packages,
        "paraformer_model": models["paraformer-zh"]["ready"],
    }
    return {
        "python": {"version": pyver, "required": ">=3.11", "ok": checks["python"]},
        "ffmpeg": {"path": ffmpeg_path, "version": ffmpeg_version, "ok": checks["ffmpeg"]},
        "packages": tools,
        "models_root": str(Path(models_root)),
        "models": models,
        "checks": checks,
        "ready_funasr_paraformer": all(checks.values()),
        "optional": {
            "sensevoice_ready": models["sensevoice-small"]["ready"] and tools["funasr"]["installed"] and tools["torch"]["installed"],
            "faster_whisper_ready": models["faster-whisper-large-v3-turbo"]["ready"] and tools["faster_whisper"]["installed"] and tools["ctranslate2"]["installed"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-root", default=str(SKILL_ROOT / "models"), help="directory holding the three model folders")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    report = collect_report(Path(args.models_root))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        def mark(ok: bool) -> str:
            return "OK" if ok else "MISSING"
        print(f"[{mark(report['python']['ok'])}] Python {report['python']['version']} (need {report['python']['required']})")
        ff = report["ffmpeg"]
        print(f"[{mark(ff['ok'])}] ffmpeg {ff['version'] or '(not found on PATH)'}")
        for name, info in report["packages"].items():
            required = "required" if name in REQUIRED_PACKAGES else "optional"
            print(f"[{'OK' if info['installed'] else 'MISSING'}] {name} {info['version'] or ''} ({required})")
        print(f"Models: {report['models_root']}")
        for name, info in report["models"].items():
            detail = "ready" if info["ready"] else "missing: " + ", ".join(info["missing"])
            print(f"  {name}: {detail}")
        print(f"FunASR Paraformer path ready: {report['ready_funasr_paraformer']}")
        print(f"Optional SenseVoice ready: {report['optional']['sensevoice_ready']}")
        print(f"Optional faster-whisper ready: {report['optional']['faster_whisper_ready']}")
    return 0 if report["ready_funasr_paraformer"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
