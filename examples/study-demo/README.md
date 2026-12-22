# Study Pack 端到端示例（虚构内容）

这是**虚构的演示课程**《示例课 · Cache 与存储层次》的完整 study workspace，用来展示从“对齐大纲”到各种复习成品的长相；其中的教材页码、考试日期和题目都是演示数据，**不是任何真实课程或真题**。

## 这个示例里有什么

```text
study/
  source/lecture-demo.json     # 5 段手工写的演示转写（代替真实录音转写）
  study_manifest.json          # course 元数据 + lec01 记录
  lecture-notes/lec01.md       # study_bridge export：带时间锚点/seg 的原文
  claims/lec01.jsonl           # 5 张课堂要点卡（4 aligned + 1 teacher_only）
  outline.md                   # 课堂×教材对齐大纲
  questions.jsonl              # 6 道 AI 拟题（mcq / truefalse / numeric / short）
  flashcards.jsonl             # 5 张闪卡
  generated/
    mock-exam.md               # 模拟卷
    mock-exam-answers.md       # 答案、解析、评分要点、对应要点卡
    mistake-log.csv            # 错题复盘表
    flashcards.md              # Obsidian Spaced Repetition 语法
    anki.tsv                   # Anki 导入
    notes/_Index.md, _Progress.md, ch01.md, ch02.md
    book/book.json, topics/ch01.json, topics/ch02.json, index.html
```

打开 `study/generated/book/index.html` 即可看到单文件 HTML 复习书（考点、老师原话、教材定位、题、闪卡、限时测试）。它是 Study Pack 自动转出的**基础版**（`levels/examples/interactives=false`）；更丰富的三级讲解/例题可按 `references/study-workflow.md` 扩写 `book/topics/*.json` 后重建。

## 重跑

在本仓库根目录（`lecture-transcriber/`）：

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
$study = ".\examples\study-demo\study"
& $py ".\scripts\study_bridge.py" check --study-dir $study
& $py ".\scripts\study_bridge.py" outline --study-dir $study
& $py ".\scripts\study_pack.py" check --study-dir $study
& $py ".\scripts\study_pack.py" exam --study-dir $study
& $py ".\scripts\study_pack.py" cards --study-dir $study
& $py ".\scripts\study_pack.py" notes --study-dir $study
& $py ".\scripts\study_pack.py" book --study-dir $study --title "示例课 · Cache 与存储层次" --book-id demo-cache
```

真实课程请按 [`references/study-workflow.md`](../../references/study-workflow.md)：先转写/复核，再导出讲稿 → 写 claims → `check` → `outline` → 写 questions/flashcards → 生成材料。老师引文只来自原始转写；教材定位只来自真的看过的教材页；没定位就保留 `teacher_only` / `uncertain`，不硬凑。
