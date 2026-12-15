"""Reader-facing workspace entry point; internal data stays behind presentation views."""
from pathlib import Path
import streamlit as st
import sqlite3
from biopaper.document_parser import manifest_rows
from biopaper.workspace_store import Store
from biopaper.ui_shared import PAGES, labels_for
from biopaper.ui_library import render_library
from biopaper.ui_analysis import render_analysis
from biopaper.ui_memory import render_memory
from biopaper.ui_review import render_review

STYLE = """
<style>
[data-testid="stAppViewContainer"] {background:#f6f8fa;}
[data-testid="stToolbar"] {display:none;}
[data-testid="stMainBlockContainer"] {max-width:1220px;padding-top:2rem;padding-bottom:5rem;}
[data-testid="stSidebar"] {background:#fff;border-right:1px solid #e3e9ef;}
h1 {font-size:1.9rem!important;letter-spacing:-.035em;font-weight:720!important;color:#1c2c3d;}
h2,h3 {color:#24384a;letter-spacing:-.015em;}
[data-testid="stMetric"] {background:#fff;border:1px solid #e2e9ee;border-radius:10px;padding:16px 20px;}
[data-testid="stMetricLabel"] {color:#667787;}
[data-testid="stMetricValue"] {color:#1c5d58;font-size:1.7rem;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:10px;}
[data-testid="stChatInput"] {border:1px solid #d4e0e3;border-radius:12px;background:white;}
.stButton button,.stDownloadButton button {border-radius:8px;font-weight:600;min-height:40px;}
button[kind="primary"] {background:#167b70;border-color:#167b70;}
[data-testid="stSidebar"] [data-testid="stRadio"] label {padding:8px 0;}
[data-testid="stExpander"] {background:#fff;border-radius:8px;}
[data-testid="stTabs"] button {font-weight:600;}
[data-testid="stCaptionContainer"] {color:#687b8c;line-height:1.6;}
@media(max-width:700px){[data-testid="stMainBlockContainer"]{padding-top:1rem;padding-left:1rem;padding-right:1rem;}h1{font-size:1.6rem!important;}}
</style>
"""


def render_workspace(root: Path):
    root = Path(root)
    try:
        store = Store(root)
    except (sqlite3.DatabaseError, OSError, RuntimeError, ValueError):
        st.error('暂时无法连接分析记录。请使用“启动工作台”启动本机数据库，检查项目目录、端口和磁盘状态；现有数据已保留。')
        st.stop()
    if '_ws_next_page' in st.session_state:
        st.session_state['ws_nav'] = st.session_state.pop('_ws_next_page')
    if '_ws_next_session' in st.session_state:
        st.session_state['ws_session'] = st.session_state.pop('_ws_next_session')
        st.session_state['ws_active_session'] = st.session_state['ws_session']
    manifest = root / 'papers_manifest.csv'
    if manifest.exists():
        try:
            papers = manifest_rows(root)
        except (ValueError, OSError):
            st.error('文献清单暂时无法读取，请检查编号、标题和文字文件位置。原文件没有改动。')
            st.stop()
    else:
        papers = []
    labels = labels_for(store.collections())
    st.markdown(STYLE, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('### 跨文献研究 Agent')
        st.caption('从原文出发，形成有依据的结论。')
        st.divider()
        page = st.radio('工作区', PAGES, label_visibility='collapsed', key='ws_nav')
        st.divider()
        st.caption(str(len(papers)) + ' 篇文献 · ' + str(len(labels)) + ' 个分类')
        st.caption('导入和分类在本地完成。提问时使用已配置的模型服务。')
    notice = st.session_state.pop('ws_notice', None)
    if notice:
        st.success(notice)
    views = {'文献库': render_library, '分析与对话': render_analysis,
             '记忆与偏好': render_memory, '反馈与评估': render_review}
    try:
        views[page](root, store, papers, labels)
    except RuntimeError:
        st.error('数据或模型服务暂时不可用，请稍后刷新；已保存的文献与任务会保留。')
