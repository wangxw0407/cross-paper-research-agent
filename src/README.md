# 一次跨篇提问经过哪些模块？

以 [RAG 论文比较](../examples/research-demo.md)为例，先看范围规则如何区分 Self-RAG 和 RAG，再沿下表追踪证据如何进入回答。最后用[范围与引用测试](../tests/test_context_scope.py)核对结果。

| 环节 | 源码入口 | 重点 |
| --- | --- | --- |
| 会话与范围 | [分析界面](biopaper/ui_analysis.py) · [范围规则](biopaper/scope_rules.py) | 确认本轮允许使用哪些文献 |
| 任务编排 | [执行流程](biopaper/workspace_engine.py) · [任务规划](biopaper/task_planning.py) | 拆解比较维度，组织逐篇分析和综合 |
| 混合检索 | [证据检索](biopaper/evidence_search.py) · [证据优先排序](biopaper/evidence_priority_retrieval.py) | 找到候选片段，按需重排 |
| 答案核对 | [引用检查](biopaper/citation_checks.py) · [覆盖检查](biopaper/answer_coverage.py) | 分别检查引用和遗漏项 |
| 记忆纠错 | [反馈界面](biopaper/ui_review.py) · [来源依赖](biopaper/memory_provenance.py) | 区分记录遗漏与撤回不受支持的结论 |

后台入口见 [FastAPI](biopaper/workspace_api.py) 和 [任务服务](biopaper/job_service.py)。
