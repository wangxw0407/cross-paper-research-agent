# 容器配置

先在项目根目录复制并填写自己的`.env`。Compose使用可初始化的独立数据卷，不依赖作者的manifest、PDF或提取文本。

```bash
docker compose up --build web
# optional HTTP API:
docker compose --profile api up --build
```

网站映射到本机8501，API为8502；数据卷为`workspace`，首次启动自动准备任务规范与非密钥配置，再从网站导入文献。容器内通过环境变量读取自己的API配置。示例导入可执行`docker compose exec web python -m biopaper.cli import-example`。

镜像包含可选PostgreSQL客户端，不提供作者数据库，也不自动启用PostgreSQL。需要时自行提供服务和连接；容器中的localhost指容器本身。

当前开发机器没有Docker引擎，配置已整理，尚未验证实际镜像构建；本地Python安装路径作为本次正式验证入口。停止服务用`docker compose down`；不要随意加`-v`，它会删除持久数据卷。未提供公网鉴权。

## 启动检查

如启用了 API，运行 `docker compose --profile api ps` 查看两个服务，再按 [API 文档](../docs/api.md)检查接口。

在项目根目录运行 `docker compose ps` 查看服务状态。访问 [本机工作台](http://127.0.0.1:8501)，若无法打开，运行 `docker compose logs --tail 50 web` 查看最近的启动日志。
