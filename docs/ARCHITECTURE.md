# 设计与数据流

## 目标与非目标

`lecture-transcriber` 是一个**本地转写工具包**：把单个或批量音视频转为可回查的机器初稿，为后续校对、做笔记、提炼知识或人工听写提供定位基础。它不试图自动生成“标准答案”，也不替用户静默纠正识别用词。

非目标：云端实时字幕、说话人身份识别、逐字准确率保证、版权课程内容分发、未经授权的人声克隆。原始稿和后校订稿是两种不同产物，不能混称。

## 引擎路由

```text
                  ┌─ 中文长录音首选 ─────────────────────────────────┐
输入音视频 ──────┤  funasr_transcriber.py + Paraformer-zh           ├─ 原始文本 + 粗粒度块级时间
                  └─ 或 SenseVoiceSmall 第二意见（标点/词级时间近似） ┘

                  ┌─ 其他语言/备选 ────────────────────────────────┐
同一输入 ────────┤  lecture_transcriber.py + faster-whisper CT2    ├─ 分段 + 质量代理指标
                  └────────────────────────────────────────────────┘
```

`funasr_transcriber.py` 读取本地模型目录的 `config.yaml`：`model:` 为 `Paraformer` 时走 Paraformer 路径，否则按 `SenseVoiceSmall` 处理。引擎输出格式并不完全相同，脚本做了最小兼容，不改变识别用词。

### FunASR 长音频路径

1. **输入准备**：压缩音视频用 ffmpeg 解码为 16 kHz、16-bit、单声道 PCM WAV；WAV 若不是该规格也会重采样转换。仅有临时文件在输出目录 `_work/`。
2. **静音检测**：ffmpeg `silencedetect` 在约 -30 dB、最短 0.3 s 下寻找低能量间歇。
3. **分块规划**：目标块长约 `--chunk-seconds`（默认 180 s）。优先选距目标 ±45 s 内、至少 0.30 s 且不太靠近上一刀/结尾的停顿中点；没有合适停顿时退回等长切分。末尾极短尾巴不单切。算法是确定性的纯函数 `plan_boundaries`，边界主要为了降低切在词语中间的概率，不提供精确句对齐。
4. **推理**：FunASR `AutoModel(model=local_dir, device=cpu, disable_update=True)`，`batch_size_s=60`、`use_itn=True`、固定中文。按需设置 PyTorch 导入兼容垫片。模型文件必须先在本地。
5. **检查点**：每完成一个块，原子更新 `<stem>.partial.json`，记录源 WAV SHA-256、模型目录、语言、分块目标、已完成 `segments`。续跑必须同时匹配源、模型、语言与分块目标；换任一参数重新开始，避免混用不同模型的块结果。最终成功后清理 partial/临时目录。
6. **导出**：写 `<stem>.json`（最终权威）、`.md`、`.txt`、`.srt`，更新 `manifest.json`。视频/音频的原文件哈希记录在 `meta.input_sha256`；FunASR 解码后的 WAV 哈希在 `meta.prepared_wav_sha256`。两者对原始 WAV 输入可能相同。

SenseVoice 输出有 `<|zh|><|NEUTRAL|>…` 富标签，脚本保存 `raw_text`，`text` 为去标签后的可读稿；`tokens` 是其原生 token 时间加上当前块偏移，属于模型近似。Paraformer 当前配置输出未加标点、块级 `start/end` 足够用于回查，但不声称句级/词级对齐。

### faster-whisper 路径

`lecture_transcriber.py transcribe` 接受音频/视频；faster-whisper 通过 PyAV 解码，不需要另行 ffmpeg。模型名为 `large-v3-turbo` / `turbo` 时，先找 `models/faster-whisper-large-v3-turbo` 离线目录，找不到才把别名交给上游下载。CPU 默认 `int8`，`beam_size=5`，VAD 开，`condition_on_previous_text` 默认关，以避免长音频重复循环（可按需开启）。

每段保留 `avg_logprob`、`compression_ratio`、`no_speech_prob`，并按阈值标 `quality_flags`。这些只是优先复核的启发式信号，不是“此段一定错”的判定。输入 JSON 是最终依据；`.md/.txt/.srt` 是渲染视图。

