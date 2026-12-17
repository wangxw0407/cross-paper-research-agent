# 离线测试

在根目录使用安装了测试依赖的 Python 运行 `python -m unittest discover -s tests -q`。只检查一个模块时，例如运行 `python -m unittest discover -s tests -p "test_context_scope.py"`。

- [文献范围与引用归属](test_context_scope.py)覆盖嵌套标题、范围外论文、同名歧义和错误归引。
- [证据排序](test_evidence_priority_retrieval.py)
- [记忆来源与纠错](test_memory_provenance.py)
- [后台任务](test_job_service.py)

数据库集成测试的配置见[存储说明](../docs/storage.md)。
