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

## 可靠性与隐私边界

- 推理前检查 Python 版本/依赖/ffmpeg/模型文件；`check_environment.py` 不导入大型模型，仅检查 metadata 与文件清单。
- 模型权重、`.venv`、转写输出、日志、录音扩展名在 `.gitignore` 中忽略；CI 无模型也能运行单元测试。
- 不自动上传；任何联网模型下载/代理都是使用者显式行为，下载后应核对官方来源。脚本不包含遥测、凭据或第三方音频。
- 上游 Paraformer 检查点是旧式 pickle；脚本的 `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1` 仅用于兼容信任的官方权重。任意 `.pt` 都可能包含可执行 pickle，不要加载来路不明文件。
- 先做真实录音小样 A/B，再决定引擎；这是提高有效准确率的实践流程，不是对每个模型/每段音频的性能承诺。