## 输出契约（稳定字段）

FunASR：

```json
{
  "meta": {"engine": "FunASR/Paraformer", "duration": 0.0, "rtf": 0.0, "input_sha256": "…"},
  "segments": [
    {"id": 1, "start": 0.0, "end": 180.0, "text": "去标签可读文本", "raw_text": "…", "tokens": [], "native_timestamps": []}
  ]
}
```

Whisper：

```json
{
  "meta": {"engine": "faster-whisper", "model": "…", "language": "zh", "duration": 0.0, "rtf": 0.0},
  "segments": [
    {"id": 1, "start": 0.0, "end": 2.5, "text": "…", "avg_logprob": -0.2, "compression_ratio": 1.1, "no_speech_prob": 0.0, "quality_flags": []}
  ]
}
```

输出 schema 以当前代码为准；若后续增加字段，旧字段不失去含义。耗时/RTF 随机器和并发变化，不应写入任何基准断言。

## Study bridge layer（可选，纯增量）

`scripts/study_bridge.py` 是转写之后的**可选桥接层**，不改上面的任何转写字段或脚本。它把机器证据转成可供学习/复习 Skill 使用的“底稿”：

```text
<stem>.json (segments + start/end + id)
        │ export                      （只读原 JSON）
        ▼
study/lecture-notes/<label>.md        [hh:mm:ss–hh:mm:ss] · seg N + 原文
        │ 人工/AI 读讲稿与教材 → 写要点卡
        ▼
study/claims/<label>.jsonl            claim_id/chapter/topic/importance/status/
        │ check（逐字引文 & 字段校验）    teacher_segments/quote/textbook[]/note
        │ outline
        ▼
study/outline.md                      《课堂×教材对齐大纲》
```

- `study_manifest.json`（schema `lecture-transcriber.study.v1`）记录：`label`、`title`、`source_json`（相对路径）、`source_sha256`、`origin input_sha256`、`engine`、`duration_seconds`、`segment_count`、导出的 `notes_file` / `claims_file`。`--overwrite` 只替换同一 label 的派生记录，不改源 JSON。
- 要点卡关键规则：`teacher_segments` 是原转写 `segments[].id`（整数）；`quote` 必须出现在所列 segments 的 `text` 拼接中，仅允许空白/NFKC 规范化；`textbook` 每项至少有 `file` + (`page` 或 `section`)；`status ∈ {aligned, teacher_only, textbook_only, conflict, uncertain}`。
- `check` 还检查重复 `claim_id`、未知 seg id、缺必填字段、既无录音也无教材依据的“空卡”；对 `aligned` 无教材引用、`high` 无教材定位等给 warning；`--strict` 时 warning 也失败。**引文校验只证明字符串存在于所指段落，不是识别正确性的证明。**
- `outline.md` 由 claims 确定性渲染：来源覆盖、一页速览、逐章大纲、待核对与缺口。`conflict` / `uncertain` 保留在缺口区，不静默合并。
- 内嵌下游（MIT 快照，见 `integrations/` 与 `THIRD_PARTY_NOTICES.md`）：Exam Cram Coach（题驱动/变形题/判分/错题）、Smart Notes（Obsidian 笔记/闪卡/薄弱点参考工作流）、teach-me-everything（单文件 HTML 学习书/模拟考）。详见 `references/study-workflow.md`。
- 依赖：仅 Python 标准库；无模型、无网络、无新依赖。单元测试在 `tests/test_study_bridge.py` 与 `tests/test_study_pack.py`。

## Study pack layer（可选，在 bridge 之后）

`scripts/study_pack.py` 读取同一个 study workspace（claims + lecture-notes + manifest），校验 AI 写出的题/卡并产出多种复习材料。**它不修改 claims、转写或教材原文。**

```text
study/claims/*.jsonl + lecture-notes/*.md + outline.md
study/questions.jsonl  ─┐
study/flashcards.jsonl ─┤  study_pack.py check（quote 已在 bridge 校验；这里校验字段/题型/答案/claim 引用）
study/coach-materials/ ┴─► exam   → generated/mock-exam.md, mock-exam-answers.md, mistake-log.csv
                          ► cards  → generated/flashcards.md (Obsidian SR), anki.tsv
                          ► notes  → generated/notes/_Index.md, _Progress.md, chNN.md
                          ► book   → generated/book/{book.json,topics/chNN.json,index.html}
                          ► coach  → generated/coach-course/ + exam-cram/ (coach.py setup)
```

