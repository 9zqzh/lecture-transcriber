# Lecture Transcriber

**本地优先、证据可追溯、可断点续跑的课程录音转写 Skill。**

把本地音频/视频变成带时间戳的逐字稿：音频不离开本机；原始识别稿与人工校订稿分开保存；针对中文长录音尤其考虑了 CPU 运行、静音切块、断点恢复和术语误识。项目以 [DeepSeek Harness Skill](SKILL.md) 形式提供，也可直接调用 Python 脚本。

> 公开仓库只包含源码、模板和说明，不含模型权重、虚拟环境、原始录音或个人信息。模型权重受各自上游许可约束，见 [docs/MODELS.md](docs/MODELS.md)。

## 特性

- **为中文课堂录音选主引擎**：在 Windows CPU 的真实录音上对照后，中文首选 FunASR **Paraformer-zh**；**SenseVoiceSmall** 作快速第二意见；**faster-whisper**（large-v3-turbo / large-v3）作多语言与备用。
- **长录音可恢复**：FunASR 脚本自动检测停顿、将长音频切成约 180 秒的分块，逐块写检查点；相同参数重跑可跳过已完成块。faster-whisper 脚本每 10 段刷新 JSONL 检查点，已完成文件可跳过。
- **证据不丢**：输出 JSON 保留各段起止时间、识别原文、模型/参数/时间/RTF、输入 SHA-256；不进行不可见的同音词替换。
- **隐私优先**：本地离线推理；除首次准备模型权重外无需网络；脚本不向任何云端转写 API 发送音频。
- **输入尽量宽容**：faster-whisper 用 PyAV 解码常见容器；FunASR 脚本会用 ffmpeg 自动转为 16 kHz、单声道、16-bit PCM。安装后可用 `scripts/check_environment.py` 自检。
- **可选复习桥接（Study Bridge）**：`scripts/study_bridge.py` 把转写 JSON 导出成带 `[hh:mm:ss–hh:mm:ss] · seg N` 锚点的讲稿，校验课堂要点卡的逐字引文，并渲染《课堂×教材对齐大纲》——为后续 HTML 学习书、模拟题、闪卡提供可回查的底稿。不改变转写脚本、原始稿和输出契约。

- **可选 Review Pack 工作流**：[`references/review-pack-playbook.md`](references/review-pack-playbook.md) 总结从老师原始材料到“详细大纲＋冲刺版＋背诵卡＋三套模拟卷”的多格式生成方法：来源边界、单一事实源、题库 schema、交互卷浏览器烟测、原位更新与发布红线。

## 选择一个引擎

| 场景 | 推荐 | 说明 |
|---|---|---|
| 中文长录音/课程/会议，优先语义连贯 | `scripts/funasr_transcriber.py` + `paraformer-zh` | 本次实测中文最连贯；输出为连写原文，通常无标点；需按上下文校订术语 |
| 中文快速初稿/独立第二意见 | 同上 + `sensevoice-small` | 非自回归、带标点，原生 token 级时间戳；长音频建议更小块 |
| 英文/多语言、双语或 FunASR 不可用 | `scripts/lecture_transcriber.py` + `large-v3-turbo` 或 `large-v3` | CTranslate2 CPU int8；多语言、原生分段/质量代理指标 |
| 有 NVIDIA GPU 或需要更强中文模型 | 可另行评估 FunASR 新模型、FireRedASR2S、Qwen3-ASR | 本仓库未内置它们的自动下载/推理；请按上游文档部署 |

实测记录、短片段 RTF 与限制见 [docs/VALIDATION.md](docs/VALIDATION.md)。**没有适合所有录音的“最强模型”**：请先用 30–120 秒真实片段做 A/B；TTS 合成语音仅作控制试验，不等同于真实课堂效果。

## 安装

要求 **Python 3.11**；FunASR 脚本与停顿检测需要 **ffmpeg** 在 `PATH`。推荐 CPU：

```powershell
git clone https://github.com/9zqzh/lecture-transcriber.git lecture-transcriber
Set-Location .\lecture-transcriber
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

模型权重体积较大，不随仓库分发。将官方权重放到仓库根目录的 `models/`（该目录被 `.gitignore` 忽略）；需要的目录和文件见 [docs/MODELS.md](docs/MODELS.md)。放好后运行自检：

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe .\scripts\check_environment.py
```

在 DeepSeek Harness 中使用时，把仓库放在 `$env:USERPROFILE\.dsh\skills\lecture-transcriber` 或让技能发现机制扫描到该目录的 `SKILL.md`。如已按上面在仓库内建好 `.venv`，下面的命令可直接运行。

## 快速开始

### 中文长录音：FunASR Paraformer-zh

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\.venv\Scripts\python.exe .\scripts\funasr_transcriber.py `
  ".\讲座录音.m4a" `
  --output-dir ".\out\讲座" `
  --model-dir ".\models\paraformer-zh" `
  --language zh --chunk-seconds 180
