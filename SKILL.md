---
name: lecture-transcriber
description: |
  Local, evidence-preserving lecture and meeting transcription. Use when the user supplies audio/video of a class, lecture, talk, interview or meeting and wants a reusable transcription workflow, timestamped transcripts, subtitles, or a faithful source for study notes/minutes. For Chinese on CPU the empirically preferred engine is FunASR Paraformer (offline, fast); faster-whisper is included for multilingual or fallback transcription, and SenseVoiceSmall for a fast second opinion. Transcripts remain raw; terminology is verified separately against audio/textbook. An optional study bridge turns completed transcripts into time-anchored notes, validates classroom claim cards against cited segments, and renders a classroom×textbook alignment outline for HTML study books, mock exams and flashcards. For multi-format final-exam packages built from teacher-provided transcripts, PPTs, textbooks and mock papers, use the optional Review Pack playbook.
  Triggers: "录音转文字" / "课程录音转写" / "讲座逐字稿" / "transcribe this lecture" / "lecture-transcriber" / "课堂×教材对齐大纲" / "转成复习资料" / "study bridge" / "期末复习全套" / "期末复习包" / "Review Pack".
---

# Lecture Transcriber · 可复用课程录音转写

把本地音视频转成带时间戳、可核查的原始逐字稿。音频不离开本机；只有缺模型时首次下载权重才联网。**默认交付原始转写，不偷偷改写识别文本**——术语订正、概括和教材核对应另存并保留原稿。

公开源码仓库：<https://github.com/9zqzh/lecture-transcriber>。在 DSH 中建议安装到 `$env:USERPROFILE\.dsh\skills\lecture-transcriber`；`.venv` 与 `models` 是本机运行时资产，已由 `.gitignore` 排除。本机已配置好 Python 3.11 环境和三个引擎的权重，可直接离线调用；克隆仓库不会获得数 GB 的权重。

## 推荐命令（Windows PowerShell）

```powershell
$skill = "$env:USERPROFILE\.dsh\skills\lecture-transcriber"
$py = "$skill\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

# 中文长录音首选：FunASR Paraformer，静音感知分块、支持断点续跑、无需 CUDA/PyTorch GPU
& $py "$skill\scripts\funasr_transcriber.py" "<录音1.m4a>" "<录音2.m4a>" `
  --output-dir "<输出目录>" `
  --model-dir "$skill\models\paraformer-zh" `
  --language zh --chunk-seconds 180

# 中文第二意见（更快，自带标点与情绪/事件标签）：SenseVoiceSmall
& $py "$skill\scripts\funasr_transcriber.py" "<clip.wav>" `
  --output-dir "<输出目录>" `
  --model-dir "$skill\models\sensevoice-small" --chunk-seconds 90

# 其他语言、双语或中文备选：faster-whisper（CTranslate2，CPU int8）
& "$skill\.venv\Scripts\python.exe" "$skill\scripts\lecture_transcriber.py" transcribe "<audio>" `
  --output-dir "<输出目录>" --model large-v3-turbo --model-cache "$skill\models" `
  --language zh --prompt-file "$skill\references\prompt-zh-architecture.txt"
