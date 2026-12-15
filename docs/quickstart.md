# 首次运行

从源码安装，Python 3.13。进入项目目录创建虚拟环境。Windows使用`.venv/Scripts/python.exe`；Linux/macOS使用`.venv/bin/python`。之后均用该解释器安装和运行，避免pip装到另一环境。

```bash
python -m venv .venv
# Windows PowerShell
.venv/Scripts/python.exe -m pip install -e ".[test]"
# Linux/macOS
.venv/bin/python -m pip install -e ".[test]"
```

复制`.env.example`为`.env`，填写自己的聊天和向量配置。不要直接把README中的占位符当模型ID。`python -m biopaper.cli doctor`只检查字段，不联网验证余额或权限；缺字段退出码为2。

`python -m biopaper.cli import-example`会在当前工作区生成并导入两份明确标注为SYNTHETIC DEMO的PDF，使用同一导入/去重逻辑，不调用模型。网站也支持上传自己的可复制文字PDF。

```bash
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

打开 http://127.0.0.1:8501 ，在文献库选择文献、创建分类后进入分析。先用BM25做一次问答，再尝试混合检索和证据优先排序。即便BM25不调用向量服务，规划/回答/核查仍会调用聊天服务并产生费用。

工作区默认为启动命令的当前目录；可设置`BIOPAPER_WORKSPACE`为独立数据目录，`.env`也应放在该目录。所有文献、SQLite、配置、缓存均写入工作区，不写入安装包。首次初始化只复制缺少的任务规则和非密钥配置，不覆盖已有设置。

关闭网页不会结束后端。等待任务完成后在运行终端按Ctrl+C；后台API单独启动时需分别停止。你自行维护的PostgreSQL不会被本项目启动/停止脚本关闭。

运行基础测试：`python -m unittest discover -s tests -q`。基础测试不用API。真实分析需要使用者自己配置；本项目没有共享密钥或免配置的在线推理服务。
