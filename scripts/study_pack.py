#!/usr/bin/env python3
"""Study pack: turn a lecture-transcriber study workspace into practice material.

Companion to study_bridge.py.  It validates AI-written question / flashcard
JSONL against the claim cards, renders a printable mock exam with answers,
exports flashcards for Obsidian and Anki, writes Obsidian note skeletons,
and builds a single-file HTML study book with the vendored
teach-me-everything engine.

Standard library only.  Never edits transcripts, claims or the upstream tools.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import study_bridge as sb

TYPE_ORDER = ("mcq", "multi", "truefalse", "numeric", "short")
TYPE_LABEL = {
    "mcq": "单项选择题",
    "multi": "多项选择题",
    "truefalse": "判断题",
    "numeric": "数值题",
    "short": "简答题",
}
DEFAULT_MARKS = {"mcq": 2, "multi": 3, "truefalse": 1, "numeric": 4, "short": 8}
DIFFICULTIES = ("easy", "medium", "hard")
DIFFICULTY_LABEL = {"easy": "基础", "medium": "中等", "hard": "较难"}


class StudyPackError(Exception):
    """User-actionable error while validating or rendering study material."""


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _read_jsonl(path: Path, errors: list[str], where: str) -> list[tuple[int, Any]]:
    if not path.exists():
        return []
    rows: list[tuple[int, Any]] = []
    text = path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append((lineno, json.loads(line)))
        except json.JSONDecodeError as exc:
            errors.append(f"{where}:{lineno}: invalid JSON: {exc}")
    return rows


def _atomic_write(path: Path, text: str) -> None:
    sb.atomic_write(path, text)


# --------------------------------------------------------------------------
# Claim context and question / flashcard validation
# --------------------------------------------------------------------------

def claim_context(study_dir: Path) -> dict:
    """Load validated claim cards (via study_bridge) and index them."""
    study_dir = Path(study_dir)
    inspection = sb.inspect_study(study_dir)
    errors: list[str] = []
    warnings: list[str] = []
    claims: list[dict] = []
    for report in inspection["reports"]:
        errors.extend(report["errors"])
        warnings.extend(report["warnings"])
        label = report["label"]
        for claim in report["claims"]:
            item = dict(claim)
            item["_key"] = f"{label}/{claim.get('claim_id', '')}"
            claims.append(item)
    by_key = {claim["_key"]: claim for claim in claims}
    by_bare: dict[str, list[dict]] = {}
    for claim in claims:
        by_bare.setdefault(str(claim.get("claim_id", "")), []).append(claim)
    chapters: list[str] = []
    for claim in claims:
        name = str(claim.get("chapter", ""))
        if name and name not in chapters:
            chapters.append(name)
    return {
        "study_dir": study_dir,
        "manifest": sb.load_manifest(study_dir),
        "inspection": inspection,
        "claims": claims,
        "by_key": by_key,
        "by_bare": by_bare,
        "chapters": chapters,
        "claim_errors": errors,
        "claim_warnings": warnings,
    }


def resolve_claim(ctx: dict, ref: Any) -> dict | None:
    """Resolve 'lec01/C001' (preferred) or a unique bare 'C001'."""
    if not isinstance(ref, str) or not ref.strip():
        return None
    ref = ref.strip()
    if ref in ctx["by_key"]:
        return ctx["by_key"][ref]
    if "/" not in ref and ":" not in ref:
        hits = ctx["by_bare"].get(ref, [])
        if len(hits) == 1:
            return hits[0]
    return None


def _check_options(raw: dict, qtype: str, where: str, errors: list[str]) -> list[str] | None:
    options = raw.get("options")
    if not isinstance(options, list) or len(options) < 2:
        errors.append(where + "'options' must be a list of at least two strings")
        return None
    cleaned: list[str] = []
    for i, option in enumerate(options):
        if not _nonempty_str(option):
            errors.append(where + f"options[{i}] must be a non-empty string")
        else:
            cleaned.append(option)
    if len(set(cleaned)) != len(cleaned):
        errors.append(where + "options are duplicated")
    answer = raw.get("answer")
    if qtype == "mcq":
        if not (isinstance(answer, int) and not isinstance(answer, bool) and 0 <= answer < len(options)):
            errors.append(where + "mcq 'answer' must be a 0-based option index")
    elif qtype == "multi":
        if not (
            isinstance(answer, list)
            and answer
            and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < len(options) for x in answer)
            and len(set(answer)) == len(answer)
        ):
            errors.append(where + "multi 'answer' must be a non-empty list of distinct 0-based option indices")
    wrong = raw.get("wrong")
    if wrong is not None and (not isinstance(wrong, list) or len(wrong) != len(options)):
        errors.append(where + "'wrong' must have one entry per option (null for the right one)")
    elif isinstance(wrong, list):
        for i, item in enumerate(wrong):
            if item is not None and not isinstance(item, str):
                errors.append(where + f"wrong[{i}] must be a string or null")
    return cleaned


def validate_question(
    raw: Any, where: str, ctx: dict, seen_ids: set[str], errors: list[str], warnings: list[str]
) -> dict | None:
    """Validate one question object; return a normalized copy (or None if unusable)."""
    if not isinstance(raw, dict):
        errors.append(where + "must be a JSON object")
        return None
    q = dict(raw)
    qid = raw.get("qid")
    if not _nonempty_str(qid):
        errors.append(where + "'qid' must be a non-empty string")
    elif qid in seen_ids:
        errors.append(where + f"duplicate qid {qid!r}")
    else:
        seen_ids.add(qid)
    where = where + f" [{qid}]" if _nonempty_str(qid) else where

    if not _nonempty_str(raw.get("chapter")):
        errors.append(where + "'chapter' must be a non-empty string")
    if not _nonempty_str(raw.get("q")):
        errors.append(where + "'q' (the question text) must be a non-empty string")
    qtype = raw.get("type")
    if qtype not in TYPE_ORDER:
        errors.append(where + "'type' must be one of " + ", ".join(TYPE_ORDER))
        return None

    refs = raw.get("claims")
    if not isinstance(refs, list) or not refs:
        errors.append(where + "'claims' must be a non-empty list of claim ids (e.g. lec01/C001)")
        refs = []
    resolved: list[dict] = []
    for ref in refs:
        claim = resolve_claim(ctx, ref)
        if claim is None:
            errors.append(where + f"unknown claim reference {ref!r}")
        else:
            resolved.append(claim)
            if _nonempty_str(raw.get("chapter")) and claim.get("chapter") != raw.get("chapter"):
                warnings.append(
                    where + f"chapter {raw.get('chapter')!r} differs from claim {claim['_key']} "
                    f"chapter {claim.get('chapter')!r}"
                )

    if qtype in ("mcq", "multi"):
        _check_options(raw, qtype, where, errors)
    elif qtype == "truefalse":
        if not isinstance(raw.get("answer"), bool):
            errors.append(where + "truefalse 'answer' must be true or false")
    elif qtype == "numeric":
        if not _is_number(raw.get("answer")):
            errors.append(where + "numeric 'answer' must be a number")
        if raw.get("tolerance") is not None and not _is_number(raw.get("tolerance")):
            errors.append(where + "'tolerance' must be a number when present")
        if raw.get("unit") is not None and not isinstance(raw.get("unit"), str):
            errors.append(where + "'unit' must be a string when present")
    elif qtype == "short":
        if not _nonempty_str(raw.get("model")):
            errors.append(where + "short question needs a non-empty 'model' answer")
        if raw.get("points") is not None and not (
            isinstance(raw.get("points"), list) and all(isinstance(x, str) for x in raw["points"])
        ):
            errors.append(where + "'points' must be a list of strings when present")
    if qtype != "short" and not (_nonempty_str(raw.get("why")) or raw.get("solution")):
        errors.append(where + "needs a 'why' explanation (or 'solution' steps)")
    if raw.get("difficulty") is not None and raw.get("difficulty") not in DIFFICULTIES:
        errors.append(where + "'difficulty' must be easy, medium or hard")
    if raw.get("marks") is not None and (not _is_number(raw.get("marks")) or raw.get("marks") <= 0):
        errors.append(where + "'marks' must be a positive number")
    q["_marks"] = raw.get("marks", DEFAULT_MARKS[qtype])
    q["_claim_objs"] = resolved
    return q


def validate_flashcard(
    raw: Any,
    where: str,
    ctx: dict,
    seen_ids: set[str],
    errors: list[str],
    warnings: list[str],
) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(where + "must be a JSON object")
        return None
    card = dict(raw)
    cid = raw.get("card_id")
    if not _nonempty_str(cid):
        errors.append(where + "'card_id' must be a non-empty string")
    elif cid in seen_ids:
        errors.append(where + f"duplicate card_id {cid!r}")
    else:
        seen_ids.add(cid)
    where = where + f" [{cid}]" if _nonempty_str(cid) else where
    for key in ("front", "back"):
        if not _nonempty_str(raw.get(key)):
            errors.append(where + f"'{key}' must be a non-empty string")
    refs = raw.get("claims")
    if not isinstance(refs, list) or not refs:
        errors.append(where + "'claims' must be a non-empty list of claim ids")
        refs = []
    resolved = []
    for ref in refs:
        claim = resolve_claim(ctx, ref)
        if claim is None:
            errors.append(where + f"unknown claim reference {ref!r}")
        else:
            resolved.append(claim)
    chapter = raw.get("chapter")
    if chapter is None:
        chapter = resolved[0].get("chapter") if resolved else ""
        card["chapter"] = chapter
    elif not _nonempty_str(chapter):
        errors.append(where + "'chapter' must be non-empty when present")
    if chapter and resolved and any(c.get("chapter") != chapter for c in resolved):
        warnings.append(where + "chapter differs from one of its linked claims")
    tags = raw.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        errors.append(where + "'tags' must be a list of strings when present")
    return card


def check_workspace(study_dir: Path) -> dict:
    """Validate claims (through study_bridge) + questions.jsonl + flashcards.jsonl."""
    ctx = claim_context(study_dir)
    errors = list(ctx["claim_errors"])
    warnings = list(ctx["claim_warnings"])
    questions: list[dict] = []
    qseen: set[str] = set()
    qpath = ctx["study_dir"] / "questions.jsonl"
    for lineno, raw in _read_jsonl(qpath, errors, "questions.jsonl"):
        q = validate_question(raw, f"questions.jsonl:{lineno}", ctx, qseen, errors, warnings)
        if q is not None:
            questions.append(q)
    if not qpath.exists():
        warnings.append("questions.jsonl not found (no mock questions yet)")
    flashcards: list[dict] = []
    cseen: set[str] = set()
    cpath = ctx["study_dir"] / "flashcards.jsonl"
    for lineno, raw in _read_jsonl(cpath, errors, "flashcards.jsonl"):
        c = validate_flashcard(raw, f"flashcards.jsonl:{lineno}", ctx, cseen, errors, warnings)
        if c is not None:
            flashcards.append(c)
    if not cpath.exists():
        warnings.append("flashcards.jsonl not found (no flashcards yet)")

    linked = {claim["_key"] for q in questions for claim in q.get("_claim_objs", [])}
    for claim in ctx["claims"]:
        if claim.get("importance") == "high" and claim["_key"] not in linked:
            warnings.append(f"high-importance claim has no question: {claim['_key']} ({claim.get('topic', '')})")
    return {
        "ctx": ctx,
        "errors": errors,
        "warnings": warnings,
        "questions": questions,
        "flashcards": flashcards,
    }


def _print_check(result: dict) -> None:
    ctx = result["ctx"]
    for item in result["errors"]:
        print("ERROR: " + item)
    for item in result["warnings"]:
        print("WARN:  " + item)
    by_type: dict[str, int] = {}
    for q in result["questions"]:
        by_type[q["type"]] = by_type.get(q["type"], 0) + 1
    counts = ", ".join(f"{TYPE_LABEL[t]}={by_type.get(t, 0)}" for t in TYPE_ORDER)
    print(
        f"claims={len(ctx['claims'])} questions={len(result['questions'])} "
        f"flashcards={len(result['flashcards'])} errors={len(result['errors'])} "
        f"warnings={len(result['warnings'])}"
    )
    print("  types: " + counts)


def _require_clean(result: dict) -> None:
    if result["errors"]:
        raise StudyPackError("workspace has validation errors; run 'study_pack.py check --study-dir <dir>' and fix them first")
    if not result["questions"]:
        raise StudyPackError("questions.jsonl has no valid questions")


# --------------------------------------------------------------------------
# Mock exam rendering
# --------------------------------------------------------------------------

def _type_for_order(q: dict) -> str:
    return q.get("type", "short")


def _sorted_questions(questions: list[dict], chapter_order: list[str]) -> list[dict]:
    position = {name: i for i, name in enumerate(chapter_order)}
    return sorted(
        enumerate(questions),
        key=lambda pair: (position.get(pair[1].get("chapter", ""), len(chapter_order)), pair[0]),
    )


def _letters(options: list[str]) -> list[str]:
    return [chr(65 + i) for i in range(len(options))]


def render_mock_exam(questions: list[dict], ctx: dict, title: str | None = None) -> str:
    manifest = ctx["manifest"]
    meta = manifest.get("course", {}) if isinstance(manifest.get("course"), dict) else {}
    name = title or meta.get("name") or "课程复习"
    ordered = _sorted_questions(questions, ctx["chapters"])
    total = sum(float(q.get("_marks", 0)) for _, q in ordered)
    minutes = max(10, int(round(total * 1.5)))
    lines = [
        f"# {name} · 模拟试题（AI 拟题）",
        "",
        f"> **AI 根据课堂要点卡与教材生成的练习卷，不是往年真题。** 共 {len(ordered)} 题，满分 {total:g} 分，建议用时约 {minutes} 分钟。",
        "> 先限时闭卷作答；做完翻到 `mock-exam-answers.md` 对答案、写错因，再回 `outline.md` 的要点卡复习。",
        "",
        "姓名：____________　　日期：____________　　用时：______　　得分：______ / "
        + f"{total:g}",
        "",
        "---",
        "",
    ]
    display_order = [q for qtype in TYPE_ORDER for _, q in ordered if q.get("type") == qtype]
    numbers = {id(q): i for i, q in enumerate(display_order, 1)}
    for qtype in TYPE_ORDER:
        group = [(idx, q) for idx, q in ordered if q.get("type") == qtype]
        if not group:
            continue
        marks = ", ".join(sorted({f"{float(q.get('_marks', 0)):g}" for _, q in group}))
        lines += [f"## {TYPE_LABEL[qtype]}（{len(group)} 题，分值 {marks}）", ""]
        for idx, q in group:
            num = numbers[id(q)]
            lines.append(f"### {num}.（{float(q.get('_marks', 0)):g} 分）")
            lines.append("")
            lines.append(str(q.get("q", "")).strip())
            lines.append("")
            if qtype in ("mcq", "multi"):
                letters = _letters(q.get("options", []))
                for letter, option in zip(letters, q.get("options", [])):
                    lines.append(f"{letter}. {option}")
                lines.append("")
            elif qtype == "truefalse":
                lines.append("（　　）正确　　（　　）错误")
                lines.append("")
            elif qtype == "short":
                lines += ["答：", "", "　", "", "　", "", "　", ""]
            elif qtype == "numeric":
                lines += ["答：________________", ""]
            if q.get("hint"):
                lines += [f"> 提示：{q['hint']}", ""]
        lines.append("")
    lines += ["---", "", "交卷前检查：姓名、题号、单位、符号与有效数字。"]
    return "\n".join(lines).rstrip() + "\n"


def render_mock_answers(questions: list[dict], ctx: dict, title: str | None = None) -> str:
    manifest = ctx["manifest"]
    meta = manifest.get("course", {}) if isinstance(manifest.get("course"), dict) else {}
    name = title or meta.get("name") or "课程复习"
    ordered = _sorted_questions(questions, ctx["chapters"])
    lines = [
        f"# {name} · 模拟试题答案与解析",
        "",
        "> 配套 `mock-exam.md`。题目与解析均为 **AI 拟题**，不是往年真题；老师原话以原转写为准。",
        "",
    ]
    display_order = [q for qtype in TYPE_ORDER for _, q in ordered if q.get("type") == qtype]
    numbers = {id(q): i for i, q in enumerate(display_order, 1)}
    for qtype in TYPE_ORDER:
        group = [(idx, q) for idx, q in ordered if q.get("type") == qtype]
        if not group:
            continue
        lines += [f"## {TYPE_LABEL[qtype]}", ""]
        for idx, q in group:
            num = numbers[id(q)]
            lines += [f"### {num}. 题号 {q.get('qid', '')}（{float(q.get('_marks', 0)):g} 分）", ""]
            if qtype in ("mcq", "multi"):
                opts = q.get("options", [])
                letters = _letters(opts)
                if qtype == "mcq":
                    a = q.get("answer")
                    lines.append(f"**答案：{letters[a]}. {opts[a]}**" if isinstance(a, int) and 0 <= a < len(opts) else "**答案：见解析**")
                else:
                    ans = q.get("answer", [])
                    lines.append("**答案：" + "；".join(f"{letters[i]}. {opts[i]}" for i in ans) + "**")
                lines.append("")
                if q.get("why"):
                    lines += ["**解析：** " + str(q["why"]), ""]
                wrong = q.get("wrong")
                if isinstance(wrong, list) and any(wrong):
                    lines.append("**错误选项原因：**")
                    for i, reason in enumerate(wrong):
                        if reason:
                            lines.append(f"- {letters[i]}. {opts[i]} — {reason}")
                    lines.append("")
            elif qtype == "truefalse":
                lines += [f"**答案：{'正确' if q.get('answer') else '错误'}**", ""]
                if q.get("why"):
                    lines += ["**解析：** " + str(q["why"]), ""]
            elif qtype == "numeric":
                unit = (" " + q["unit"]) if q.get("unit") else ""
                lines += [f"**答案：{q.get('answer')}{unit}**", ""]
                if q.get("tolerance") is not None:
                    lines += [f"容差：±{q['tolerance']}", ""]
                if q.get("why"):
                    lines += ["**解析：** " + str(q["why"]), ""]
            elif qtype == "short":
                lines += ["**参考答案：**", "", str(q.get("model", "")).strip(), ""]
                points = q.get("points")
                if isinstance(points, list) and points:
                    lines += ["**评分要点：**"] + [f"- {p}" for p in points] + [""]
            if q.get("solution"):
                steps = q["solution"]
                if isinstance(steps, list):
                    lines.append("**解题步骤：**")
                    for step in steps:
                        if isinstance(step, dict):
                            lines.append(f"- {step.get('text', '')}")
                        else:
                            lines.append(f"- {step}")
                    lines.append("")
            linked = q.get("_claim_objs", [])
            if linked:
                lines.append("**对应要点卡：** " + "；".join(
                    f"{c['_key']} · {c.get('topic', '')}" for c in linked
                ))
                lines.append("")
            lines.append("---")
            lines.append("")
    lines += [
        "## 错题复盘（自己填写）",
        "",
        "| 题号 | 我的答案 | 得分 | 错因（概念不清/看错条件/计算粗心/没写步骤） | 回看要点卡 | 下次复习日期 |",
        "|---|---|---|---|---|---|",
        "|  |  |  |  |  |  |",
        "",
    ]
    return "\n".join(lines).rstrip() + "\n"


def cmd_check(args) -> int:
    result = check_workspace(Path(args.study_dir))
    _print_check(result)
    failed = bool(result["errors"]) or (args.strict and bool(result["warnings"]))
    return 1 if failed else 0


def cmd_exam(args) -> int:
    result = check_workspace(Path(args.study_dir))
    _print_check(result)
    _require_clean(result)
    out_dir = Path(args.out_dir) if args.out_dir else Path(args.study_dir) / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    title = args.title
    _atomic_write(out_dir / "mock-exam.md", render_mock_exam(result["questions"], result["ctx"], title))
    _atomic_write(out_dir / "mock-exam-answers.md", render_mock_answers(result["questions"], result["ctx"], title))
    _atomic_write(
        out_dir / "mistake-log.csv",
        "\ufeff题号,我的答案,得分,错因,回看要点卡,下次复习日期\n"
        + "\n".join(
            f"{q.get('qid', '')},,,,,,"
            for _, q in _sorted_questions(result["questions"], result["ctx"]["chapters"])
        )
        + "\n",
    )
    print(f"Wrote {out_dir / 'mock-exam.md'}")
    print(f"Wrote {out_dir / 'mock-exam-answers.md'}")
    print(f"Wrote {out_dir / 'mistake-log.csv'}")
    return 0


# --------------------------------------------------------------------------
# Flashcards (Obsidian + Anki)
# --------------------------------------------------------------------------

def _sorted_flashcards(cards: list[dict], chapter_order: list[str]) -> list[tuple[int, dict]]:
    position = {name: i for i, name in enumerate(chapter_order)}
    return sorted(
        enumerate(cards),
        key=lambda pair: (position.get(pair[1].get("chapter", ""), len(chapter_order)), pair[0]),
    )


def render_flashcards_md(flashcards: list[dict], ctx: dict, title: str | None = None) -> str:
    meta = ctx["manifest"].get("course", {}) if isinstance(ctx["manifest"].get("course"), dict) else {}
    name = title or meta.get("name") or "课程复习"
    ordered = _sorted_flashcards(flashcards, ctx["chapters"])
    lines = [
        f"# {name} · 复习闪卡",
        "",
        "> 正面 → 单独一行 `?` → 背面，是 Obsidian Spaced Repetition 插件的卡片语法。",
        "> 闪卡为 AI 编写，请对照 `outline.md` 的要点卡与教材核对。",
        "",
    ]
    groups: dict[str, list[dict]] = {}
    for _, card in ordered:
        groups.setdefault(str(card.get("chapter") or "未分章"), []).append(card)
    for chapter, cards in groups.items():
        lines += [f"## {chapter}", ""]
        for card in cards:
            lines.append(str(card.get("front", "")).strip())
            lines.append("?")
            lines.append(str(card.get("back", "")).strip())
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _anki_field(text: Any) -> str:
    text = html.escape(str(text).strip(), quote=False)
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>").replace("\t", "    ")


def _anki_tag(text: str) -> str:
    return re.sub(r"\s+", "_", text.strip()) or "study"


def render_anki_tsv(flashcards: list[dict]) -> str:
    lines = ["#separator:Tab", "#html:true", "#columns:Front\tBack\tTags"]
    for card in flashcards:
        tags = ["study"] + [t for t in card.get("tags", []) if isinstance(t, str) and t.strip()]
        tag_text = " ".join(dict.fromkeys(_anki_tag(t) for t in tags))
        lines.append("\t".join([_anki_field(card.get("front", "")), _anki_field(card.get("back", "")), tag_text]))
    return "\n".join(lines) + "\n"


def cmd_cards(args) -> int:
    result = check_workspace(Path(args.study_dir))
    _print_check(result)
    if result["errors"]:
        print("study_pack: fix validation errors first", file=sys.stderr)
        return 2
    if not result["flashcards"]:
        raise StudyPackError("flashcards.jsonl has no valid flashcards")
    out_dir = Path(args.out_dir) if args.out_dir else Path(args.study_dir) / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write(
        out_dir / "flashcards.md",
        render_flashcards_md(result["flashcards"], result["ctx"], getattr(args, "title", None)),
    )
    _atomic_write(out_dir / "anki.tsv", render_anki_tsv(result["flashcards"]))
    print(f"Wrote {out_dir / 'flashcards.md'}")
    print(f"Wrote {out_dir / 'anki.tsv'}")
    return 0


# --------------------------------------------------------------------------
# Obsidian note skeleton (Smart Notes style)
# --------------------------------------------------------------------------

def _claim_anchor(claim: dict) -> str:
    if claim.get("_start") is None:
        return "无时间锚点"
    return f"[{sb.hms(claim['_start'])}–{sb.hms(claim['_end'])}]"


def render_note(
    chapter: str, claims: list[dict], cards: list[dict], course_name: str
) -> str:
    lines = [
        "---",
        "tags: [study, flashcards, review]",
        f'subject: "{course_name}"',
        "type: generic",
        f"created: {date.today().isoformat()}",
        "---",
        "",
        f"# {chapter}",
        "",
        "Related: [[_Index]]",
        "",
        "> 这是 lecture-transcriber 从要点卡自动生成的 Obsidian 笔记骨架。",
        "> 先用它自测；把不懂的地方补充进来——你自己的文字优先于任何生成内容。",
        "",
    ]
    for claim in claims:
        imp = sb.IMPORTANCE_LABEL.get(claim.get("importance"), claim.get("importance", ""))
        lines += [f"## {claim.get('topic', '')}（重要度：{imp}）", ""]
        if claim.get("note"):
            lines += [str(claim["note"]).strip(), ""]
        if claim.get("teacher_segments") and claim.get("quote"):
            lines += [
                "> [!note] 老师原话（机器转写，未校订）",
                f"> {_claim_anchor(claim)} · {claim.get('_label', '')} · seg "
                + ", ".join(str(x) for x in claim.get("teacher_segments", [])),
                f"> “{str(claim['quote']).strip()}”",
                "",
            ]
        refs = claim.get("textbook", []) if isinstance(claim.get("textbook"), list) else []
        if refs:
            lines.append("> [!example] 教材定位")
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                location = f"《{ref.get('file', '')}》"
                if ref.get("page") not in (None, ""):
                    location += f" p.{ref['page']}"
                if ref.get("section"):
                    location += f" §{ref['section']}"
                quote = f" — “{ref['quote']}”" if ref.get("quote") else ""
                lines.append(f"> {location}{quote}")
            lines.append("")
        status = claim.get("status")
        if status in ("conflict", "uncertain"):
            lines += [f"> [!warning] {sb.STATUS_LABEL.get(status, status)}", "> 回看要点卡并核对教材/原录音后再下结论。", ""]
        lines += ["---", ""]
    lines += ["## Flashcards", "", "<!-- Q / ? / A：Obsidian Spaced Repetition 插件语法 -->", ""]
    if cards:
        for card in cards:
            lines.append(str(card.get("front", "")).strip())
            lines.append("?")
            lines.append(str(card.get("back", "")).strip())
            lines.append("")
    else:
        lines += ["（这一章还没有闪卡。）", ""]
    return "\n".join(lines).rstrip() + "\n"


def export_notes(study_dir: Path, out_dir: Path | None = None) -> list[Path]:
    result = check_workspace(study_dir)
    if result["errors"]:
        raise StudyPackError("workspace has validation errors; fix them before exporting notes")
    ctx = result["ctx"]
    if not ctx["claims"]:
        raise StudyPackError("no claim cards found; use study_bridge.py export and write claims/*.jsonl first")
    meta = ctx["manifest"].get("course", {}) if isinstance(ctx["manifest"].get("course"), dict) else {}
    course_name = str(meta.get("name") or "课程复习")
    out_dir = Path(out_dir) if out_dir else Path(study_dir) / "generated" / "notes"
    out_dir.mkdir(parents=True, exist_ok=True)
    chapter_ids: dict[str, str] = {}
    for i, chapter in enumerate(ctx["chapters"], 1):
        chapter_ids.setdefault(chapter, f"ch{i:02d}")
    cards_by_chapter: dict[str, list[dict]] = {}
    for card in result["flashcards"]:
        cards_by_chapter.setdefault(str(card.get("chapter", "")), []).append(card)
    claims_by_chapter: dict[str, list[dict]] = {}
    for claim in ctx["claims"]:
        claims_by_chapter.setdefault(str(claim.get("chapter", "")), []).append(claim)

    written: list[Path] = []
    index = [
        f"# {course_name} — Index",
        "",
        "| Chapter | Note | Claims | Flashcards |",
        "|---|---|---:|---:|",
    ]
    for chapter in ctx["chapters"]:
        name = chapter_ids[chapter]
        claims = claims_by_chapter.get(chapter, [])
        cards = cards_by_chapter.get(chapter, [])
        _atomic_write(out_dir / f"{name}.md", render_note(chapter, claims, cards, course_name))
        written.append(out_dir / f"{name}.md")
        index.append(f"| {chapter} | [[{name}]] | {len(claims)} | {len(cards)} |")
    _atomic_write(out_dir / "_Index.md", "\n".join(index) + "\n")
    written.append(out_dir / "_Index.md")
    progress = [
        f"# {course_name} — Progress & Config",
        "",
        "## Config",
        "- Type: generic",
        "- Note language(s): zh",
        "- Flashcards: on",
        "- Source: lecture-transcriber study_bridge claim cards (auto-generated skeleton)",
        "",
        "## Gaps",
        "",
    ]
    gap_claims = [c for c in ctx["claims"] if c.get("status") in ("uncertain", "conflict")]
    if gap_claims:
        for claim in gap_claims:
            progress += [
                f"### {claim.get('topic', '')}",
                f"- Status: {sb.STATUS_LABEL.get(claim.get('status'), claim.get('status'))}",
                f"- Claim: {claim['_key']}",
                "",
            ]
    else:
        progress += ["（暂无来自要点卡的待核对项；做完模拟题后把错题回填到这里。）", ""]
    _atomic_write(out_dir / "_Progress.md", "\n".join(progress) + "\n")
    written.append(out_dir / "_Progress.md")
    return written


def cmd_notes(args) -> int:
    written = export_notes(Path(args.study_dir), Path(args.out_dir) if args.out_dir else None)
    print(f"Wrote {len(written)} note files to {written[0].parent}")
    return 0


# --------------------------------------------------------------------------
# HTML study book (teach-me-everything engine)
# --------------------------------------------------------------------------

TME_QUESTION_KEYS = {
    "type", "q", "options", "answer", "wrong", "why", "hint", "note", "solution",
    "marks", "test", "shuffle", "code", "lang", "difficulty", "tolerance", "unit",
    "model", "points",
}


def _literal(text: Any) -> str:
    """Escape a literal dollar so the teach-me-everything math checker accepts it."""
    return str(text).replace("$", "\\$")


def _tme_question(q: dict) -> dict:
    out = {k: v for k, v in q.items() if k in TME_QUESTION_KEYS}
    return out


def build_book_model(result: dict, title: str | None = None, book_id: str | None = None) -> dict:
    """Create a valid teach-me-everything book model from claims + questions + flashcards."""
    ctx = result["ctx"]
    claims = ctx["claims"]
    if not claims:
        raise StudyPackError("no claim cards found; write claims/*.jsonl before building a book")
    manifest = ctx["manifest"]
    course = manifest.get("course", {}) if isinstance(manifest.get("course"), dict) else {}
    name = title or course.get("name") or "课程复习"
    chapters = list(ctx["chapters"])
    chapter_ids = {chapter: f"ch{i:02d}" for i, chapter in enumerate(chapters, 1)}
    questions_by_chapter: dict[str, list[dict]] = {}
    for q in result["questions"]:
        questions_by_chapter.setdefault(str(q.get("chapter", "")), []).append(q)
    cards_by_chapter: dict[str, list[dict]] = {}
    for card in result["flashcards"]:
        cards_by_chapter.setdefault(str(card.get("chapter", "")), []).append(card)
    claims_by_chapter: dict[str, list[dict]] = {}
    for claim in claims:
        claims_by_chapter.setdefault(str(claim.get("chapter", "")), []).append(claim)

    sources: list[dict] = []
    for record in manifest.get("lectures", []):
        if isinstance(record, dict) and record.get("label"):
            sources.append({
                "id": str(record["label"]),
                "title": str(record.get("title") or record["label"]),
                "note": f"课堂转写原文（未校订），见 study/lecture-notes/{record['label']}.md",
            })
    textbooks = course.get("textbook", []) if isinstance(course.get("textbook"), list) else []
    for i, book in enumerate(textbooks, 1):
        if isinstance(book, dict):
            sources.append({
                "id": f"textbook-{i}",
                "title": str(book.get("title") or book.get("file") or f"教材 {i}"),
                "note": "用户提供的教材（见 study_manifest.json）",
            })
        else:
            sources.append({"id": f"textbook-{i}", "title": str(book), "note": "用户提供的教材"})

    topics: list[dict] = []
    generated: list[dict] = []
    for chapter in chapters:
        tid = chapter_ids[chapter]
        chapter_claims = claims_by_chapter.get(chapter, [])
        blocks: list[dict] = []
        for claim in chapter_claims:
            imp = sb.IMPORTANCE_LABEL.get(claim.get("importance"), claim.get("importance", ""))
            blocks.append({"type": "heading", "text": f"{claim.get('topic', '')}（重要度：{imp}）"})
            parts: list[str] = []
            if claim.get("teacher_segments") and claim.get("quote"):
                segs = ", ".join(str(x) for x in claim.get("teacher_segments", []))
                parts.append(
                    f"**老师原话**（{_claim_anchor(claim)} · {claim.get('_label', '')} · seg {segs}）：\n\n"
                    f"> {_literal(str(claim['quote']).strip()).replace(chr(10), ' ')}"
                )
            refs = claim.get("textbook", []) if isinstance(claim.get("textbook"), list) else []
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                location = f"《{_literal(ref.get('file', ''))}》"
                if ref.get("page") not in (None, ""):
                    location += f" p.{ref['page']}"
                if ref.get("section"):
                    location += f" §{ref['section']}"
                if ref.get("quote"):
                    location += f" — “{_literal(ref['quote']).replace(chr(10), ' ')}”"
                parts.append(f"**教材定位**：{location}")
            if claim.get("note"):
                parts.append("**桥接笔记**：" + str(claim["note"]).strip())
            parts.append(f"**对齐状态**：{sb.STATUS_LABEL.get(claim.get('status'), claim.get('status', ''))}")
            blocks.append({"type": "text", "text": "\n\n".join(parts)})
        quiz = [_tme_question(q) for q in questions_by_chapter.get(chapter, [])]
        cards = [{"front": str(c.get("front", "")), "back": str(c.get("back", ""))}
                 for c in cards_by_chapter.get(chapter, [])]
        topic = {
            "id": tid,
            "title": chapter,
            "summary": f"共 {len(chapter_claims)} 个考点，其中高重要度 "
                       f"{sum(1 for c in chapter_claims if c.get('importance') == 'high')} 个。",
            "minutes": max(5, len(chapter_claims) * 4),
            "goals": [f"复习并自测本章 {len(chapter_claims)} 个考点"],
            "blocks": blocks,
            "quiz": quiz,
            "flashcards": cards,
            "keyPoints": [
                f"**{c.get('topic', '')}**（{sb.IMPORTANCE_LABEL.get(c.get('importance'), '')}）"
                for c in chapter_claims
            ],
        }
        topics.append(topic)
        generated.append({"id": tid, "file": f"topics/{tid}.json"})

    has_quiz = bool(result["questions"])
    has_cards = bool(result["flashcards"])
    slug = re.sub(r"[^a-z0-9]+", "-", (book_id or "lecture-study").lower()).strip("-") or "lecture-study"
    book = {
        "meta": {
            "id": slug,
            "title": str(name),
            "subtitle": "课堂×教材对齐 · 自动复习书（基础版）",
            "subject": str(course.get("name") or str(name)),
            "language": "zh",
            "basedOn": "material",
            "look": "notebook",
            "purpose": "exam",
            "created": date.today().isoformat(),
            "disclaimer": "AI 生成的复习底稿。老师引文来自机器转写，务必对照教材和原录音；练习题是 AI 拟题，不是往年真题。",
            "unitName": "章",
            "glanceName": "考前速查",
            "howTo": True,
        },
        "features": {
            "levels": False,
            "examples": False,
            "stepByStep": False,
            "linking": False,
            "patterns": False,
            "interactives": False,
            "quizzes": has_quiz,
            "flashcards": has_cards,
            "test": has_quiz,
            "glance": True,
            "citations": False,
            "map": False,
            "wordsToggle": False,
            "credit": True,
        },
        "levels": ["simple"],
        "settings": {"minExamples": 0, "shuffleOptions": True},
        "order": [t["id"] for t in topics],
        "sources": sources,
    }
    if not has_quiz:
        book["settings"]["shuffleOptions"] = False
    return {"book": book, "topics": topics}


def build_html_book(
    study_dir: Path, out_dir: Path | None = None, title: str | None = None,
    book_id: str | None = None, run_build: bool = True,
) -> dict:
    result = check_workspace(study_dir)
    if result["errors"]:
        raise StudyPackError("workspace has validation errors; fix them before building the HTML book")
    model = build_book_model(result, title=title, book_id=book_id)
    book_dir = Path(out_dir) if out_dir else Path(study_dir) / "generated" / "book"
    topics_dir = book_dir / "topics"
    topics_dir.mkdir(parents=True, exist_ok=True)
    # remove stale topic files we previously generated (keep unrelated user files)
    for stale in topics_dir.glob("ch*.json"):
        if stale.name not in {Path(t["file"]).name for t in model["topics"]}:
            stale.unlink()
    _atomic_write(book_dir / "book.json", json.dumps(model["book"], ensure_ascii=False, indent=2) + "\n")
    for topic in model["topics"]:
        _atomic_write(book_dir / "topics" / f"{topic['id']}.json",
                      json.dumps(topic, ensure_ascii=False, indent=2) + "\n")
    out = {"book_dir": book_dir, "index": None, "topics": len(model["topics"])}
    if run_build:
        builder = Path(__file__).resolve().parents[1] / "integrations" / "teach-me-everything" / "scripts" / "build.py"
        if not builder.is_file():
            raise StudyPackError(f"teach-me-everything builder not found: {builder}")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        index = book_dir / "index.html"
        proc = subprocess.run(
            [sys.executable, str(builder), str(book_dir), "-o", str(index)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise StudyPackError("teach-me-everything build failed: " + (" | ".join(detail[-6:]) if detail else "unknown error"))
        out["index"] = index
    return out


def cmd_book(args) -> int:
    built = build_html_book(
        Path(args.study_dir), Path(args.out_dir) if args.out_dir else None,
        args.title, args.book_id, run_build=not args.no_build,
    )
    print(f"Wrote {built['book_dir'] / 'book.json'} ({built['topics']} chapters)")
    if built["index"] is not None:
        print(f"Wrote {built['index']}")
    return 0


def coach_handoff(
    study_dir: Path, exam_date: str | None = None, profile: str | None = None,
    lang: str | None = None, run_setup: bool = True,
) -> dict:
    """Assemble a coach course folder and (by default) run coach.py setup."""
    study_dir = Path(study_dir)
    result = check_workspace(study_dir)
    if result["errors"]:
        raise StudyPackError("workspace has validation errors; fix them before coach handoff")
    ctx = result["ctx"]
    course = study_dir / "generated" / "coach-course"
    course.mkdir(parents=True, exist_ok=True)
    materials = study_dir / "coach-materials"
    if materials.is_dir():
        for item in materials.iterdir():
            dest = course / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            elif item.is_file():
                shutil.copy2(item, dest)
    copied = 0
    notes_dir = study_dir / "lecture-notes"
    if notes_dir.is_dir():
        for note in sorted(notes_dir.glob("*.md")):
            shutil.copy2(note, course / note.name)
            copied += 1
    if copied == 0:
        raise StudyPackError("no lecture-notes/*.md found; export a transcript with study_bridge.py first")
    if exam_date is None:
        meta = ctx["manifest"].get("course", {}) if isinstance(ctx["manifest"].get("course"), dict) else {}
        candidate = meta.get("exam_date") if isinstance(meta, dict) else None
        if isinstance(candidate, str) and candidate.strip():
            exam_date = candidate.strip()
    out = {"course_dir": course, "notes": copied, "setup": None}
    if run_setup:
        coach = Path(__file__).resolve().parents[1] / "integrations" / "universal-exam-cram-coach" / "coach.py"
        if not coach.is_file():
            raise StudyPackError(f"vendored Exam Cram Coach not found: {coach}")
        command = [sys.executable, str(coach), "setup", str(course)]
        if exam_date:
            command += ["--date", exam_date]
        if profile:
            command += ["--profile", profile]
        if lang:
            command += ["--lang", lang]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise StudyPackError("Exam Cram Coach setup failed: " + (" | ".join(detail[-5:]) if detail else "unknown error"))
        out["setup"] = proc.returncode
    return out


def cmd_coach(args) -> int:
    handed = coach_handoff(
        Path(args.study_dir), exam_date=args.date, profile=args.profile,
        lang=args.lang, run_setup=not args.no_setup,
    )
    print(f"Coach course folder: {handed['course_dir']} ({handed['notes']} lecture notes)")
    if handed["setup"] == 0:
        print("Next: use your agent with the Exam Cram Coach workflow; its state is in "
              f"{handed['course_dir'] / 'exam-cram'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Study pack: validate and render mock exams, flashcards, notes and an HTML study book from a lecture-transcriber study workspace."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check", help="validate questions.jsonl and flashcards.jsonl against claim cards")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--strict", action="store_true")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("exam", help="render a printable mock exam, answer key and mistake log")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--out-dir", default=None)
    p.add_argument("--title", default=None)
    p.set_defaults(func=cmd_exam)
    p = sub.add_parser("cards", help="export flashcards.md (Obsidian SR) and anki.tsv")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--out-dir", default=None)
    p.add_argument("--title", default=None)
    p.set_defaults(func=cmd_cards)
    p = sub.add_parser("notes", help="write Obsidian note skeletons (_Index/_Progress/chapters)")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--out-dir", default=None)
    p.set_defaults(func=cmd_notes)
    p = sub.add_parser("book", help="build an interactive single-file HTML study book (teach-me-everything)")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--out-dir", default=None)
    p.add_argument("--title", default=None)
    p.add_argument("--book-id", default=None)
    p.add_argument("--no-build", action="store_true", help="only write book.json/topics; do not run the HTML build")
    p.set_defaults(func=cmd_book)
    p = sub.add_parser("coach", help="prepare an Exam Cram Coach course folder and run its setup")
    p.add_argument("--study-dir", required=True)
    p.add_argument("--date", default=None, help="exam date YYYY-MM-DD (default: study_manifest course.exam_date)")
    p.add_argument("--profile", choices=("small", "large"), default=None)
    p.add_argument("--lang", choices=("zh", "en"), default=None)
    p.add_argument("--no-setup", action="store_true", help="copy the course folder but do not run coach.py setup")
    p.set_defaults(func=cmd_coach)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except StudyPackError as exc:
        print(f"study_pack: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
