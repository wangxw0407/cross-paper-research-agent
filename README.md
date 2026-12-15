# 跨文献研究 Agent

[![自动检查](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml)

**带原文引用与可纠错研究记忆的主题文献分析工作台。**

在明确选择的 PDF 文献范围内完成问答、跨篇比较、阅读报告和研究空白分析。通过混合检索与可选证据重排定位原文，结合任务规划、引用核查、覆盖检查和研究条件记忆组织分析。

[English](README.en.md) · [快速开始](docs/quickstart.md) · [架构](docs/architecture.md) · [实验结果](docs/evaluation.md) · [配置](docs/configuration.md)

## 50 秒看一次跨篇分析

**白光组的幼苗高了 3 厘米，能说明白光更好吗？** 用两份合成文献做比较，打开引用原页核对培养天数，记录回答中遗漏的光照条件，再回到同一会话追问。

![跨篇比较、核对 PDF 原页、记录遗漏并追问](assets/demo.gif)

[下载高清演示 · MP4 · 1080p](https://github.com/wangxw0407/cross-paper-research-agent/raw/refs/heads/main/assets/cross-paper-demo.mp4) · [按步骤复现](examples/questions.md) · [源码导读](src/README.md)

<details>
<summary>查看文献库与范围选择界面</summary>

![合成示例文献库界面](assets/workbench.jpg)

</details>

## 分析流程

![文献分析流程](assets/workflow.svg)

## 核心能力

| 能力 | 实现 |
| --- | --- |
| 文献库与范围控制 | PDF文本提取、内容哈希去重、稳定编号、层级分类；会话范围冻结、本轮限定与排除 |
| 混合检索 | BM25 + 语义向量 + RRF；可选50候选LLM证据优先排序，原句指针校验与失败回退 |
| 任务执行 | 主任务与子任务依赖规划，按篇分析、综合、原文核查、覆盖检查及最多一轮受限补答 |
| 研究记忆 | 显式偏好、主题分析记忆、研究任务卡；区分持续/本轮条件，纠错后使关联派生结论失效 |
| 后台服务 | FastAPI、SSE回放、幂等提交、会话互斥、取消、SQL检查点与恢复 |
| 存储 | 默认SQLite + NumPy；可配置PostgreSQL连接池 + pgvector精确余弦检索 |

主流程由本项目Python模块实现；`skills/*.md`是外置任务规则。规划、分析、综合和核查是工作流职责，可使用同一聊天模型。

## 快速开始

使用 Python 3.13，Windows 与 Linux 已通过自动检查。默认采用 SQLite 和 NumPy。

```powershell
git clone https://github.com/wangxw0407/cross-paper-research-agent.git
cd cross-paper-research-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
Copy-Item .env.example .env
```

编辑自己的`.env`，填写聊天与Embedding服务地址、密钥、模型ID及向量维度。两个服务可来自不同供应商。

```powershell
.\.venv\Scripts\python.exe -m biopaper.cli doctor
.\.venv\Scripts\python.exe -m biopaper.cli import-example
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

打开 http://127.0.0.1:8501 。也可跳过示例，在网站导入自己的文本PDF。[完整步骤与Linux命令](docs/quickstart.md)

## 体验建议

1. 导入两份示例，建立分类并选择分析范围。
2. 提问：“比较两篇的样本量、培养时间、结果与局限，哪些差异妨碍直接比较？”
3. 在结果中展开引用并查看PDF原页。
4. 保存一条研究偏好，再追问；发现不支持的结论时提交纠错，观察后续复用的变化。

勾选“优先选择能回答问题的原文证据”才启用可选排序；关闭时使用原检索。更多问题见[示例说明](examples/questions.md)。

## 已有检索结果

固定21道已见开发题，同文献范围、冻结查询、参考物理页及最终前5项证据预算：

| 指标 | 原始混合检索基线 | 证据优先检索 |
| --- | ---: | ---: |
| Recall@5 | 0.5516 | 0.7770 |
| MRR@5 | 0.4897 | 0.7794 |
| Hit@5 | 0.7619 | 0.9524 |

评估方法及路由、存储对照详见[评估说明](docs/evaluation.md)。

## 测试与可选配置

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

测试使用本地夹具和临时数据库，不需要真实密钥、原文PDF或作者数据库。真实PostgreSQL/pgvector用例在缺少测试连接时跳过；不要把测试DSN指向业务库。

- [PostgreSQL与pgvector](docs/storage.md)
- [API与SSE](docs/api.md)
- [检索设计](docs/retrieval.md)
- [记忆与纠错](docs/memory.md)
- [Docker说明](docker/README.md)
- [常见问题](docs/troubleshooting.md)

## 项目结构

```text
app.py                     网站入口
src/biopaper/              任务执行、检索、记忆、存储与API
src/biopaper/resources/    任务规范与默认配置
examples/                  示例问题与操作步骤
benchmarks/                评估摘要与指标计算工具
tests/                     离线回归测试
docs/                      架构、配置、API和评估文档
docker/                    容器配置
```

## 许可证与参与

项目采用 **AGPL-3.0-or-later**，见[LICENSE](LICENSE)与[第三方说明](THIRD_PARTY_NOTICES.md)。API供应商条款和文献版权分别适用。

欢迎按[贡献说明](CONTRIBUTING.md)提交问题或改进；敏感信息报告见[SECURITY](SECURITY.md)。