### `questions.jsonl`（AI 拟题）

每行一个 JSON 对象：`qid`（唯一）、`chapter`（与 claim 的 chapter 一致）、`claims`（非空，引用 `lec01/C001`，也接受唯一 `C001`）、`type ∈ {mcq, multi, truefalse, numeric, short}`、`q`、`answer` 或 `model`、`why`。题型字段沿用 teach-me-everything：mcq 的 `options` + 0-based `answer` + `wrong`（每项一个错误原因或 null）；multi 的 `answer` 是索引数组；truefalse 的 `answer` 是布尔；numeric 的 `answer` 是数（可选 `tolerance`/`unit`）；short 的 `model` 是参考答案（可选 `points` 评分要点数组）。可选 `hint`、`difficulty∈{easy,medium,hard}`、`marks`、`test`、`shuffle`。

`check` 会拒绝重复 `qid`、非法答案索引、未知 claim 引用、缺解析等；缺 `why` 是 error（short 除外）。`exam` 的输出永远标注 **AI 拟题，不是往年真题**。

### `flashcards.jsonl`

每行：`card_id`（唯一）、`front`、`back`、`claims`（非空）；`chapter` 缺省时取第一条 claim 的 chapter；可选 `tags` 字符串数组。`cards` 写 `flashcards.md`（Obsidian Spaced Repetition 语法的 front / `?` / back）和 `anki.tsv`（`#separator:Tab` + HTML 字段，可直接导入 Anki）。`notes` 写 `_Index.md`、`_Progress.md`、每章 `chNN.md`，含老师原话/教材定位 callout 与 `## Flashcards` 小节。

### `book`（teach-me-everything 自动基础版）

`build_book_model` → `generated/book/book.json`（`meta/features/settings/order/sources`）与 `topics/chNN.json`（`id/title/summary/minutes/goals/blocks/quiz/flashcards/keyPoints`）。每个考点一组 `heading` + `text` block（老师原话、教材定位、桥接笔记、对齐状态）。它设置 `features.levels/examples/interactives=false`，所以是“基础版复习书”；可在 `book.json`/`topics/*.json` 上继续扩写三级讲解、例题、互动，再跑 `integrations/teach-me-everything/scripts/build.py <book-dir> -o index.html`。生成由内嵌的 MIT 引擎完成，模板/脚本在 `integrations/teach-me-everything/`。

### `coach`（Exam Cram Coach）

`study_pack.py coach --study-dir <dir> [--date YYYY-MM-DD] [--profile small|large] [--lang zh|en]`：把 `lecture-notes/*.md` 和可选 `coach-materials/` 复制到 `generated/coach-course/`，再调用内嵌 `integrations/universal-exam-cram-coach/coach.py setup <course> ...`。之后按该 skill 的循环 `next/variant/grade/mistakes/plan` 进行。`--no-setup` 只复制不初始化。再运行会保留 `exam-cram/` 里的进度。

第三方快照的固定 commit、许可见 `THIRD_PARTY_NOTICES.md`，每个集成目录另有 `UPSTREAM.md`。

## 可靠性与隐私边界

- 推理前检查 Python 版本/依赖/ffmpeg/模型文件；`check_environment.py` 不导入大型模型，仅检查 metadata 与文件清单。
- 模型权重、`.venv`、转写输出、日志、录音扩展名在 `.gitignore` 中忽略；CI 无模型也能运行单元测试。
- 不自动上传；任何联网模型下载/代理都是使用者显式行为，下载后应核对官方来源。脚本不包含遥测、凭据或第三方音频。
- 上游 Paraformer 检查点是旧式 pickle；脚本的 `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1` 仅用于兼容信任的官方权重。任意 `.pt` 都可能包含可执行 pickle，不要加载来路不明文件。
- 先做真实录音小样 A/B，再决定引擎；这是提高有效准确率的实践流程，不是对每个模型/每段音频的性能承诺。