```

- `funasr_transcriber.py` 自动判断本地模型是 Paraformer 还是 SenseVoiceSmall。两者都可用 `--overwrite`；长录音默认每 180 秒左右在低能量停顿处切块，逐块写 `<stem>.partial.json`，中断后带相同参数重跑可跳过已完成块。
- SenseVoiceSmall 返回原生 token 级时间戳（JSON 的 `tokens`）；Paraformer 当前调用不带标点与词级时间戳，保留块级起止时间和原始文本（可能连写），需要标点时可另接 FunASR 标点模型或人工整理，不要改变原意后仍称原始转写。
- faster-whisper 支持 m4a/mp3/wav/mp4 等，PyAV 解码；`--model large-v3` 更重、`large-v3-turbo` 更快。FunASR 脚本用 ffmpeg 解码/停顿检测，非 WAV 输入需要 ffmpeg 在 PATH；脚本会自动检查 WAV，非 16 kHz/单声道/16-bit PCM 的 WAV（以及所有压缩音频）统一转成 16 kHz 单声道 PCM。
- `references/prompt-zh-architecture.txt` 只用于计算机系统结构课程的 faster-whisper 提示词，别课程替换或省略。

## 选型：按本机实测，而非只看榜单

本机 Windows / Intel Core Ultra 5 125H / 32 GB / 无 NVIDIA CUDA。候选及官方说明见 [`docs/VALIDATION.md`](docs/VALIDATION.md)。本次真实复习课录音上的观察：

| 引擎（开源模型） | 实际观察 | 定位 |
|---|---|---|
| **FunASR Paraformer-zh**（220M，SeACo/Paraformer 家族） | 中文课堂口音/噪声下语义最连贯；CPU 30 s 片约 RTF 0.15、180 s 片约 0.2–0.3（受机器负载影响） | **中文首选**；无标点、仍会把 CISC/数据相关等误成同音词，必须校对 |
| **FunASR SenseVoiceSmall** | 非自回归，带标点；30 s 片 RTF 约 0.22–0.30；本次录音语义连贯性逊于 Paraformer，但可作独立第二意见 | 中文快速初稿/第二意见；不把原生输出直接当权威 |
| **faster-whisper large-v3-turbo（CT2 int8）** | TTS 对照正确；本次真实录音即使无提示也较不连贯、RTF 更高（CPU 约 >1 量级）；并非模型损坏，是口音/噪声/解码器权衡不适合作为本录音首选 | 多语言/其他录音、无 FunASR 时的备选 |
| FireRedASR2S、Qwen3-ASR | 官方自报成绩/功能很强；本机未选作首装，前者 Windows 未测试、后者更依赖 CUDA/vLLM | 有 GPU 或精度优先时再评估 |

> 原则：基准是别人的平均，**用 30–120 秒真实片段做 A/B，然后才为全程选引擎**。录音可能有重口音、远场、底噪、口头语；任何模型都会错专业词，尤其 CISC/RISC、相联、堆栈、定向、记分牌、Tomasulo、超流水线等。原始转写用于定位，写复习资料要对照教材校正概念，不把错字当老师原话。

## 输入前检查

1. 确认文件路径、大小、时长：`ffprobe -v error -show_entries format=duration,bit_rate:stream=codec_name,sample_rate,channels -of default=nw=1 "<file>"`。
2. 多段录音先转写开头/中段/结尾，确认是连续两段、重叠还是同一堂课的重复录屏。**文件名时间不等于内容顺序**；若重叠，按内容去重后再统计覆盖范围。
3. 本机没有 NVIDIA GPU 时不要假装 `device=cuda` 可用。CPU 长任务放后台并看 RTF；首次模型加载、下载时间不应计入 RTF 估算。

## 质量复核（转写之后、总结之前）

1. **完整性**：核对 `meta.duration`、`segments[-1].end`；缺尾先查提前退出/异常，不要把半成品当完整稿。Paraformer/SenseVoice 分块结果看 `segments` 是否覆盖全部时长。
2. **危险段**：faster-whisper 的 `quality_flags` 非空、低 `avg_logprob`、高 `compression_ratio`、高 `no_speech_prob` 要优先复核——只是风险提示，不是判错。FunASR 的置信代理少，应看语义连贯、重复、常识矛盾和专业术语。
3. **术语校订**：保留原稿，另建校对版。按上下文只改高置信误识：例如“透传/透传统”可能是“透明/透明性”，“水星/属性/实性”可能是“属性/概念性结构”，“堆站/计存器”可能是“堆栈/寄存器”。**不要全篇机械同音替换**；不确定的回听片段或查教材。
4. **数字/公式**：ASR 对“m 分之一、k 分之一、n 减一、2 的 n 次方、CPI、MIPS、加速比”等不可靠；结合上下文和教材重写公式，不把口语识别串直接当公式。
5. **第二意见**：关键段落切 20–120 秒用另一引擎/更大模型复跑；不一致处回听或对照教材。TTS 合成语音可作控制试验：若 TTS 可准确转写而真实录音不行，问题在录音条件/口音/领域词，不是机器完全坏了。
6. **来源边界**：总结先分“老师明确强调（附时间段）”“教材补充核对”“推断的备考建议”。课堂未讲的内容不伪装成老师原话；原始稿中的识别错误也不应悄然当引语。

## 转写之后：复习桥接层（可选，Study Bridge）

只有用户明确要复习资料 / 提纲 / HTML 学习书 / 模拟题 / 闪卡时才进入；纯转写任务不做这一步。详细规则、要点卡 schema 和质量门禁见 [`references/study-workflow.md`](references/study-workflow.md)。

```powershell
$skill = "$env:USERPROFILE\.dsh\skills\lecture-transcriber"
$py = "$skill\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

& $py "$skill\scripts\study_bridge.py" init "<study-dir>"
& $py "$skill\scripts\study_bridge.py" export "<out>\<stem>.json" `
  --study-dir "<study-dir>" --label lec01 --title "第1讲 <主题>"
# 写完 study\claims\lec01.jsonl（每行一张课堂要点卡）后：
& $py "$skill\scripts\study_bridge.py" check --study-dir "<study-dir>"
& $py "$skill\scripts\study_bridge.py" outline --study-dir "<study-dir>"
```

