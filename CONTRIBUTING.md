# Contributing

感谢愿意改进 Lecture Transcriber。提交前请先读本页，尤其是隐私与模型权重规则。

## 参与方式

- **Bug / 兼容性**：请给最小复现、操作系统、Python/ffmpeg版本、依赖版本和（如有）脱敏后的错误堆栈。
- **新引擎/输出格式**：先开 Issue 说明使用场景、上游许可、CPU/GPU要求以及它相对现有三引擎的差异化价值；并不是模型越新就一定越适合长录音。
- **文档/提示词模板**：欢迎提交通用领域术语模板，但不要包含教材大段原文、付费题库、个人姓名或未脱敏转写。

## 绝对不要提交

1. 真实课堂/会议录音，除非你拥有明确分发权且已彻底脱敏；更推荐用自己合成的 TTS 或公开授权素材做测试。
2. 模型权重（`models/`）、`.venv/`、缓存、日志、转写/校对稿。
3. 访问令牌、Cookie、代理订阅、`.env`、私钥等凭据。
4. 由 ASR 错字冒充的“原文”或未经说明的人为改写。质量修订应保留原稿并明确标记。

## 本地修改流程

```powershell
# 在仓库根目录，先安装运行环境（见 README）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe .\scripts\check_environment.py
git switch -c fix/short-description
# 小步修改，小步验证；新增行为请附标准库 unittest（CI不安装大模型）
git diff --check
git add <changed-files>
git commit -m "fix: ..."   # 或 feat/docs/test/chore
git push -u origin fix/short-description
```

然后在 GitHub 发起 Pull Request，描述动机、行为变化、验证结果和隐私影响。不要强推 `main`；不要提交生成的 `deliverables/` 或 `out/`。CI 会在 Ubuntu与Windows、Python3.11上运行无依赖单元测试。

## 约定

- 代码尽量 Python 3.11 标准库；需要大型第三方依赖的逻辑放在实际转写入口的延迟导入中，方便离线测试。
- 不静默改写识别文本；任何纠正都应是显式可选的后处理并保留原始输出。
- 记录体积/耗时变化、兼容性影响与失败回退；不要承诺任意录音的准确率。
- 参与即表示同意你的贡献按仓库 MIT License 提交；第三方模型/资料继续受其原许可约束。
