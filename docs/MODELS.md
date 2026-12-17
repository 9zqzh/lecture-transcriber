# 模型来源、目录与许可提示

本仓库**不包含任何权重**。模型非常大，并且其权利/许可来自上游，不由本仓库的 MIT 许可证覆盖。请从上游官方空间下载，确认当前模型卡、许可和引用要求，再放到本仓库根目录的 `models/`（已忽略提交）。

## 目录清单

### `models/paraformer-zh/`（中文主引擎）

- 上游推荐来源：[FunASR Paraformer-zh（Hugging Face）](https://huggingface.co/funasr/paraformer-zh)；FunASR 的 ModelScope 别名 `paraformer-zh` 指向同系列的最新 SeACo 权重，具体以官方模型卡为准。
- 本工作验证的本地包约 880 MB，需要：
  `model.pt`、`config.yaml`、`configuration.json`、`tokens.json`、`seg_dict`、`am.mvn`。
- 说明：Hugging Face 仓库是传统 FunASR 检查点，不是所有旧版/新版 FunASR 都能免适配加载；本脚本已在 `funasr==1.4.29 + torch==2.16.0+cpu` 上实测并含兼容垫片。推理参数 `--model-dir` 指向该目录。

### `models/sensevoice-small/`（中文第二意见）

- 上游来源：[FunAudioLLM SenseVoiceSmall](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)；也可从 ModelScope `iic/SenseVoiceSmall` 获取（文件命名可能相同）。
- 本工作验证的权重约 936 MB，需要：
  `model.pt`、`config.yaml`、`configuration.json`、`am.mvn`、`tokens.json`、`chn_jpn_yue_eng_ko_spectok.bpe.model`。
- 非自回归、带标点与情感/事件标签；脚本只用 ASR 文本，原生 token 级时间为近似。权重许可查看上游模型卡，不随本仓库分发。

### `models/faster-whisper-large-v3-turbo/`（多语言/备用）

- 上游来源：[mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo)，为 OpenAI `whisper-large-v3-turbo` 的 CTranslate2 转换；faster-whisper 官方将 `large-v3-turbo`/`turbo` 别名映射到该仓库。
- 本工作验证的权重约 1.62 GB，需要：
  `model.bin`、`config.json`、`preprocessor_config.json`、`tokenizer.json`、`vocabulary.json`。
- `lecture_transcriber.py` 会自动把 `large-v3-turbo`/`turbo` 映射到该目录以离线加载；也接受任意本地 CT2 目录或上游 Hugging Face repo id。权重/转换制作者的许可请查模型卡，不随本仓库分发。

## 获取建议

1. 以各项目官方 GitHub / Hugging Face / ModelScope 页面上的最新下载说明为准；本仓库不镜像模型权重。
2. 用可信来源下载完整文件树，不要只抓 `model.pt` 而漏 `tokens.json` 等；缺失会在加载时报错或触发网络下载。
3. 下载后核对模型卡给出的哈希/大小。不要加载来源不明或二次打包时被替换的 `.pt/.bin`。
4. 模型目录只放在本地 `models/`，已经被 `.gitignore` 排除。用 `scripts/check_environment.py` 查看目录/必需文件是否齐全；它只能验证文件名存在，不能代替哈希/来源核验。
5. 若想节省磁盘，可按需只保留主引擎；`check_environment.py` 的最终 `ready_funasr_paraformer` 只要求 Paraformer 路径，另两个引擎显示为可选能力。

## 许可边界

- **本仓库原创内容**：MIT（见根目录 `LICENSE`）。
- **上游软件/模型**：FunASR、SenseVoice/SenseVoiceSmall、faster-whisper、OpenAI Whisper、CTranslate2 及各权重集合有各自许可和署名要求；本仓库不替代、不修改这些许可。公开模型不等同于可无条件商用；如需商用，请自行核对上游最新条款。
- **示例提示词**：`references/prompt-zh-architecture.txt` 只是课程术语提示词列表，不含教材正文；作者/出版社对该教材的权利归各自权利人。
