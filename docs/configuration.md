# 模型与运行配置

在工作区把`.env.example`复制成`.env`。文件不进入Git。运行进程的环境变量优先于文件配置；不同工作区可使用不同服务。修改后重启网站/API。

| 字段 | 含义 |
| --- | --- |
| CHAT_BASE_URL | OpenAI兼容聊天服务基础URL，通常以/v1结尾；以供应商文档为准 |
| CHAT_API_KEY | 使用者自己的聊天凭证 |
| CHAT_MODEL | 供应商支持的准确聊天模型ID |
| CHAT_VERIFIER_MODEL | 核查模型，可留空复用聊天模型 |
| CHAT_OUTPUT_MODE | 默认json_object；结构仍经本地验证 |
| EMBEDDING_BASE_URL/API_KEY/MODEL | 单独的向量服务地址、凭证、模型ID |
| EMBEDDING_DIMENSIONS | 返回向量的维度，必须与真实服务一致 |
| EMBEDDING_SEND_DIMENSIONS | 服务不支持dimensions参数时填false |
| EMBEDDING_BATCH_SIZE | 向量批量大小，默认示例为2 |
| VECTOR_STORE_BACKEND | numpy（默认）、pgvector或可选实验chroma |
| MODEL_NETWORK_ROUTE | system遵循系统代理；direct仅本应用绕过代理 |
| BIOPAPER_WORKSPACE | 可选独立工作区路径；在启动进程环境中设置 |

聊天和向量服务可以来自不同供应商。并非每个聊天平台都提供Embedding接口。OpenAI兼容表示请求格式兼容，不代表所有模型都支持相同结构化输出或参数；新供应商应先做小范围验证。

包内model_settings.json仅提供非密钥回退模板，实际CHAT_MODEL优先。证据优先重排复用聊天服务，不需要额外作者密钥；服务调用次数会随按篇分析和补答增加。项目不包含你的API额度，也不承诺供应商价格。

`doctor`不打印密钥，不调用服务，只检测必要字段是否填写。上传问题日志前也应自行去除凭证、未公开文献及个人信息。