```

可在一次调用中传多个输入：`audio1.m4a audio2.m4a ...`。输出 `<stem>.json`、`.md`、`.txt`、`.srt`，以及 `manifest.json`。进度写入 `<stem>.partial.json`，中断后用**相同参数**重跑即可续跑；`--overwrite` 重新开始。

### 中文第二意见：SenseVoiceSmall

```powershell
.\.venv\Scripts\python.exe .\scripts\funasr_transcriber.py `
  ".\片段.wav" --output-dir ".\out\复核" `
  --model-dir ".\models\sensevoice-small" --chunk-seconds 90 --language zh
```

脚本自动根据本地 `config.yaml` 识别 Paraformer / SenseVoiceSmall；SenseVoice 输出的 `tokens` 为模型级近似时间戳，未人工校验。

### 多语言/英文：faster-whisper

```powershell
.\.venv\Scripts\python.exe .\scripts\lecture_transcriber.py transcribe `
  ".\lecture_en.mp3" --output-dir ".\out\en" `
  --model large-v3-turbo --model-cache ".\models" `
  --language en --beam-size 5
```

中文技术课程可追加 `--prompt-file .\references\prompt-zh-architecture.txt` 注入领域术语提示；其他课程请换成自己的术语表或省略。`--model` 可为短别名、本地 CTranslate2 模型目录或 Hugging Face 仓库名。`--help` 查看全部参数。

## 输出约定

| 文件 | 用途 |
|---|---|
| `<stem>.json` | **权威原始数据**。FunASR：`meta` + `segments[]`（`start/end/text/raw_text/tokens/native_timestamps`）；faster-whisper：`segments[]` 另含 `avg_logprob`、`compression_ratio`、`no_speech_prob`、`quality_flags`（仅启发式风险提示） |
| `<stem>.md` / `.txt` | 按时间块/段的可读原稿，不擅改文字 |
| `<stem>.srt` | 字幕；FunASR 为粗粒度块级，faster-whisper 为识别段级 |
| `manifest.json` | 批处理状态、耗时、RTF、输出路径 |
| `<stem>.partial.json` / `.segments.jsonl` | 运行中检查点；成功后清理 |

**原始转写不是校对稿。** 尤其同音术词、数字、公式、姓名必须回听或对照权威材料。人工/教材校订应另存并说明，不要把校订文本反称为机器原文。

## 转写之后：复习桥接层（可选）

只做转写时不需要它。当用户要“按教材和老师要点整理复习资料”时，用 Study Bridge 先做**《课堂×教材对齐大纲》**，再按需用 Study Pack 产出模拟题、闪卡、Obsidian 笔记和 HTML 学习书。三个下游 Skill 已作为 MIT 快照放在 `integrations/`（来源、固定 commit 与许可见 `THIRD_PARTY_NOTICES.md`）：

