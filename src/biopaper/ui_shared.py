"""Presentation helpers: plain-language views over structured backend records."""
import html
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
import streamlit as st
from biopaper.evidence_search import load_library

PAGES = ['文献库', '分析与对话', '记忆与偏好', '反馈与评估']
TASKS = {'auto': '自动选择', 'qa': '文献问答', 'compare': '多篇比较', 'report': '精读报告', 'gaps': '研究空白'}


def plain(text):
    text = re.sub(r'```[\s\S]*?```', '（此处的程序内容不在阅读页面展示。）', str(text or ''))
    return text.replace('`', '')


def labels_for(collections):
    by_id = {r['id']: r for r in collections}
    result = {}
    for row in collections:
        names, current, seen = [], row, set()
        while current and current['id'] not in seen:
            seen.add(current['id'])
            names.append(current['name'])
            current = by_id.get(current['parent'])
        result[row['id']] = ' / '.join(reversed(names))
    return result


def paper_label(paper, names):
    return f"{paper} · {names.get(paper, '未找到标题')}"


def session_label(row):
    try:
        local = datetime.fromisoformat(row['created']).astimezone(timezone(timedelta(hours=8)))
        return row['title'] + ' · ' + local.strftime('%m-%d %H:%M:%S')
    except (ValueError, TypeError, KeyError):
        return row['title']


def navigate(page, session=None):
    st.session_state['_ws_next_page'] = page
    if session is not None:
        st.session_state['_ws_next_session'] = session
    st.rerun()


def error_message(exc):
    text = str(exc)
    if 'Arrearage' in text or 'HTTP 402' in text: return '模型服务账户余额不足，请检查对应聊天或向量服务平台；已完成的步骤会保留。'
    if '100次' in text and '预算' in text: return '本次达到单次服务调用上限，已保存的准备工作会保留。可从历史任务继续；首次建立较大文献库的语义索引可能分批完成。'
    if '429' in text: return '模型服务暂时繁忙，请稍后恢复任务，或在分析设置中切换模型。'
    if '连接' in text or '超时' in text: return '暂时未能连接模型服务。已完成的步骤会保留，可以稍后恢复。'
    if 'JSON' in text or '格式' in text or '引用约束' in text: return '返回内容未通过格式或引用检查，未展示未核验的回答。可以调整问题后重试。'
    text = re.sub(r'任务 [a-f0-9]{32} 在已记录检查点停止：', '', text)
    text = re.sub(r'^(?:planner|analyst|synthesis|verifier|coverage|rerank|embedding)(?::(?:repair|recheck)){0,2}[：:]\s*', '', text)
    return plain(text)


def index_status(root):
    if not (Path(root) / 'papers_manifest.csv').exists():
        return {'fingerprint': '', 'document_versions': {}, 'document_issues': {}}
    try:
        return load_library(root)[1]
    except (ValueError, OSError, KeyError):
        return {'fingerprint': '', 'document_versions': {}, 'document_issues': {}, 'unavailable': True}


def answer_view(result, names, citations=True):
    evidence = result.get('evidence', [])
    numbers = {e['chunk_id']: i for i, e in enumerate(evidence, 1)}
    for claim in result.get('answer', {}).get('claims', []):
        st.markdown(plain(claim['text']))
        if citations:
            sources = [f"[{numbers[key]}] 文献{e['paper_id']} · 第{e['page']}页" for key in claim['citations']
                       for e in evidence if e['chunk_id'] == key]
            st.caption('依据：' + '　'.join(dict.fromkeys(sources)))
    reason = result.get('answer', {}).get('reason')
    if reason:
        st.info(plain(reason))
    elif not result.get('answer', {}).get('claims'):
        st.info('暂时没有可展示的结论。')


def report_html(result, names):
    e = html.escape
    evidence = result.get('evidence', [])
    numbers = {item['chunk_id']: i for i, item in enumerate(evidence, 1)}
    claims = ''.join('<p>' + e(plain(c['text'])) + ' <small>' + e(' '.join(f'[{numbers[key]}]' for key in c['citations'] if key in numbers)) + '</small></p>' for c in result.get('answer', {}).get('claims', []))
    sources = ''.join(f'<li>[{i}] {e(names.get(item["paper_id"], item["title"]))} · PDF第{item["page"]}页<br>{e(item["text"])}</li>' for i, item in enumerate(evidence, 1))
    return '<!doctype html><meta charset="utf-8"><title>文献阅读报告</title><style>body{max-width:900px;margin:40px auto;font:16px/1.8 sans-serif;color:#243044;padding:20px}small{color:#607080}li{margin:18px 0}</style><h1>' + e(plain(result['question'])) + '</h1>' + claims + '<p>' + e(plain(result.get('answer', {}).get('reason', ''))) + '</p><h2>原文依据</h2><ol>' + sources + '</ol>'
