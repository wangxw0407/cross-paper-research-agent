# PostgreSQL与pgvector（可选）

默认SQLite/NumPy不需要额外服务器。要启用PostgreSQL，先自行准备专用数据库及角色，再安装`python -m pip install -e ".[postgres]"`。

在工作区.env设置`WORKSPACE_DATABASE_URL`，然后运行`python -m biopaper.cli configure-postgres`。该操作创建新工作区schema并写本地后端标记，不迁移旧SQLite，也不覆盖已有标记。连接不打印，已有工作区切换必须先自行备份。

启用向量后端时，在数据库安装vector扩展，设置`VECTOR_STORE_BACKEND=pgvector`、`PGVECTOR_DSN`和`PGVECTOR_SEARCH=exact`。状态连接与向量连接可相同，也可分开。权限和服务由使用者维护，本项目不提供作者数据库或公网账户。

`python -m biopaper.migration --help`提供旧SQLite复制到新PostgreSQL工作区的迁移工具；先阅读参数和备份，报告路径不得覆盖源库。既有SQLite不会因新后端自动同步。

真实集成回归分别读取POSTGRES_TEST_DSN、PGVECTOR_TEST_DSN，仅用于专用测试库；默认CI不设置这些变量。历史吞吐提升包含连接池等实现差异，见[评估](evaluation.md)，不是端到端问答QPS。
