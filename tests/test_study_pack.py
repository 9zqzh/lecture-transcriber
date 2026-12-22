"""Offline tests for study_pack: question/flashcard validation and mock exams."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import study_bridge as sb  # noqa: E402
import study_pack as sp  # noqa: E402


def write_transcript(path: Path) -> Path:
    payload = {
        "meta": {"engine": "test-engine", "duration": 48.0, "input_name": "lesson.wav"},
        "segments": [
            {"id": 1, "start": 0.0, "end": 12.5, "text": "第一段：堆站是后进先出。"},
            {"id": 2, "start": 12.5, "end": 25.0, "text": "第二段：Cache 写回法只写缓存。"},
            {"id": 3, "start": 25.0, "end": 48.0, "text": "第三段：重点记住，写分配配合写回。"},
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def claim(cid: str, chapter: str, topic: str, segments: list[int], quote: str, **extra) -> dict:
    base = {
        "claim_id": cid,
        "chapter": chapter,
        "topic": topic,
        "importance": "medium",
        "status": "teacher_only",
        "teacher_segments": segments,
        "quote": quote,
        "textbook": [],
    }
    base.update(extra)
    return base


def make_study(td: str) -> Path:
    study = Path(td) / "study"
    transcript = write_transcript(Path(td) / "lesson.json")
    sb.export_transcript(transcript, study, "lec01", "第1讲 示例")
    claims = [
        claim(
            "C001",
            "第1章 Cache",
            "写回法",
            [2],
            "Cache 写回法只写缓存。",
            importance="high",
            status="aligned",
            textbook=[{"file": "教材.pdf", "page": 12, "section": "1.2"}],
        ),
        claim("C002", "第2章 性能", "Amdahl 定律", [3], "重点记住，写分配配合写回。"),
    ]
    (study / "claims" / "lec01.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in claims) + "\n", encoding="utf-8"
    )
    return study


def question(**overrides) -> dict:
    q = {
        "qid": "Q001",
        "chapter": "第1章 Cache",
        "claims": ["lec01/C001"],
        "type": "mcq",
        "q": "写回法在命中时主要写哪里？",
        "options": ["只写主存", "只写缓存", "同时写两者", "都不写"],
        "answer": 1,
        "why": "写回法命中时只修改缓存块，替换时才写回主存。",
        "wrong": ["写穿法才同时写主存和缓存。", None, "这是写穿法的行为。", "命中后至少会更新缓存。"],
        "difficulty": "medium",
    }
    q.update(overrides)
    return q


def put_questions(study: Path, items: list[dict]) -> None:
    (study / "questions.jsonl").write_text(
        "\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n", encoding="utf-8"
    )


class TestStudyPack(unittest.TestCase):
    def test_valid_question_passes_and_links_claim(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            put_questions(study, [question()])
            result = sp.check_workspace(study)
            self.assertEqual(result["errors"], [])
            self.assertEqual(len(result["questions"]), 1)
            self.assertEqual(result["questions"][0]["_claim_objs"][0]["_key"], "lec01/C001")
            self.assertTrue(any("flashcards.jsonl not found" in w for w in result["warnings"]))
            self.assertFalse(any("high-importance claim has no question" in w for w in result["warnings"]))

    def test_question_validation_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            bad = [
                question(qid="Q001", answer=9),
                question(qid="Q001", options=["a"], answer=0, wrong=[None]),
                question(qid="Q002", type="short", model=""),
                question(qid="Q003", claims=["lec01/NOPE"]),
                question(qid="Q004", why=""),
                question(qid="Q005", type="truefalse", answer="true"),
                question(qid="Q006", type="multi", answer=[0, 0]),
            ]
            put_questions(study, bad)
            result = sp.check_workspace(study)
            joined = "\n".join(result["errors"])
            self.assertIn("duplicate qid", joined)
            self.assertIn("0-based option index", joined)
            self.assertIn("at least two", joined)
            self.assertIn("short question needs", joined)
            self.assertIn("unknown claim reference", joined)
            self.assertIn("needs a 'why'", joined)
            self.assertIn("must be true or false", joined)
            self.assertIn("distinct 0-based option indices", joined)

    def test_exam_groups_types_and_hides_answers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            items = [
                question(),
                question(
                    qid="Q002",
                    type="numeric",
                    q="加速比上限是多少？",
                    answer=5,
                    unit="倍",
                    why="Amdahl 定律的极限是 1/(1-f)。",
                    claims=["C002"],
                    chapter="第2章 性能",
                ),
                question(
                    qid="Q003",
                    type="short",
                    q="说明写回法的步骤。",
                    model="命中只写缓存；替换时把脏块写回主存。",
                    points=["命中只写缓存", "替换时写回脏块"],
                    claims=["C001"],
                ),
            ]
            put_questions(study, items)
            result = sp.check_workspace(study)
            self.assertEqual(result["errors"], [])
            exam = sp.render_mock_exam(result["questions"], result["ctx"], "测试课程")
            self.assertIn("# 测试课程 · 模拟试题（AI 拟题）", exam)
            self.assertIn("不是往年真题", exam)
            self.assertIn("## 单项选择题", exam)
            self.assertIn("## 数值题", exam)
            self.assertIn("## 简答题", exam)
            self.assertIn("### 2.（4 分）", exam)
            self.assertIn("### 3.（8 分）", exam)
            self.assertIn("B. 只写缓存", exam)
            self.assertNotIn("写回法命中时只修改缓存块", exam)  # answer stays out of the paper
            answers = sp.render_mock_answers(result["questions"], result["ctx"], "测试课程")
            self.assertIn("**答案：B. 只写缓存**", answers)
            self.assertIn("**解析：** 写回法命中时只修改缓存块", answers)
            self.assertIn("### 2. 题号 Q002", answers)
            self.assertIn("lec01/C001 · 写回法", answers)
            self.assertIn("评分要点", answers)
            self.assertIn("错题复盘", answers)

    def test_exam_command_writes_three_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            put_questions(study, [question()])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = sp.main(["exam", "--study-dir", str(study), "--title", "测试课程"])
            self.assertEqual(rc, 0)
            generated = study / "generated"
            self.assertTrue((generated / "mock-exam.md").is_file())
            self.assertTrue((generated / "mock-exam-answers.md").is_file())
            log = (generated / "mistake-log.csv").read_text(encoding="utf-8-sig")
            self.assertIn("题号,我的答案,得分", log)
            self.assertIn("Q001", log)

    def test_exam_refuses_invalid_bank(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            put_questions(study, [question(answer=99)])
            err = io.StringIO()
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = sp.main(["exam", "--study-dir", str(study)])
            self.assertEqual(rc, 2)
            self.assertFalse((study / "generated" / "mock-exam.md").exists())
            self.assertIn("validation errors", err.getvalue())

    def test_flashcard_validation_and_exports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            cards = [
                {"card_id": "F001", "front": "写回法命中时写哪里？", "back": "只写缓存。",
                 "claims": ["lec01/C001"], "tags": ["Cache 写回"]},
                {"card_id": "F002", "front": "Amdahl 定律说什么？", "back": "整体加速受限于不可并行部分。",
                 "claims": ["C002"], "chapter": "第2章 性能"},
            ]
            (study / "flashcards.jsonl").write_text(
                "\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n", encoding="utf-8"
            )
            result = sp.check_workspace(study)
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["flashcards"][0]["chapter"], "第1章 Cache")
            md = sp.render_flashcards_md(result["flashcards"], result["ctx"], "测试课程")
            self.assertIn("## 第1章 Cache", md)
            self.assertIn("写回法命中时写哪里？\n?\n只写缓存。", md)
            self.assertIn("## 第2章 性能", md)
            tsv = sp.render_anki_tsv(result["flashcards"])
            self.assertTrue(tsv.startswith("#separator:Tab\n#html:true\n#columns:Front\tBack\tTags\n"))
            self.assertIn("写回法命中时写哪里？\t只写缓存。\tstudy Cache_写回", tsv)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = sp.main(["cards", "--study-dir", str(study)])
            self.assertEqual(rc, 0)
            self.assertTrue((study / "generated" / "flashcards.md").is_file())
            self.assertTrue((study / "generated" / "anki.tsv").is_file())

    def test_flashcard_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            cards = [
                {"card_id": "F001", "front": "", "back": "x", "claims": ["lec01/C001"]},
                {"card_id": "F001", "front": "q", "back": "a", "claims": ["lec01/NOPE"]},
            ]
            (study / "flashcards.jsonl").write_text(
                "\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n", encoding="utf-8"
            )
            result = sp.check_workspace(study)
            joined = "\n".join(result["errors"])
            self.assertIn("'front' must be a non-empty string", joined)
            self.assertIn("duplicate card_id", joined)
            self.assertIn("unknown claim reference", joined)

    def test_notes_export_creates_smart_notes_style_skeleton(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            cards = [
                {"card_id": "F001", "front": "写回法命中时写哪里？", "back": "只写缓存。",
                 "claims": ["lec01/C001"]},
            ]
            (study / "flashcards.jsonl").write_text(
                "\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n", encoding="utf-8"
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = sp.main(["notes", "--study-dir", str(study)])
            self.assertEqual(rc, 0)
            notes = study / "generated" / "notes"
            chapter = (notes / "ch01.md").read_text(encoding="utf-8")
            self.assertIn("# 第1章 Cache", chapter)
            self.assertIn("> [!note] 老师原话", chapter)
            self.assertIn("Cache 写回法只写缓存。", chapter)
            self.assertIn("> [!example] 教材定位", chapter)
            self.assertIn("## Flashcards", chapter)
            self.assertIn("写回法命中时写哪里？\n?\n只写缓存。", chapter)
            index = (notes / "_Index.md").read_text(encoding="utf-8")
            self.assertIn("[[ch01]]", index)
            self.assertIn("[[ch02]]", index)
            progress = (notes / "_Progress.md").read_text(encoding="utf-8")
            self.assertIn("## Config", progress)
            self.assertIn("## Gaps", progress)

    def test_html_book_builds_from_claims_questions_and_cards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            put_questions(study, [question()])
            cards = [
                {"card_id": "F001", "front": "写回法命中时写哪里？", "back": "只写缓存。",
                 "claims": ["lec01/C001"]},
            ]
            (study / "flashcards.jsonl").write_text(
                "\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n", encoding="utf-8"
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                built = sp.build_html_book(study, title="测试课程")
            index = built["index"]
            self.assertIsNotNone(index)
            self.assertTrue(index.is_file())
            text = index.read_text(encoding="utf-8")
            self.assertGreater(len(text), 100_000)
            self.assertIn("测试课程", text)
            self.assertIn("第1章 Cache", text)
            self.assertIn("ch01", text)
            self.assertTrue((study / "generated" / "book" / "book.json").is_file())
            self.assertEqual(built["topics"], 2)

    def test_coach_handoff_copies_notes_and_creates_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            study = make_study(td)
            materials = study / "coach-materials"
            materials.mkdir()
            (materials / "formula_sheet.md").write_text("# 公式表\\n示例公式", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = sp.main(["coach", "--study-dir", str(study), "--date", "2027-01-15", "--lang", "zh"])
            self.assertEqual(rc, 0)
            course = study / "generated" / "coach-course"
            self.assertTrue((course / "lec01.md").is_file())
            self.assertTrue((course / "formula_sheet.md").is_file())
            self.assertTrue((course / "exam-cram" / "study_state.json").is_file())
            self.assertTrue((course / "exam-cram" / "chapters.json").is_file())


if __name__ == "__main__":
    unittest.main()
