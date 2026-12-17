#!/usr/bin/env python3
"""Local lecture / meeting transcription with faster-whisper.

The script keeps the raw machine transcript and its per-segment timestamps,
confidence proxies and quality flags. It never silently rewrites recognised
text: terminology corrections belong in a reviewed copy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterable

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_CACHE = Path(os.environ.get("LECTURE_ASR_HOME", str(SKILL_ROOT / "models")))


def log(message: str) -> None:
    print(message, flush=True)


def stamp(seconds: float, sep: str = ",") -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def short_stamp(seconds: float) -> str:
    return stamp(seconds, ".").split(".")[0]


def safe_stem(path: Path) -> str:
    text = re.sub(r"[^\w.\-]+", "_", path.stem, flags=re.UNICODE).strip("._")
    return text or "transcript"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def expand_inputs(paths: Iterable[str]) -> list[Path]:
    supported = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
    found: list[Path] = []
    for raw in paths:
        p = Path(raw).expanduser().resolve()
        if p.is_dir():
            found.extend(sorted(q for q in p.iterdir() if q.is_file() and q.suffix.lower() in supported))
        elif p.is_file():
            found.append(p)
        else:
            raise FileNotFoundError(f"Input not found: {p}")
    if not found:
        raise ValueError("No audio/video inputs found")
    return found


def resolve_model(model: str, cache: Path) -> str:
    direct = Path(model).expanduser()
    if direct.is_dir() and (direct / "model.bin").is_file():
        return str(direct.resolve())
    # Offline folder names used by this skill's installer for common faster-whisper aliases.
    aliases = {"turbo": "faster-whisper-large-v3-turbo", "large-v3-turbo": "faster-whisper-large-v3-turbo", "large-v3": "faster-whisper-large-v3"}
    for candidate in (cache / model, cache / aliases.get(model, model)):
        if candidate.is_dir() and (candidate / "model.bin").is_file():
            return str(candidate)
    return model


def write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def render_markdown(meta: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    out = [
        f"# 逐段转写稿 · {meta['input_name']}",
        "",
        f"- 引擎：{meta['engine']}；模型：{meta['model']}；语言：{meta['language']}",
        f"- 音频时长：{short_stamp(meta['duration'])}；生成时间：{meta['finished_at']}",
        "- 说明：以下为 ASR 原始输出，未经人工改写。识别置信代理指标与可疑片段见同名 JSON。",
        "",
    ]
    for row in rows:
        flag = " ⚠" if row["quality_flags"] else ""
        out.append(f"### {short_stamp(row['start'])}–{short_stamp(row['end'])}{flag}")
        out.append("")
        out.append(row["text"])
        out.append("")
    return "\n".join(out)


def render_srt(rows: list[dict[str, Any]]) -> str:
    blocks = []
    for i, row in enumerate(rows, 1):
        blocks.append(f"{i}\n{stamp(row['start'])} --> {stamp(row['end'])}\n{row['text']}\n")
    return "\n".join(blocks)


def transcribe_one(args: argparse.Namespace, audio: Path, out_dir: Path, model_arg: str) -> dict[str, Any]:
    from faster_whisper import WhisperModel

    base = safe_stem(audio)
    json_path = out_dir / f"{base}.json"
    md_path = out_dir / f"{base}.md"
    txt_path = out_dir / f"{base}.txt"
    srt_path = out_dir / f"{base}.srt"
    partial = out_dir / f"{base}.segments.jsonl"
    if json_path.exists() and not args.overwrite:
        existing = json.loads(json_path.read_text(encoding="utf-8"))
        log(f"SKIP completed: {audio.name} -> {json_path.name}")
        return {"input": str(audio), "status": "cached", "json": str(json_path), "duration": existing["meta"]["duration"], "segments": len(existing["segments"])}
    if not model_arg:
        raise RuntimeError("No model")
    # A single loaded model is reused for all inputs by the caller.
    model = args._model
    prompt = None
    if args.prompt_file:
        prompt = Path(args.prompt_file).expanduser().read_text(encoding="utf-8").strip()
    hotwords = None
    if args.hotwords_file:
        hotwords = Path(args.hotwords_file).expanduser().read_text(encoding="utf-8").strip()
    started = time.perf_counter()
    log(f"START {audio.name} ({audio.stat().st_size / 1e6:.1f} MB), model={model_arg}")
    kw: dict[str, Any] = dict(
        language=args.language,
        task=args.task,
        beam_size=args.beam_size,
        initial_prompt=prompt or None,
        hotwords=hotwords or None,
        condition_on_previous_text=args.condition_on_previous_text,
        vad_filter=not args.no_vad,
        vad_parameters={"min_silence_duration_ms": 500},
        temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
    )
    segments, info = model.transcribe(str(audio), **kw)
    duration = float(info.duration)
    rows: list[dict[str, Any]] = []
    with partial.open("w", encoding="utf-8", newline="\n") as ckpt:
        for n, seg in enumerate(segments, 1):
            text = seg.text.strip()
            if not text:
                continue
            flags: list[str] = []
            if seg.avg_logprob < -1.0:
                flags.append("low_avg_logprob")
            if seg.compression_ratio > 2.4:
                flags.append("repetitive_compression_ratio")
            if seg.no_speech_prob > 0.6:
                flags.append("high_no_speech_probability")
            row = {
                "id": len(rows) + 1,
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": text,
                "avg_logprob": round(float(seg.avg_logprob), 4),
                "compression_ratio": round(float(seg.compression_ratio), 3),
                "no_speech_prob": round(float(seg.no_speech_prob), 4),
                "quality_flags": flags,
            }
            rows.append(row)
            ckpt.write(json.dumps(row, ensure_ascii=False) + "\n")
            ckpt.flush()
            elapsed = time.perf_counter() - started
            if n == 1 or n % 10 == 0 or seg.end >= duration - 0.5:
                log(f"  [{short_stamp(row['start'])}–{short_stamp(row['end'])}] {text}" + (f"  ⚠ {','.join(flags)}" if flags else ""))
                log(f"  progress {min(100.0, 100 * row['end'] / max(duration, 0.1)):.1f}% · elapsed {elapsed:.0f}s · RTF {elapsed / max(row['end'], 1):.2f}")
    elapsed = time.perf_counter() - started
    from datetime import datetime, timezone, timedelta
    finished = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    meta = {
        "input": str(audio),
        "input_name": audio.name,
        "input_bytes": audio.stat().st_size,
        "input_sha256": sha256(audio),
        "engine": "faster-whisper",
        "model": model_arg,
        "device": args.device,
        "compute_type": args.compute_type,
        "language": info.language,
        "language_probability": round(float(info.language_probability), 4),
        "task": args.task,
        "duration": round(duration, 3),
        "beam_size": args.beam_size,
        "vad_filter": not args.no_vad,
        "condition_on_previous_text": args.condition_on_previous_text,
        "initial_prompt_used": bool(prompt),
        "hotwords_used": bool(hotwords),
        "elapsed_seconds": round(elapsed, 2),
        "rtf": round(elapsed / max(duration, 0.1), 4),
        "finished_at": finished,
        "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "warning": "ASR raw output; quality flags are heuristics, not proof of error. Verify names, numbers, formulas and key claims against audio/textbook.",
    }
    payload = {"meta": meta, "segments": rows}
    write_text_atomic(json_path, json.dumps(payload, ensure_ascii=False, indent=2))
    write_text_atomic(md_path, render_markdown(meta, rows))
    write_text_atomic(txt_path, "\n\n".join(f"[{short_stamp(r['start'])}] {r['text']}" for r in rows) + "\n")
    write_text_atomic(srt_path, render_srt(rows))
    partial.unlink(missing_ok=True)
    flagged = sum(bool(r["quality_flags"]) for r in rows)
    log(f"DONE {audio.name}: {len(rows)} segments, {duration:.1f}s audio, {elapsed:.1f}s elapsed, RTF {elapsed/max(duration,.1):.3f}, flagged={flagged}")
    return {"input": str(audio), "status": "completed", "json": str(json_path), "markdown": str(md_path), "text": str(txt_path), "srt": str(srt_path), "duration": duration, "segments": len(rows), "flagged_segments": flagged, "elapsed_seconds": round(elapsed, 2), "rtf": round(elapsed/max(duration,.1),4)}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Local faster-whisper lecture transcription with evidence-preserving outputs.")
    sub = ap.add_subparsers(dest="command", required=True)
    tr = sub.add_parser("transcribe", help="Transcribe one or more audio/video files")
    tr.add_argument("inputs", nargs="+", help="Files or directories of audio/video")
    tr.add_argument("--output-dir", required=True)
    tr.add_argument("--model", default=os.environ.get("LECTURE_ASR_MODEL", "large-v3-turbo"), help="Alias, Hugging Face repo, or local CTranslate2 model directory")
    tr.add_argument("--model-cache", default=str(DEFAULT_MODEL_CACHE))
    tr.add_argument("--language", default="zh")
    tr.add_argument("--task", default="transcribe", choices=["transcribe", "translate"])
    tr.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    tr.add_argument("--compute-type", default=None, help="Default: int8 on CPU, float16 on CUDA")
    tr.add_argument("--threads", type=int, default=min(12, os.cpu_count() or 4))
    tr.add_argument("--beam-size", type=int, default=5)
    tr.add_argument("--prompt-file", help="UTF-8 text with domain terms / names for initial_prompt")
    tr.add_argument("--hotwords-file", help="UTF-8 text with important names / terms for hotword biasing")
    tr.add_argument("--condition-on-previous-text", action="store_true", help="May improve continuity but can increase repetition loops; off by default for long lectures")
    tr.add_argument("--no-vad", action="store_true", help="Disable Silero VAD filtering")
    tr.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    if args.compute_type is None:
        args.compute_type = "int8" if args.device == "cpu" else "float16"
    inputs = expand_inputs(args.inputs)
    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = Path(args.model_cache).expanduser().resolve()
    cache.mkdir(parents=True, exist_ok=True)
    resolved = resolve_model(args.model, cache)
    from faster_whisper import WhisperModel
    log(f"Loading {resolved} on {args.device}/{args.compute_type}, threads={args.threads}")
    load_t0 = time.perf_counter()
    args._model = WhisperModel(resolved, device=args.device, compute_type=args.compute_type, cpu_threads=args.threads, num_workers=1, download_root=str(cache))
    log(f"Model ready in {time.perf_counter() - load_t0:.1f}s")
    manifest = {"tool": "lecture-transcriber", "version": "1.0.0", "model_requested": args.model, "model_resolved": resolved, "files": []}
    for audio in inputs:
        manifest["files"].append(transcribe_one(args, audio, out_dir, resolved))
        write_text_atomic(out_dir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    log(f"ALL DONE: {len(inputs)} input(s); manifest={out_dir / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