- `export` 只读 `<stem>.json`，另写 `lecture-notes/<label>.md`（每段带 `[hh:mm:ss–hh:mm:ss] · seg N` 锚点）；**不改原始转写**。
- `claims/<label>.jsonl`：一条要点 = 一个考点，字段 `claim_id/chapter/topic/importance/status/teacher_segments/quote/textbook/note`。`quote` 必须逐字来自所列 segments（不改错字、不加省略号）；`textbook` 用实际看过的 `file + page/section`，没定位就把 `status` 写 `teacher_only` 并留空数组。示例见 `templates/study/`。
- `check` 有 error 非零退出（quote 不在所列段、seg id 不存在、重复 claim_id 等）；`outline` 有 error 拒绝渲染。`--strict` 时警告也失败。`outline.md` 含来源覆盖、一页速览、逐章大纲、待核对与缺口；要改内容就改 claims 再重跑，不要手改 outline。
- 三类来源分开：老师录音（label + 时间 + seg）、教材（文件 + 页/节）、AI 桥接解释（`note`）。`conflict` / `uncertain` 如实保留，不编“老师原话”，不编页码。
- 三件套已作为 **MIT 快照**放在 `integrations/`（来源与许可见 `THIRD_PARTY_NOTICES.md`）：`universal-exam-cram-coach/`（Exam Cram Coach：题驱动/变形题/判分/错题）、`smart-notes/`（Obsidian 笔记/薄弱点/闪卡）、`teach-me-everything/`（单文件 HTML 学习书/章测/模拟考）。`study_pack.py` 是它们与要点卡之间的适配层。

`outline.md` 通过后，由 AI 按 `references/study-workflow.md` 写 `questions.jsonl`（模拟题：`qid/chapter/claims/type/q/...`）与 `flashcards.jsonl`（`card_id/chapter/claims/front/back`），然后：

```powershell
& $py "$skill\scripts\study_pack.py" check --study-dir "<study-dir>"
& $py "$skill\scripts\study_pack.py" exam  --study-dir "<study-dir>"   # mock-exam.md + answers + mistake-log.csv
& $py "$skill\scripts\study_pack.py" cards --study-dir "<study-dir>"   # flashcards.md (Obsidian SR) + anki.tsv
& $py "$skill\scripts\study_pack.py" notes --study-dir "<study-dir>"   # Obsidian 骨架 _Index/_Progress/chNN.md
& $py "$skill\scripts\study_pack.py" book  --study-dir "<study-dir>"   # generated/book/index.html 单文件复习书
& $py "$skill\scripts\study_pack.py" coach --study-dir "<study-dir>" --date 2027-01-15
```

- `exam` 是 **AI 拟题，不是真题**；答案卷含解析、评分要点、对应要点卡和错题复盘表。
- `book` 把 claims/questions/flashcards 转成 teach-me-everything JSON 并构建“基础版”自动复习书（考点 + 引文 + 题 + 闪卡 + 限时测试）；要更丰富的三级讲解/例题，扩写 `generated/book/book.json` 与 `topics/*.json` 后用内嵌 `build.py` 重建。
- `coach` 把 `lecture-notes/*.md` 与可选 `coach-materials/`（教材、PPT、往年题）复制到 `generated/coach-course/` 并运行内嵌 Exam Cram Coach 的 `coach.py setup`。
- 所有下游产出都是可选、可追溯的派生材料；`check` 有 error 时先修 `questions.jsonl` / `flashcards.jsonl` / claims。

## 完整期末复习包（Review Pack，可选）

当用户不是只要提纲，而是要给定期末考试交付**详细版大纲＋考前冲刺版＋背诵卡＋三套模拟卷**（Markdown、Word、交互 HTML），且材料可能是课堂转写、课程 PPT、教材、老师样卷或上机源码时，按 [`references/review-pack-playbook.md`](references/review-pack-playbook.md) 执行。它适用于“同款全套”“在原基础优化、不要新建文件”和后续补发 PPT/教材的更新，不要求先经过录音转写。

