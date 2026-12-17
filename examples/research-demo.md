# 三种 RAG 方法如何决定检索策略？

[完整演示（MP4）](https://github.com/wangxw0407/cross-paper-research-agent/raw/refs/heads/main/assets/cross-paper-demo.mp4)使用本地工作台的实际操作录像。视频压缩了等待时间，字幕和镜头缩放由后期添加。复现主要分析只需要第一组的三篇论文。

## 演示时间线

| 时间 | 操作 |
| --- | --- |
| 00:00–00:12 | 导入 PDF，按主题选择三篇论文 |
| 00:12–00:28 | 提问、检索并比较三种方法 |
| 00:28–00:36 | 选择引用，核对 PDF 原页 |
| 00:36–00:49 | 保存偏好，返回同一会话追问 |
| 00:49–01:00 | 查看研究建议和证据限制 |

## 文献库

| 分类 | 论文来源 |
| --- | --- |
| RAG 策略比较 | [Self-RAG](https://arxiv.org/abs/2310.11511) · [CRAG](https://arxiv.org/abs/2401.15884) · [Adaptive-RAG](https://arxiv.org/abs/2403.14403) |
| 检索与重排 | [RAG](https://arxiv.org/abs/2005.11401) · [DPR](https://arxiv.org/abs/2004.04906) · [ColBERT](https://arxiv.org/abs/2004.12832) · [RankGPT](https://arxiv.org/abs/2304.09542) |
| 推理与规划 | [ReAct](https://arxiv.org/abs/2210.03629) · [Reflexion](https://arxiv.org/abs/2303.11366) · [Tree-of-Thoughts](https://arxiv.org/abs/2305.10601) |
| 长期记忆 | [MemGPT](https://arxiv.org/abs/2310.08560) · [Generative-Agents](https://arxiv.org/abs/2304.03442) |
| 多智能体协作 | [AutoGen](https://arxiv.org/abs/2308.08155) · [CAMEL](https://arxiv.org/abs/2303.17760) · [MetaGPT](https://arxiv.org/abs/2308.00352) |

## 跟着视频操作

1. 按[快速开始](../docs/quickstart.md)安装并配置服务。演示使用自选 PDF，可跳过 `import-example`。从上表打开论文页面并下载可用的 PDF。
2. 在文献库里打开“导入文献”，选取 PDF 后点击“导入所选PDF”。在“管理分类”中新建“RAG 策略比较”，回到列表选中前三篇论文，批量设置分类。也可以直接选择三篇进行分析。
3. 在“分析与对话”中按分类创建会话。保持默认混合检索，提问“比较 Self-RAG、CRAG 和 Adaptive-RAG，各自依据什么信号决定检索策略？”
4. 展开“核对原文与引用”。找到 Adaptive-RAG 的引用，点击“查看对应PDF原页”，对照摘要中关于问题复杂度的描述。视频中的编号只属于这次运行。
5. 进入“记忆与偏好”，填写关注点“检索质量与推理成本”和表达偏好“每条结论先写方法名，用中文简短回答。”保存后回到同一会话，问“如果召回的文档不可靠，哪种方法会主动纠正？”
6. 继续问“综合这三篇论文，检索质量与推理成本之间还有什么研究空白？请给出一个可验证的问题。”将生成的研究建议作为待检验的假设。

保存偏好会影响后续请求的上下文，具体表达取决于模型。演示文献与[历史检索评估](../docs/evaluation.md)使用不同的数据。

## 来源与致谢

原页核对画面展示 Jeong 等人的 [Adaptive-RAG](https://arxiv.org/abs/2403.14403) 第 1 页，按 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 提供。引用列表中的 Self-RAG 节选来自 Asai 等人的 [Self-RAG](https://arxiv.org/abs/2310.11511)，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用，画面有缩放和裁切。CRAG 的方法见 Yan 等人的[原文](https://arxiv.org/abs/2401.15884)。各论文的许可详见对应来源页。仓库不分发这些 PDF。
