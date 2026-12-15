"""Streamlit entry point for the library, analysis, memory and review views.

Run with: python -m streamlit run app.py --server.address 127.0.0.1"""
import streamlit as st
from biopaper.paths import prepare_workspace
from biopaper.workspace_ui import render_workspace

st.set_page_config(page_title='跨文献研究 Agent', layout='wide')
render_workspace(prepare_workspace())
