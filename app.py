"""Run with: python -m streamlit run app.py --server.address 127.0.0.1"""
import streamlit as st
from biopaper.paths import prepare_workspace
from biopaper.workspace_ui import render_workspace

st.set_page_config(page_title='BioPaper Agent · 文献分析', layout='wide')
render_workspace(prepare_workspace())
