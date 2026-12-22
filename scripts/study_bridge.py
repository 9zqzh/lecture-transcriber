#!/usr/bin/env python3
"""Study bridge for lecture-transcriber.

The transcription scripts produce evidence: timestamped, unedited machine
segments.  This module adds an optional, strictly additive bridge to study
material generation:

    init     scaffold a study workspace
    export   turn a transcript JSON into time-anchored lecture notes
    check    verify claim cards (quotes must exist in the cited segments)
    outline  render the classroom x textbook alignment outline

It never edits the original transcript.  Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "lecture-transcriber.study.v1"
MANIFEST_NAME = "study_manifest.json"
STATUSES = ("aligned", "teacher_only", "textbook_only", "conflict", "uncertain")
IMPORTANCES = ("high", "medium", "low")
STATUS_LABEL = {
    "aligned": "已对齐",
    "teacher_only": "仅录音",
    "textbook_only": "仅教材",
    "conflict": "说法冲突",
    "uncertain": "待核对",
}
IMPORTANCE_LABEL = {"high": "高", "medium": "中", "low": "低"}
GLOSSARY_HEADER = "asr_form,corrected_form,evidence,confidence,notes\n"


class StudyError(Exception):
    """User-actionable error while reading or writing a study workspace."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hms(seconds: float) -> str:
    """Format seconds as HH:MM:SS (truncated to whole seconds)."""
    total = max(0, int(float(seconds or 0)))
    return "%02d:%02d:%02d" % (total // 3600, (total % 3600) // 60, total % 60)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relpath(path: Path, start: Path) -> str:
    try:
        return Path(os.path.relpath(str(path.resolve()), str(start.resolve()))).as_posix()
    except ValueError:  # different Windows drives
        return path.resolve().as_posix()


def _resolve_from_study(study_dir: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (study_dir / path)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_label(label: str) -> str:
    if (
        not _nonempty_str(label)
        or label != label.strip()
        or Path(label).name != label
        or label in (".", "..")
        or any(ch in label for ch in '<>:"/\\|?*')
        or any(ord(ch) < 32 for ch in label)
    ):
        raise StudyError(
            "label must be a plain file name such as lec01 (no path separators or control characters)"
        )
    return label


def normalize_for_match(text: str) -> str:
    """Normalize only for quote containment checks: NFKC + remove whitespace."""
    normalized = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", "", normalized)


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------

def manifest_path(study_dir: Path) -> Path:
    return Path(study_dir) / MANIFEST_NAME


def load_manifest(study_dir: Path) -> dict:
    path = manifest_path(Path(study_dir))
    if not path.exists():
        raise StudyError(f"no {MANIFEST_NAME} in {study_dir}; run 'study_bridge.py init <study-dir>' first")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StudyError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StudyError(f"{path} must contain a JSON object")
    data.setdefault("lectures", [])
    if not isinstance(data["lectures"], list):
        raise StudyError(f"{path}: 'lectures' must be a list")
    return data


def _write_manifest(study_dir: Path, manifest: dict) -> None:
    manifest["updated_utc"] = _utc_now()
    atomic_write(
        manifest_path(study_dir),
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    )


def init_study(study_dir: Path) -> dict:
    """Create the study workspace if needed and return the manifest."""
    study_dir = Path(study_dir)
    (study_dir / "lecture-notes").mkdir(parents=True, exist_ok=True)
    (study_dir / "claims").mkdir(parents=True, exist_ok=True)
    if manifest_path(study_dir).exists():
        manifest = load_manifest(study_dir)
    else:
        manifest = {
            "schema": SCHEMA,
            "created_utc": _utc_now(),
            "course": {"name": "", "exam_date": "", "scope": "", "textbook": []},
            "lectures": [],
        }
        _write_manifest(study_dir, manifest)
    glossary = study_dir / "glossary.csv"
    if not glossary.exists():
        atomic_write(glossary, GLOSSARY_HEADER)
    return manifest


# --------------------------------------------------------------------------
# Transcript export
# --------------------------------------------------------------------------

def validate_transcript(data: Any) -> list[dict]:
    """Return the normalized segment list or raise StudyError."""
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise StudyError("transcript JSON must be an object with a 'segments' list")
    segments: list[dict] = []
    seen: set[int] = set()
    for index, raw in enumerate(data["segments"], 1):
        if not isinstance(raw, dict):
            raise StudyError(f"segment #{index} is not an object")
        try:
            start = float(raw["start"])
            end = float(raw["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise StudyError(f"segment #{index} needs numeric start and end") from exc
        if end < start:
            raise StudyError(f"segment #{index} ends before it starts")
        text = raw.get("text")
        if not isinstance(text, str):
            raise StudyError(f"segment #{index} has no text string")
        seg_id = raw.get("id", index)
        if not _is_int(seg_id):
            raise StudyError(f"segment #{index} id must be an integer")
        if seg_id in seen:
            raise StudyError(f"duplicate segment id {seg_id}")
        seen.add(seg_id)
        segment = {"id": seg_id, "start": start, "end": end, "text": text}
        flags = raw.get("quality_flags")
        if isinstance(flags, list) and flags:
            segment["quality_flags"] = [str(flag) for flag in flags]
        segments.append(segment)
    if not segments:
        raise StudyError("transcript has no segments")
    return segments


def render_lecture_notes(record: dict, segments: list[dict], meta: dict) -> str:
    title = record.get("title") or record["label"]
    engine = meta.get("engine") or "(engine not recorded)"
    duration = record.get("duration_seconds", 0)
    lines = [
        f"# {record['label']} · {title} — 课堂转写原文",
        "",
        "> **机器转写原文，未校订。** 不要把它当作人工逐字稿或标准术语表；",
        "> 术语、数字、公式须对照教材或回听。校订请另存，引用请用下面的 `[hh:mm:ss]` 与 `seg N`。",
        f"> 来源 JSON：`{record.get('source_json', '')}` · 引擎：{engine} · 时长：{hms(duration)} · "
        f"段数：{len(segments)}",
        "",
        "---",
        "",
    ]
    for segment in segments:
        lines.append(
            f"### [{hms(segment['start'])}–{hms(segment['end'])}] · seg {segment['id']}"
        )
        lines.append("")
        lines.append(segment["text"].strip())
        if segment.get("quality_flags"):
            lines.append("")
            lines.append("> quality_flags: " + ", ".join(segment["quality_flags"]))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def export_transcript(
    transcript_path: Path,
    study_dir: Path,
    label: str,
    title: str | None = None,
    overwrite: bool = False,
) -> dict:
    """Export one transcript JSON as time-anchored Markdown and register it."""
    study_dir = Path(study_dir)
    transcript_path = Path(transcript_path)
    _validate_label(label)
    if not transcript_path.is_file():
        raise StudyError(f"transcript not found: {transcript_path}")
    init_study(study_dir)
    manifest = load_manifest(study_dir)
    existing = next((r for r in manifest["lectures"] if r.get("label") == label), None)
    notes_path = study_dir / "lecture-notes" / f"{label}.md"
    if (existing is not None or notes_path.exists()) and not overwrite:
        raise StudyError(
            f"lecture label {label!r} already exists in this study workspace; use --overwrite to replace it"
        )
    try:
        data = json.loads(transcript_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StudyError(f"cannot read transcript {transcript_path}: {exc}") from exc
    segments = validate_transcript(data)
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}

    duration = meta.get("duration")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool):
        duration = max(s["end"] for s in segments)
    if not title:
        title = meta.get("input_name") or transcript_path.stem
    record = {
        "label": label,
        "title": str(title),
        "source_json": _relpath(transcript_path, study_dir),
        "source_sha256": sha256_file(transcript_path),
        "input_sha256": meta.get("input_sha256"),
        "engine": meta.get("engine"),
        "duration_seconds": round(float(duration), 3),
        "segment_count": len(segments),
        "first_start": segments[0]["start"],
        "last_end": segments[-1]["end"],
        "notes_file": f"lecture-notes/{label}.md",
        "claims_file": f"claims/{label}.jsonl",
        "exported_utc": _utc_now(),
    }
    atomic_write(notes_path, render_lecture_notes(record, segments, meta))
    if existing is None:
        manifest["lectures"].append(record)
    else:
        manifest["lectures"][manifest["lectures"].index(existing)] = record
    _write_manifest(study_dir, manifest)
    return record


# --------------------------------------------------------------------------
# Claim-card validation and outline
# --------------------------------------------------------------------------

def _where(label: str, lineno: int, claim_id: Any = None) -> str:
    suffix = f" [{claim_id}]" if isinstance(claim_id, str) and claim_id else ""
    return f"{label}:{lineno}{suffix}: "


def _check_textbook_refs(refs: Any, errors: list[str], where: str) -> None:
    if not isinstance(refs, list):
        errors.append(where + "'textbook' must be a list (may be empty)")
        return
    for index, ref in enumerate(refs, 1):
        tag = f"{where}textbook[{index}] "
        if not isinstance(ref, dict):
            errors.append(tag + "must be an object")
            continue
        if not _nonempty_str(ref.get("file")):
            errors.append(tag + "'file' must be a non-empty string")
        page = ref.get("page")
        section = ref.get("section")
        if page is None and not _nonempty_str(section):
            errors.append(tag + "needs a 'page' or a 'section'")
        if page is not None and not (
            (_is_int(page) and page >= 0)
            or (isinstance(page, str) and bool(page.strip()))
        ):
            errors.append(tag + "'page' must be a non-negative integer or a non-empty string")
        if section is not None and not isinstance(section, str):
            errors.append(tag + "'section' must be a string")
        if ref.get("quote") is not None and not isinstance(ref.get("quote"), str):
            errors.append(tag + "'quote' must be a string")


def inspect_study(
    study_dir: Path, labels: Iterable[str] | None = None
) -> dict:
    """Validate claim cards against transcript segments.

    Returns {"reports": [...], "label_order": [...], "totals": {...}}.
    Each report has 'errors', 'warnings', 'status_counts', 'importance_counts',
    'verified_quotes', 'total', and enriched 'claims'.
    """
    study_dir = Path(study_dir)
    manifest = load_manifest(study_dir)
    lecture_by_label = {r.get("label"): r for r in manifest["lectures"] if isinstance(r, dict)}
    chosen = list(labels) if labels else [r.get("label") for r in manifest["lectures"] if isinstance(r, dict)]
    if not chosen:
        raise StudyError("no lectures registered in study_manifest.json; run 'study_bridge.py export ...' first")

    reports: list[dict] = []
    for label in chosen:
        record = lecture_by_label.get(label)
        report: dict = {
            "label": label,
            "title": (record or {}).get("title", ""),
            "errors": [],
            "warnings": [],
            "claims": [],
            "status_counts": {name: 0 for name in STATUSES},
            "importance_counts": {name: 0 for name in IMPORTANCES},
            "verified_quotes": 0,
            "total": 0,
        }
        reports.append(report)
        errors = report["errors"]
        warnings = report["warnings"]
        if record is None:
            errors.append(f"{label}: label is not registered in the manifest")
            continue
        source_path = _resolve_from_study(study_dir, str(record.get("source_json", "")))
        if not source_path.is_file():
            errors.append(f"{label}: source transcript JSON not found: {source_path}")
            continue
        try:
            data = json.loads(source_path.read_text(encoding="utf-8"))
            segments = validate_transcript(data)
        except (OSError, json.JSONDecodeError, StudyError) as exc:
            errors.append(f"{label}: cannot use source transcript: {exc}")
            continue
        by_id = {segment["id"]: segment for segment in segments}
        claims_path = study_dir / "claims" / f"{label}.jsonl"
        if not claims_path.exists():
            warnings.append(f"{label}: claims file not found yet ({claims_path.name}); skipped")
            continue

        seen_ids: set[str] = set()
        for lineno, line in enumerate(claims_path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"{label}:{lineno}: invalid JSON: {exc}")
                continue
            if not isinstance(raw, dict):
                errors.append(f"{label}:{lineno}: each claim line must be a JSON object")
                continue
            claim_id = raw.get("claim_id")
            where = _where(label, lineno, claim_id)
            claim_errors: list[str] = []
            if not _nonempty_str(claim_id):
                claim_errors.append(where + "'claim_id' must be a non-empty string")
            elif claim_id in seen_ids:
                claim_errors.append(where + "duplicate claim_id in this lecture")
            else:
                seen_ids.add(claim_id)
            for key in ("chapter", "topic"):
                if not _nonempty_str(raw.get(key)):
                    claim_errors.append(where + f"'{key}' must be a non-empty string")
            if raw.get("importance") not in IMPORTANCES:
                claim_errors.append(where + "'importance' must be one of " + ", ".join(IMPORTANCES))
            status = raw.get("status")
            if status not in STATUSES:
                claim_errors.append(where + "'status' must be one of " + ", ".join(STATUSES))
            teacher_segments = raw.get("teacher_segments", [])
            if not isinstance(teacher_segments, list):
                claim_errors.append(where + "'teacher_segments' must be a list of segment ids")
                teacher_segments = []
            valid_segment_ids: list[int] = []
            for seg_id in teacher_segments:
                if not _is_int(seg_id):
                    claim_errors.append(where + f"teacher_segments contains a non-integer id: {seg_id!r}")
                elif seg_id not in by_id:
                    claim_errors.append(where + f"unknown teacher segment id {seg_id}")
                else:
                    valid_segment_ids.append(seg_id)
            quote = raw.get("quote", "")
            if not isinstance(quote, str):
                claim_errors.append(where + "'quote' must be a string")
                quote = ""
            if "textbook" not in raw:
                claim_errors.append(where + "'textbook' is required (use [] when none)")
            _check_textbook_refs(raw.get("textbook", []), claim_errors, where)
            textbook = raw.get("textbook", []) if isinstance(raw.get("textbook", []), list) else []
            note = raw.get("note")
            if note is not None and not isinstance(note, str):
                claim_errors.append(where + "'note' must be a string when present")

            if valid_segment_ids:
                normalized_quote = normalize_for_match(quote)
                if not normalized_quote:
                    claim_errors.append(where + "quote is required when teacher_segments is non-empty")
                else:
                    pool = "".join(normalize_for_match(by_id[sid]["text"]) for sid in valid_segment_ids)
                    if normalized_quote not in pool:
                        claim_errors.append(
                            where + "quote not found verbatim in the listed teacher_segments "
                            f"{valid_segment_ids} (only whitespace/NFKC normalization is allowed)"
                        )
                    else:
                        report["verified_quotes"] += 1
            elif quote.strip():
                claim_errors.append(where + "quote is present but teacher_segments is empty")

            if not valid_segment_ids and not textbook:
                claim_errors.append(where + "needs at least one teacher segment or a textbook reference")

            if status == "aligned":
                if not valid_segment_ids:
                    warnings.append(where + "status 'aligned' has no valid teacher_segments")
                if not textbook:
                    warnings.append(where + "status 'aligned' has no textbook reference")
            elif status == "conflict":
                if not valid_segment_ids or not textbook:
                    warnings.append(where + "status 'conflict' should cite both teacher and textbook")
            elif status == "teacher_only" and textbook:
                warnings.append(where + "status 'teacher_only' has textbook references; consider 'aligned'")
            elif status == "textbook_only" and valid_segment_ids:
                warnings.append(where + "status 'textbook_only' has teacher_segments; consider 'aligned'")
            if raw.get("importance") == "high" and not textbook:
                warnings.append(where + "high-importance claim has no textbook reference")
            errors.extend(claim_errors)

            start = min((by_id[s]["start"] for s in valid_segment_ids), default=None)
            end = max((by_id[s]["end"] for s in valid_segment_ids), default=None)
            enriched = dict(raw)
            enriched["_label"] = label
            enriched["_start"] = start
            enriched["_end"] = end
            enriched["_title"] = report["title"]
            report["claims"].append(enriched)
            report["total"] += 1
            if status in report["status_counts"]:
                report["status_counts"][status] += 1
            if raw.get("importance") in report["importance_counts"]:
                report["importance_counts"][raw["importance"]] += 1

    totals = {
        "total": sum(r["total"] for r in reports),
        "errors": sum(len(r["errors"]) for r in reports),
        "warnings": sum(len(r["warnings"]) for r in reports),
        "verified_quotes": sum(r["verified_quotes"] for r in reports),
        "status_counts": {s: sum(r["status_counts"][s] for r in reports) for s in STATUSES},
    }
    return {"reports": reports, "label_order": chosen, "totals": totals}


def _print_report(result: dict) -> None:
    for report in result["reports"]:
        counts = report["status_counts"]
        summary = ", ".join(f"{STATUS_LABEL[s]}={counts[s]}" for s in STATUSES)
        print(
            f"[{report['label']}] claims={report['total']} verified_quotes={report['verified_quotes']} "
            f"errors={len(report['errors'])} warnings={len(report['warnings'])}"
        )
        print(f"  statuses: {summary}")
        for item in report["errors"]:
            print("  ERROR: " + item)
        for item in report["warnings"]:
            print("  WARN:  " + item)
    totals = result["totals"]
    print(
        f"TOTAL claims={totals['total']} verified_quotes={totals['verified_quotes']} "
        f"errors={totals['errors']} warnings={totals['warnings']}"
    )


def _md_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()


def _ref_short(ref: dict) -> str:
    parts: list[str] = []
    if ref.get("file"):
        parts.append(str(ref["file"]))
    if ref.get("page") not in (None, ""):
        parts.append(f"p.{ref['page']}")
    if ref.get("section"):
        parts.append(f"§{ref['section']}")
    return " ".join(parts)


def _ref_details(ref: dict) -> str:
    out = "《" + str(ref.get("file", "(未写教材)")) + "》"
    if ref.get("page") not in (None, ""):
        out += f" p.{ref['page']}"
    if ref.get("section"):
        out += f" §{ref['section']}"
    if ref.get("quote"):
        out += " — “" + str(ref["quote"]).strip() + "”"
    return out


def render_outline(result: dict) -> str:
    reports = result["reports"]
    entries = [claim for report in reports for claim in report["claims"]]
    lines = [
        "# 课堂 × 教材对齐大纲",
        "",
        "> 由 `study_bridge.py outline` 从 `claims/*.jsonl` 要点卡渲染。要改内容请改要点卡后重建，不要手改本文件。",
        "> 老师引文来自机器转写原文（未校订）；教材说法以你提供的教材为准；两类来源不混写。",
        "",
        "## 来源覆盖",
        "",
        "| 讲次 | 标题 | 要点数 | 老师原文校验通过 |",
        "|---|---|---:|---:|",
    ]
    for report in reports:
        lines.append(
            f"| {_md_cell(report['label'])} | {_md_cell(report['title'])} | {report['total']} | {report['verified_quotes']} |"
        )
    t = result["totals"]
    lines += [
        "",
        "状态计数：" + "，".join(f"{STATUS_LABEL[s]} `{s}` {t['status_counts'][s]}" for s in STATUSES),
        "",
        "## 一页速览",
        "",
        "| 讲次 | 编号 | 章节 | 考点 | 重要度 | 老师时间锚点 | 教材定位 | 状态 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for report in reports:
        for claim in report["claims"]:
            if claim.get("_start") is None:
                anchor = "—"
            else:
                anchor = f"[{hms(claim['_start'])}–{hms(claim['_end'])}]"
            textbook_refs = claim.get("textbook", []) if isinstance(claim.get("textbook"), list) else []
            located = "; ".join(_ref_short(r) for r in textbook_refs if isinstance(r, dict)) or "—"
            lines.append(
                "| {label} | {cid} | {chapter} | {topic} | {imp} | {anchor} | {located} | {status} |".format(
                    label=_md_cell(report["label"]),
                    cid=_md_cell(claim.get("claim_id", "")),
                    chapter=_md_cell(claim.get("chapter", "")),
                    topic=_md_cell(claim.get("topic", "")),
                    imp=IMPORTANCE_LABEL.get(claim.get("importance"), _md_cell(claim.get("importance", ""))),
                    anchor=anchor,
                    located=_md_cell(located),
                    status=STATUS_LABEL.get(claim.get("status"), _md_cell(claim.get("status", ""))),
                )
            )
    if not entries:
        lines.append("| — | — | — | 还没有要点卡 | — | — | — | — |")

    chapters: dict[str, list[dict]] = {}
    for claim in entries:
        chapters.setdefault(str(claim.get("chapter", "未分章")), []).append(claim)
    if chapters:
        lines += ["", "## 逐章大纲", ""]
        for chapter, claims in chapters.items():
            lines += [f"### {chapter}", ""]
            ordered = sorted(
                enumerate(claims),
                key=lambda pair: (pair[1].get("_start") is None, pair[1].get("_start") or 0.0, pair[0]),
            )
            for _, claim in ordered:
                status = claim.get("status", "")
                imp = claim.get("importance", "")
                lines += [
                    f"#### {claim.get('claim_id', '')} · {claim.get('topic', '')} · 重要度：{IMPORTANCE_LABEL.get(imp, imp)}",
                    "",
                ]
                if claim.get("teacher_segments"):
                    anchor = (
                        f"[{hms(claim['_start'])}–{hms(claim['_end'])}]"
                        if claim.get("_start") is not None
                        else "时间未知"
                    )
                    sids = ", ".join(str(sid) for sid in claim.get("teacher_segments", []))
                    lines.append(
                        f"- **老师原话**（{claim.get('_label', '')} {anchor} · seg {sids}）：“{str(claim.get('quote', '')).strip()}”"
                    )
                else:
                    lines.append("- **老师原话**：无（没有录音依据）")
                textbook_refs = claim.get("textbook", []) if isinstance(claim.get("textbook"), list) else []
                if textbook_refs:
                    for ref in textbook_refs:
                        if isinstance(ref, dict):
                            lines.append("- **教材**：" + _ref_details(ref))
                else:
                    lines.append("- **教材**：未定位")
                lines.append(
                    f"- **对齐状态**：{STATUS_LABEL.get(status, status)}（`{status}`）"
                )
                if claim.get("note"):
                    lines.append("- **备注**：" + str(claim["note"]).strip())
                lines.append("")

    gaps: list[str] = []
    for report in reports:
        for claim in report["claims"]:
            cid = f"{report['label']}/{claim.get('claim_id', '')}"
            status = claim.get("status")
            if status in ("conflict", "uncertain"):
                gaps.append(f"- {STATUS_LABEL[status]}：{cid} · {claim.get('topic', '')}")
            elif status == "teacher_only":
                gaps.append(f"- 仅录音（无教材定位）：{cid} · {claim.get('topic', '')}")
            elif status == "textbook_only":
                gaps.append(f"- 仅教材（课堂未讲）：{cid} · {claim.get('topic', '')}")
            if claim.get("importance") == "high" and not claim.get("textbook"):
                gaps.append(f"- 高重要度但缺教材定位：{cid} · {claim.get('topic', '')}")
    lines += ["", "## 待核对与缺口", ""]
    lines += gaps if gaps else ["- 暂无（以要点卡状态为准）"]
    lines += [
        "",
        "---",
        "",
        "*课堂引文校验只证明文字存在于所列转写段，不代表识别无误；术语、数字、公式仍须对照教材或回听。*",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Study bridge for lecture-transcriber: export time-anchored notes, validate claim cards, render the classroom x textbook outline."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create the study workspace folders and manifest")
    p_init.add_argument("study_dir")

    p_export = sub.add_parser("export", help="export a transcript JSON to time-anchored lecture notes")
    p_export.add_argument("transcript")
    p_export.add_argument("--study-dir", required=True)
    p_export.add_argument("--label", required=True, help="short lecture id used in file names, e.g. lec01")
    p_export.add_argument("--title", default=None)
    p_export.add_argument("--overwrite", action="store_true")

    p_check = sub.add_parser("check", help="validate claim cards against the cited transcript segments")
    p_check.add_argument("--study-dir", required=True)
    p_check.add_argument("--label", action="append", dest="labels", help="limit to one lecture (repeatable)")
    p_check.add_argument("--strict", action="store_true", help="treat warnings as failures")

    p_outline = sub.add_parser("outline", help="render outline.md from claim cards")
    p_outline.add_argument("--study-dir", required=True)
    p_outline.add_argument("--label", action="append", dest="labels", help="limit to one lecture (repeatable)")
    p_outline.add_argument("--out", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            manifest = init_study(Path(args.study_dir))
            print(f"Study workspace ready: {Path(args.study_dir).resolve()}")
            print(f"  manifest: {MANIFEST_NAME} · lectures: {len(manifest.get('lectures', []))}")
            print("Next: study_bridge.py export <transcript.json> --study-dir <dir> --label lec01 --title \"...\"")
            return 0

        if args.command == "export":
            record = export_transcript(
                Path(args.transcript), Path(args.study_dir), args.label, args.title, args.overwrite
            )
            print(
                f"Exported {record['label']}: lecture-notes/{record['label']}.md "
                f"({record['segment_count']} segments, {hms(record['duration_seconds'])})"
            )
            print(f"Next: write claims/{record['label']}.jsonl, then run: study_bridge.py check --study-dir {args.study_dir}")
            return 0

        if args.command == "check":
            result = inspect_study(Path(args.study_dir), args.labels)
            _print_report(result)
            failed = result["totals"]["errors"] > 0 or (
                args.strict and result["totals"]["warnings"] > 0
            )
            return 1 if failed else 0

        if args.command == "outline":
            result = inspect_study(Path(args.study_dir), args.labels)
            if result["totals"]["errors"]:
                _print_report(result)
                print("Refusing to render: fix the errors above first.", file=sys.stderr)
                return 1
            text = render_outline(result)
            out = Path(args.out) if args.out else Path(args.study_dir) / "outline.md"
            atomic_write(out, text)
            print(f"Wrote {out} ({result['totals']['total']} claims)")
            return 0
    except StudyError as exc:
        print(f"study_bridge: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