- [Exam Cram Coach](https://github.com/ZeKaiNie/universal-examprep-skill)：以真题/作业题带讲、只改一个条件的变形题、判分、错题本、计划、小抄；
- [Smart Notes](https://github.com/OnePathToFreedom/smart-notes-skill)：把 transcript 持续沉淀为 Obsidian 笔记 + `_Index/_Progress` + 闪卡/薄弱点；
- [teach-me-everything](https://github.com/atharva557/teach-me-everything)：单文件交互 HTML 学习书（三级讲解、分步例题、章测、闪卡、限时模拟考）。

```powershell
$skill = "$env:USERPROFILE\.dsh\skills\lecture-transcriber"
$py = "$skill\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

& $py "$skill\scripts\study_bridge.py" init "<study-dir>"
& $py "$skill\scripts\study_bridge.py" export "<转写输出>\<stem>.json" `
  --study-dir "<study-dir>" --label lec01 --title "第1讲 <主题>"
# 读完导出的 lecture-notes\lec01.md，写 claims\lec01.jsonl（模板见 templates\study\）
& $py "$skill\scripts\study_bridge.py" check --study-dir "<study-dir>"
& $py "$skill\scripts\study_bridge.py" outline --study-dir "<study-dir>"
```

产物：`study_manifest.json`、`glossary.csv`、`lecture-notes\<label>.md`、`claims\<label>.jsonl`、`outline.md`。要点卡每条含 `claim_id / chapter / topic / importance / status / teacher_segments / quote / textbook / note`；`quote` 必须逐字来自所列转写段，教材定位必须给真实 `file + page/section`，对不上就标 `teacher_only` / `conflict` / `uncertain`，不硬凑。完整步骤、schema 与质量门禁见 [`references/study-workflow.md`](references/study-workflow.md)。

### Study Pack：模拟题、闪卡、Obsidian 笔记与 HTML 学习书

在 `outline.md` 通过后，由 AI 按 `references/study-workflow.md` 写出 `questions.jsonl`（模拟题：题型、答案、解析、对应 claim）与 `flashcards.jsonl`（正面/背面/对应 claim），然后：

```powershell
& $py "$skill\scripts\study_pack.py" check --study-dir "<study-dir>"
& $py "$skill\scripts\study_pack.py" exam  --study-dir "<study-dir>"   # mock-exam.md + answers + mistake-log.csv
& $py "$skill\scripts\study_pack.py" cards --study-dir "<study-dir>"   # flashcards.md (Obsidian SR) + anki.tsv
& $py "$skill\scripts\study_pack.py" notes --study-dir "<study-dir>"   # Obsidian 骨架 _Index/_Progress/chNN.md
& $py "$skill\scripts\study_pack.py" book  --study-dir "<study-dir>"   # generated/book/index.html 单文件复习书
& $py "$skill\scripts\study_pack.py" coach --study-dir "<study-dir>" --date 2027-01-15
```

- `exam`：**AI 拟题，不是真题**；答案卷含解析、评分要点、对应要点卡与错题复盘表。
- `book`：`build_book_model` 把 claims/questions/flashcards 转成 teach-me-everything JSON 再构建“基础版”自动复习书（考点 + 引文 + 题 + 闪卡 + 限时测试）；要更丰富的三级讲解/例题，扩写 `generated/book/book.json`、`topics/*.json` 后重跑内嵌 `build.py`。
- `coach`：把 `lecture-notes/*.md` 和可选 `coach-materials/`（教材、PPT、往年题等）放进 `generated/coach-course/`，调用内嵌 Exam Cram Coach 的 `coach.py setup`。

完整可打开、可重跑的端到端示例（虚构课程）见 [`examples/study-demo/README.md`](examples/study-demo/README.md)。

另有一套真实课程规模的期末复习资料示例：[`examples/xigai-review/00_使用说明.md`](examples/xigai-review/00_使用说明.md)（详细版大纲、考前记背版、61 张背诵卡、三套交互模拟卷与 Word 版）。

这套复习包的通用方法论单独整理为 [`references/review-pack-playbook.md`](references/review-pack-playbook.md)：从用户确认、来源优先级、单一事实源和题库 schema，到构建器、浏览器烟测、原位更新与公开仓库隐私边界。

## 测试与自检

离线单元测试只用标准库，不需要安装模型：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖静音边界选择、WAV 规格判断、别名离线模型解析、时间戳/渲染、环境诊断。真实端到端烟测需先按 [docs/MODELS.md](docs/MODELS.md) 下载模型。

## 仓库结构

```text
.
├── SKILL.md                    # Agent Skill 使用规范（DSH/兼容 Agent Skills）
├── README.md
├── LICENSE                     # 本仓库原创代码/文档 MIT
├── requirements.txt
├── references/
│   ├── prompt-zh-architecture.txt
│   ├── study-workflow.md        # 可选复习桥接：要点卡 schema、校验、下游交接
│   └── review-pack-playbook.md  # Review Pack：多格式期末复习包方法论与门禁
├── templates/
│   └── study/                  # claim-cards.example.jsonl、glossary.example.csv
├── scripts/
│   ├── funasr_transcriber.py   # FunASR：长音频、切块、续跑、本地推理
│   ├── lecture_transcriber.py  # faster-whisper：多语言、时间戳、质量标记
│   ├── study_bridge.py         # study bridge：export / check / outline（纯标准库）
│   ├── study_pack.py           # pack: check / exam / cards / notes / book / coach
│   └── check_environment.py    # 环境/模型文件自检
├── integrations/               # MIT 快照：teach-me-everything、universal-exam-cram-coach、smart-notes
├── THIRD_PARTY_NOTICES.md      # 内嵌项目来源、固定 commit、许可与用途
├── tests/                      # 离线 unittest
├── docs/
│   ├── VALIDATION.md           # 脱敏实测、限制与选型
│   ├── MODELS.md               # 权重来源、目录、许可提示
│   └── ARCHITECTURE.md         # 设计、输出契约、扩展方式
└── .github/workflows/tests.yml
```

## 设计边界与安全

- **仅本地推理**：运行时会将音频/中间 WAV 写到输出目录的 `_work/`（成功后清理）；请自行管理转写稿的隐私与访问权限。不要在 Issue 上传真实课堂录音、姓名、未公开内容或凭据。
- **权重来源**：只加载你信任的来源。Paraformer 上游检查点为旧式 PyTorch pickle；脚本为兼容设置 `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`，**不要对来路不明的 `.pt/.bin` 文件启用**。
- **依赖版本**：新版 PyTorch 可能缺少 FunASR 旧模型导入所需的 `torch.jit.script` 顶层属性；脚本已加兼容垫片。只支持本地推理、CPU 默认路径和可选 CUDA；并非在线实时转写服务。
- **质量限制**：RTF、相对引擎表现取决于语言、口音、噪声、并发负载和硬件；仓库不承诺逐字准确率或提分效果。

## 许可与致谢

本仓库原创代码与文档采用 [MIT License](LICENSE)。上游模型/库的许可、引用与归属以各自官方仓库为准：FunASR、SenseVoice、faster-whisper/Whisper、CTranslate2。感谢这些开源项目让本地 CPU 转写成为可能。

本仓库与上述项目方、教材出版社无隶属关系；“计算机系统结构”提示模板仅为使用示例，不包含受版权保护的教材正文。
