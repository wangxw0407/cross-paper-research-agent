# 架构

```mermaid
flowchart TD
  UI[Streamlit] --> W[Workspace]
  API[FastAPI / SSE] --> J[JobService]
  J --> W
  W --> S[范围冻结与记忆过滤]
  S --> P[任务规划与Skills]
  P --> R[BM25 + 向量 + RRF]
  R --> O[可选50候选证据排序 / 验证 / 回退]
  O --> A[按篇分析与综合]
  A --> V[引用核查与覆盖检查]
  V --> B[至多一轮受限补答]
  B --> D[事务保存 / 检查点 / 记忆依赖]
```

`src/biopaper/`保存实现。workspace_engine负责流程；task_planning和scope_rules负责任务/范围；evidence_search、retrieval_ranker及evidence_priority_retrieval负责检索；citation_checks、answer_coverage负责核查；research_memory、memory_provenance负责记忆和纠错；workspace_store、postgres_store、pgvector_backend负责存储；job_service、workspace_api负责后台任务。

默认SQLite保存状态，NumPy做精确向量检索；PostgreSQL/pgvector可选。原文PDF、解析文本、状态数据库和向量缓存属于用户工作区，源码包只提供任务规范和配置模板。

当前是本项目模块实现的RAG+结构化Agent工作流。Skills为四份Markdown任务规范；职责划分并不意味着四个独立训练模型。未使用Redis、LangChain、LangGraph、MCP或GraphRAG作为主流程依赖。
