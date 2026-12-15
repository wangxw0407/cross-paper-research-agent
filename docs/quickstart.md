# 首次运行

使用 Python 3.13，在项目根目录执行对应平台的命令。下面始终显式使用项目虚拟环境中的解释器，无需先激活环境。

## Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
Copy-Item .env.example .env
```

编辑 `.env`，填写聊天与向量服务配置，再执行：

```powershell
.\.venv\Scripts\python.exe -m biopaper.cli doctor
.\.venv\Scripts\python.exe -m biopaper.cli import-example
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

## Linux

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -e ".[test]"
cp .env.example .env
```

编辑 `.env` 后执行：

```bash
.venv/bin/python -m biopaper.cli doctor
.venv/bin/python -m biopaper.cli import-example
.venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

## 开始使用

打开 http://127.0.0.1:8501 ，从文献库选择范围，再进入分析。`import-example`会生成并导入两份标注为SYNTHETIC DEMO的PDF；也可以直接在网站上传自己的文本PDF。先做一次问答，再尝试比较、阅读报告和证据优先排序。

`doctor`只检查配置字段，缺少必填项时退出码为2；模型ID和向量维度以你的服务实际配置为准。详见[配置说明](configuration.md)。

工作区默认为命令所在目录；可在启动前设置环境变量`BIOPAPER_WORKSPACE`，将数据保存到独立位置，`.env`也放在该工作区。文献、SQLite和缓存写入工作区，任务规范和非密钥配置首次初始化时自动准备。

结束时等待任务完成，在运行终端按Ctrl+C。若单独启动了后台API，需要分别停止。自行维护的PostgreSQL由你按自己的管理方式停止。

## 运行测试

Windows：`.\.venv\Scripts\python.exe -m unittest discover -s tests -q`。

Linux：`.venv/bin/python -m unittest discover -s tests -q`。

测试使用本地夹具；实际分析按`.env`配置使用模型服务。