- **先确认再写**：① 交付范围/格式；② 用户确认的题型、题量与分值（旧录音可能和新通知冲突）；③ 原始资料边界（是否允许旧复习稿/旧全量讲义）。把确认写进《使用说明》。
- **证据优先**：以最新老师通知 > 较早录音 > 课程 PPT/教材的顺序处理冲突；逐章标重点/了解/跳过。PPT 的课堂复习题、图和例题是“问法像不像”的最好样本；新给教材先做 SHA 去重和目录核对。不要把旧生成稿误当原始来源，也不要编“老师说”。
- **单一事实源**：手写 `outline.md`、`concise.md`、`cards.json`、`examN.json`，用确定性构建器生成 Word/Markdown/HTML；不要手改多份成品。每个客观题都带答案和解析；三套卷各自一题一分加总为 100，并注明 **AI 拟题、不是真题**。
- **质量门禁**：用脚本验 JSON、题量/空数/分值、选项下标、accept 答案、代码占位符；核对计算例；用浏览器烟测交互卷的自动判分、自评、计时和总题数（易漏主观题）。更新既有资料时保留文件名与文件数，重建并覆盖原交付目录。
- **发布边界**：转写原文、教材页、老师样卷、个人笔记/成品留在本机；公开仓库只收方法、抽象 schema、构建代码与已获准的示例（如 `examples/xigai-review/`）。

## 输出约定

**Paraformer/SenseVoice (`funasr_transcriber.py`)**
- `<stem>.json`：`meta`（引擎、模型目录、时长、输入 SHA-256、参数、RTF）与 `segments[]`（`id/start/end/text/raw_text/tokens/native_timestamps`）；`tokens` 为 SenseVoice token 级相对整段录音的毫秒时间，未经人工校验。
- `<stem>.md` / `.txt` / `.srt`：按块可读稿；SRT 是块级粗字幕，不是精对齐字幕。
- `manifest.json`：文件级运行记录；`_work/` 为临时 16 kHz WAV/分块，成功后清理。
- 断点：`<stem>.partial.json` 记录已完成块；同参数重跑可续。更换模型/分块参数会重跑。

**faster-whisper (`lecture_transcriber.py`)**
- `<stem>.json` 为权威原始数据：逐 Whisper 段 `start/end/text/avg_logprob/compression_ratio/no_speech_prob/quality_flags`；另有 `.md/.txt/.srt`、`manifest.json`。同名完成文件默认跳过，`--overwrite` 覆盖；转写中 `<stem>.segments.jsonl` 为检查点，成功后移除。

## 环境重建与排错

- 本机直接可用；迁移到其他 Windows/Linux 机器时，Python 3.11：`python -m venv .venv`，先装 `torch torchaudio`（CPU 版即可），再 `pip install -r requirements.txt`；ffmpeg 在 PATH。安装后运行 `python scripts/check_environment.py` 检查引擎、ffmpeg 与模型文件。`funasr==1.4.29` 在较新 PyTorch 上模块自动注册可能失败，脚本已为 `torch.jit.script/script_method` 加兼容垫片；加载官方 Paraformer 的旧 pickle 权重设置了 `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`，**只对可信来源权重复用该设置**。
- 模型清单：`models/paraformer-zh` 需 `model.pt`、`config.yaml`、`configuration.json`、`tokens.json`、`seg_dict`、`am.mvn`；`models/sensevoice-small` 需 `model.pt`、`config.yaml`、`configuration.json`、`am.mvn`、`tokens.json`、`chn_jpn_yue_eng_ko_spectok.bpe.model`；faster-whisper 目录需 `model.bin`、`config.json`、`preprocessor_config.json`、`tokenizer.json`、`vocabulary.json`。模型权重受各自模型卡/许可约束，不随技能压缩包分发。
- 中文乱码：设 `$env:PYTHONIOENCODING="utf-8"`；脚本也会重配置输出。FunASR 进度条含 ANSI/回车，查看日志时剥离控制字符。
- 重复句子/幻觉：优先切出可疑 20–120 秒复跑；faster-whisper 保持默认关闭上下文条件并可关 VAD 对比；SenseVoice/Paraformer 对比两种结果。保留原稿，别静默删除或改写。
- 下载中断：使用可断点续传的单连接下载，别并发开大量连接绕过限速；下载后核对字节数，能取得官方摘要时再核对哈希。镜像/代理仅用于获取官方权重，不改内容。

## 验证案例（脱敏）

本技能来自 2026-12-17 的一次真实课程录音整理：两段录音发现约 369 秒重叠，去重后有效内容约 69 分钟；在 Windows CPU 上对照三个开源引擎后，以 FunASR Paraformer-zh 为首选逐字稿来源、SenseVoiceSmall 为第二意见、faster-whisper turbo 为对照。评测所用原始录音、个人转写稿、本地路径和复习文档属于私有工作资料，**不随公开仓库分发**；可公开的工具对比、耗时口径和限制见 [`docs/VALIDATION.md`](docs/VALIDATION.md)。模型来源及本地目录约定见 [`docs/MODELS.md`](docs/MODELS.md)。
