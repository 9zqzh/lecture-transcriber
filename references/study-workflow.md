# 从转写到复习：Study Bridge 工作流

这是 `SKILL.md` 的**可选下游流程**。只做转写时不需要读它；当用户已经（或刚刚）完成转写，并明确要“复习资料 / 课堂×教材对齐大纲 / 考前提纲 / HTML 学习书 / 模拟题 / 闪卡”时，再进入这一层。

核心分工：

- **`lecture-transcriber`**：本地转写、时间戳、原始稿、证据边界。**不把原始转写改成总结。**
- **Study Bridge（本仓库的 `scripts/study_bridge.py` + 模板）**：导出带时间锚点的讲稿 → 校验“课堂要点卡”的引文 → 渲染《课堂×教材对齐大纲》。
- **三个外部学习/复习 Skill（不随本仓库分发，需要时另行安装）**：
  - [Exam Cram Coach](https://github.com/ZeKaiNie/universal-examprep-skill)：以题带讲、变形题、判分、错题本、计划、小抄（MIT）。
  - [Smart Notes](https://github.com/OnePathToFreedom/smart-notes-skill)：把 transcript 沉淀成 Obsidian 笔记 + `_Index/_Progress` + 闪卡/薄弱点（MIT）。
  - [teach-me-everything](https://github.com/atharva557/teach-me-everything)：把大纲变成单文件交互 HTML 学习书（三级讲解、例题、章测、闪卡、限时模拟考）（MIT）。

> 本工作流只负责“**把老师的要点可靠地抽出来、和教材对上、并让下游材料能回到证据**”。它不代替教材阅读，也不保证 ASR 识别正确。引文校验只证明“这段文字出现在所列转写段里”，**不证明识别无误**。

## 0. 先画三条红线

1. **原始稿不动。** `<stem>.json` 和 `study_bridge.py export` 生成的 `lecture-notes/*.md` 是机器原文；校订另存（例如 `study/proofread/<label>.md`），不要覆盖原文。
2. **引文逐字。** 要点卡的 `quote` 必须逐字来自它列出的 `teacher_segments`；不改错字、不加标点、不拼省略号。ASR 把“堆栈”识别成“堆站”时，`quote` 保留“堆站”，正确写法写在 `note` / `glossary.csv`。
3. **来源分开。** 老师录音（label + 时间段 + seg）、教材（文件名 + 页码/章节）、AI 的桥接解释/建议，三者分开写。不把 AI 推断写成“老师原话”，不编页码，不编题。

老师录音未必讲得和教材一致。`conflict` / `uncertain` 是合法结论，不要为了“看起来完整”强行对齐。

## 1. 目录约定

```text
<study-dir>/
  study_manifest.json          # init/export 维护；course 元数据可填
  glossary.csv                 # 术语校订表（可选，建议维护）
  lecture-notes/
    lec01.md                   # export 生成：按时间锚点 + seg id 的原文
    lec02.md
  claims/
    lec01.jsonl                # 你写的课堂要点卡（本流程的核心中间产物）
    lec02.jsonl
  outline.md                   # outline 生成：《课堂×教材对齐大纲》
  proofread/                   # 可选：校订稿另存
```

`<label>` 用短 ASCII 名（推荐 `lec01`, `lec02`…，按讲课顺序），不要含路径分隔符。

## 2. 命令速查（Windows PowerShell）

```powershell
$skill = "$env:USERPROFILE\.dsh\skills\lecture-transcriber"
$py = "$skill\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

# 第一次：建目录和 study_manifest.json
& $py "$skill\scripts\study_bridge.py" init "<study-dir>"

# 每一讲：把权威转写 JSON 导成带 [hh:mm:ss–hh:mm:ss] + seg N 的讲稿
& $py "$skill\scripts\study_bridge.py" export "<转写输出>\recording-1412.json" `
  --study-dir "<study-dir>" --label lec01 --title "第1讲 <主题>"

# 写完 claims/lec01.jsonl 之后：校验（有错会非零退出）
& $py "$skill\scripts\study_bridge.py" check --study-dir "<study-dir>"

# 校验通过后：渲染课堂×教材对齐大纲
& $py "$skill\scripts\study_bridge.py" outline --study-dir "<study-dir>"
```

- 重新导出同名 label 需要 `--overwrite`；会更新该讲记录，但不会碰原始 `<stem>.json`。
- `check` 的退出码：`0` 通过；`1` 有错误；`2` 工作区/参数问题（例如缺 manifest）。`--strict` 时警告也算失败。`--label lec01` 可只看一讲。
- `outline` 默认写 `<study-dir>\outline.md`（可 `--out <file>`）；有 error 时拒绝渲染。
- 所有路径用引号包住，避免中文/空格路径出错。输出读不懂先看 `check` 的 `ERROR:` / `WARN:` 行。

## 3. 分步操作

### 3.1 初始化 + 导语

1. 运行 `init`。`study_manifest.json` 的 `course` 可补：`name`、`exam_date`、`scope`、`textbook`（数组）。这只是一个提醒，不参与校验。
2. 对**每一段已经复核过的转写** `export` 一次，label 按讲课顺序给（`lec01` 最早）。一个 transcript 对应一个 label；不要拿半成品或 `.partial.json` 导出。
3. 打开 `lecture-notes/lec01.md` 看一遍：每段标题形如 `### [00:00:00–00:03:00] · seg 1`，后面是原文。`seg N` 就是 `teacher_segments` 要填的 id。
4. 如果有重叠录音/多引擎对照稿：先按主流程去重、选定“主稿”再导出；不同引擎稿不要混成同一 label 的 segments。

### 3.2 校订另存 + 术语表（可选但推荐）

- 需要改标点/同音字时，复制一份到 `proofread/lec01.md` 再改；不要改 `lecture-notes/` 的导出文件和原始 JSON。
- `glossary.csv` 列：`asr_form,corrected_form,evidence,confidence,notes`。示例在 `templates/study/glossary.example.csv`。
- 只改高置信、有上下文/教材依据的词；不确定就标 `confidence=low` 并写“待回听”。**不要全篇机械替换。**
- 要点卡 `quote` 必须来自原始 `lecture-notes`（保留 ASR 原形），`note` 里写“识别作 X，教材标准写法 Y”。

### 3.3 写课堂要点卡 `claims/<label>.jsonl`

每行一个 JSON 对象（JSONL，UTF-8，不要 Markdown 代码围栏，不要尾逗号）。示例见 `templates/study/claim-cards.example.jsonl`。字段：

| 字段 | 必填 | 说明 |
|---|---|---|
| `claim_id` | 是 | 本讲内唯一，`C001`、`C002`… |
| `chapter` | 是 | 教材章标题（如 `第3章 存储系统`）；同一章写法一致，`outline` 按它分组 |
| `topic` | 是 | 一个短考点名 |
| `importance` | 是 | `high` / `medium` / `low`。`high`：老师明确说必考/重点/反复强调，或在考试范围；`medium`：正常讲授的考点；`low`：背景性补充。没有依据别乱标 high |
| `status` | 是 | `aligned` 老师讲了且教材有依据；`teacher_only` 只有录音；`textbook_only` 只有教材（老师未讲）；`conflict` 两处说法不一致；`uncertain` 识别/含义待核对 |
| `teacher_segments` | 是 | 整数 seg id 列表，如 `[7,8]`；没有录音依据用 `[]`。可以跨连续多段 |
| `quote` | 有 segments 时必填 | 从所列 segments 的 `text` 中**逐字**摘出的连续短句；允许只差空白/NFKC 规范化。不能改错字、不能加省略号。没有 segments 时留空或不写 |
| `textbook` | 是 | 数组（可为空）。每项 `{ "file": "教材.pdf", "page": 87, "section": "3.4.2", "quote": "教材原句" }`；`file` 必填，`page` 或 `section` 至少一个；`quote` 可省。**页码要真的打开 PDF 看到** |
| `note` | 否 | 桥接解释、标准术语写法、待核对点、为什么这样判 status |

写作要点：

- 一条 = 一个可考要点，不要整段复述；一章通常多条，但**质量 > 条数**。
- 只从转写与教材能支持的内容出卡。AI 的建议（“建议重点练这个”）写入 `note`，别伪装成老师原话。
- `aligned` 需要录音 + 教材两侧都有；只听到老师说、教材没写 → `teacher_only`；教材有、录音没提但属于同一考点且教材明确 → `textbook_only`。
- 老师说的和教材不同 → `status: "conflict"`，`note` 写两边差异，不要把冲突抹平。
- 同音词/数字/公式听不准 → `status: "uncertain"`，`note` 写“待回听/核对”。不要把不确定的识别串当结论。
- 老师点名的“必考/重点/会考/记得”才适合 `importance: high`；别凭标题升格。

### 3.4 硬门禁：`check`

运行 `check --study-dir "<study-dir>"`，直到 `errors=0`。会抓的错包括：

- 非法 JSON、缺必填字段、非枚举的 `status/importance`；
- `claim_id` 重复；
- `teacher_segments` 里有不存在的 seg id；
- `quote` 不是所列 segments 的逐字子串（只允许空白/NFKC 规范化）；
- 既没有 teacher segment 也没有教材定位的“空卡”。

常见 `WARN`（不失败，但交付前逐条看）：`aligned` 却没有教材引用；`high` 却没有教材定位；`textbook_only` 却列了 teacher_segments；`teacher_only` 却给了教材引用。交付前建议再跑 `--strict`。

### 3.5 渲染《课堂×教材对齐大纲》

运行 `outline --study-dir "<study-dir>"`，得到 `outline.md`：

1. **来源覆盖**：每讲标题、要点数、引文校验通过数、各 status 计数；
2. **一页速览**：表格（讲次/编号/章节/考点/重要度/时间锚点/教材定位/状态）；
3. **逐章大纲**：每条考点列出老师原话 + 时间锚点 + seg、教材定位、状态、备注；
4. **待核对与缺口**：conflict / uncertain、teacher_only / textbook_only、高重要度却缺教材定位的条目。

**改内容改 claims JSONL，然后重跑 outline**；不要手改 outline.md（会被覆盖）。

交付前自问：所有 `high` 是否都有教材定位或明确 `note` 说明？`conflict` / `uncertain` 是否如实告诉用户？有没有把机器原文经过自己脑补后写成引号里的“老师原话”？有没有编造页码？

### 3.6 交给下游三个技能

`outline.md` 是共同底稿；根据用户要的最终形态，选择：

| 用户要 | 用（外部 skill） | 交接方式 |
|---|---|---|
| 交互式 HTML 学习书 + 章测 + 闪卡 + 限时模拟考 | [teach-me-everything](https://github.com/atharva557/teach-me-everything) | 用大纲和教材写它的 `book.json` + `topics/*.json`，引用处保留 `lec01 [00:00:00–…]` / 教材页码；`python scripts/build.py <book-dir>` 生成单文件 HTML。先读它的 `SKILL.md` 和 `references/content-schema.md` |
| 按题讲、变式题、判分、错题本、小抄 | [Exam Cram Coach](https://github.com/ZeKaiNie/universal-examprep-skill) | 建立课程资料夹：`lecture-notes/*.md`（文件名建议含 `lec01`/`第1讲` 等可被识别的章号）+ 教材/PPT/作业/往年卷/公式表；`python coach.py setup <folder> --date YYYY-MM-DD`，随后按它的 SKILL 循环 `next` / `variant` / `grade` / `mistakes` / `plan` |
| 多讲次持续沉淀 Obsidian 笔记、查漏、闪卡 | [OnePathToFreedom/smart-notes-skill](https://github.com/OnePathToFreedom/smart-notes-skill) | 把带时间锚点的讲稿/校对稿作为 transcript 输入；按它的 `_Index.md`、`_Progress.md`、每主题笔记与 flashcards 模板写；每条要点回链 `lec01 @ [hh:mm:ss]` |
| 需要“逐字引文”硬校验 / Anki 导出 | [SYuan03/Skill-Anything](https://github.com/SYuan03/Skill-Anything)（可选） | 用它的 `validate_pack.py --strict` 校验学习包 JSON 的 verbatim excerpt；可导出 Anki TSV / 单文件 HTML / SM-2 |

这些外部 Skill 的脚本、许可、安装方式以各自仓库为准（主选三个与 Skill-Anything 均为 MIT；如果复制其代码/模板，请保留版权与许可文本）。不要让外部 Skill 改写本仓库的原始转写。

## 4. 交付时怎么说

- 先给 `outline.md`（或 HTML 等成品）路径 + 一句范围说明（几讲、几章、多少条、覆盖到哪）。
- 单独列出 `待核对与缺口`（尤其是 conflict / uncertain），不要把它们埋进正文。
- 说明“要点卡的老师引文已对照原始转写逐字校验；ASR 可能仍有同音错字；教材定位来自你提供的教材版本”。
- 如果后续要生成模拟题：明确标注“AI 拟题，非往年真题”，并写明对应考点/时间锚点。

## 5. 外部技能链接（再次核对）

- Exam Cram Coach — <https://github.com/ZeKaiNie/universal-examprep-skill>
- Smart Notes — <https://github.com/OnePathToFreedom/smart-notes-skill>
- teach-me-everything — <https://github.com/atharva557/teach-me-everything>
- Skill-Anything（可选）— <https://github.com/SYuan03/Skill-Anything>
- study-skill / FSRS（可选、适合长期复习）— <https://github.com/mordor-forge/study-skill>

本工作流只使用标准库脚本；不发送录音、转写或教材文本到网络。外部 Skill 自身的网络行为以它们文档为准。
