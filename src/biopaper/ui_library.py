"""Library, local imports, collection editing, and original-page inspection."""
import hashlib
import os
import streamlit as st
from biopaper.document_parser import parse_paper, load_parsed, source_path, page_preview
from biopaper.library_ingest import import_pdfs
from biopaper.library_views import classification_columns,match_all_labels
from biopaper.ui_shared import navigate, paper_label, index_status, error_message, plain


def render_library(root, store, papers, labels):
    names = {p['id']: p['title'] for p in papers}
    st.title('文献库')
    st.caption('整理文献与主题，选择需要阅读的范围，再开始有原文依据的分析。')
    memberships = {p['id']: store.memberships(p['id']) for p in papers}
    a, b, c = st.columns(3)
    a.metric('文献', len(papers))
    b.metric('已分类', sum(bool(v) for v in memberships.values()))
    c.metric('主题分类', len(labels))
    listing, importing, categories, inspection = st.tabs(['文献列表', '导入文献', '管理分类', '原文与解析'])
    with listing:
        if papers and not labels:
            st.info('还没有分类。可以到“管理分类”建立主题，也可以直接选择文献开始分析。')
        a, b = st.columns([2, 1])
        query = a.text_input('搜索文献', placeholder='输入标题或文献编号')
        category = b.selectbox('按分类查看', ['全部', '未分类'] + list(labels), format_func=lambda x: labels.get(x, x))
        allowed = set(store.resolve_scope([category]) or []) if category in labels else None
        with st.expander('按多个标签缩小范围',expanded=False):
            existing=st.session_state.get('ws_library_filter_tags',[])
            if any(key not in labels for key in existing):
                st.session_state['ws_library_filter_tags']=[key for key in existing if key in labels]
            extra=st.multiselect('同时满足这些标签',list(labels),format_func=labels.get,key='ws_library_filter_tags',placeholder='例如：肾类器官 + ETV2诱导')
            st.caption('多个标签按同时满足筛选；选择上级分类时，包含其子分类。')
        tag_scope=match_all_labels(names,extra,store.resolve_scope)
        filtered = [p for p in papers if (not query.strip() or query.lower().strip() in (p['id'] + ' ' + p['title']).lower())
                    and (category != '未分类' or not memberships[p['id']]) and (allowed is None or p['id'] in allowed) and p['id'] in tag_scope]
        if filtered:
            st.dataframe([{'编号': p['id'], '文献标题': p['title'], **classification_columns(memberships[p['id']],labels), '期刊': p.get('journal') or '—'} for p in filtered], hide_index=True, width='stretch')
            allowed_selection = {p['id'] for p in filtered}
            if 'ws_library_selected' in st.session_state:
                st.session_state['ws_library_selected'] = [p for p in st.session_state['ws_library_selected'] if p in allowed_selection]
            selected = st.multiselect('选择要分类或分析的文献', [p['id'] for p in filtered], format_func=lambda p: paper_label(p, names), key='ws_library_selected', placeholder='请选择文献，可多选')
            left, right = st.columns(2)
            if left.button('分析所选文献', type='primary', disabled=not selected, width='stretch'):
                st.session_state['ws_draft_papers'] = selected
                st.session_state['_ws_next_session'] = None
                navigate('分析与对话')
            right.caption('也可以不选文献，进入“分析与对话”按整个分类创建会话。')
            with st.expander('批量设置分类', expanded=bool(selected)):
                targets = st.multiselect('将所选文献归入', list(labels), format_func=labels.get, key='ws_bulk_categories', placeholder='请选择分类，可多选')
                replace = st.checkbox('替换原有分类', help='不勾选时保留原有分类，只追加所选分类。')
                if not labels: st.info('先到“管理分类”创建一个主题。')
                if st.button('保存所选文献的分类', disabled=not selected or (not targets and not replace)):
                    store.bulk_memberships(selected, targets, replace)
                    st.session_state['ws_notice'] = '文献分类已保存。已有分析会话的范围不变；请按新分类创建会话。'
                    st.rerun()
        else:
            st.info('暂无匹配文献。可以更换筛选条件，或在“导入文献”添加PDF。')
    with importing:
        st.subheader('添加PDF')
        st.caption('导入在本地完成。保留原PDF、提取文字并分配稳定编号；相同内容会自动跳过。')
        uploads = st.file_uploader('选择可以复制文字的PDF', type=['pdf'], accept_multiple_files=True, key='ws_uploads')
        readonly = os.environ.get('WORKSPACE_READONLY_LIBRARY') == '1'
        if readonly: st.info('当前部署的文献库为只读模式，请在来源目录更新文献。')
        if st.button('导入所选PDF', type='primary', disabled=not uploads or readonly):
            try:
                with st.spinner('正在本地读取文献…'):
                    results = import_pdfs(root, [(f.name, f.getvalue()) for f in uploads])
                st.session_state['ws_import_results'] = results
                st.rerun()
            except (ValueError, OSError) as exc:
                st.warning(error_message(exc))
        for item in st.session_state.get('ws_import_results', []):
            if item['status'] == 'added': st.success('已添加：' + item['name'] + ' · 文献' + item['id'])
            elif item['status'] == 'duplicate': st.info(item['name'] + ' 已在文献库中，编号为 ' + item['id'] + '。')
            else: st.warning(item['name'] + '：' + error_message(item['message']))
        st.caption('导入后到“文献列表”设置分类。向量检索在实际分析时按需要建立，不在导入时调用。')
    with categories:
        st.subheader('整理研究对象与阅读标签')
        st.caption('按研究对象、主题、方法、验证内容和资料类型归类。一篇可以有多个标签，上级包含子分类。')
        with st.form('ws_new_category'):
            name = st.text_input('分类名称', placeholder='例如 肾类器官、基底膜、待精读')
            parent = st.selectbox('放在哪个分类下', [None] + list(labels), format_func=lambda x: '作为一级分类' if x is None else labels[x])
            if st.form_submit_button('创建分类'):
                try:
                    store.add_collection(name, parent)
                    st.session_state['ws_notice'] = '分类已创建，可以给文献归类了。'
                    st.rerun()
                except ValueError as exc: st.warning(error_message(exc))
        if labels:
            st.dataframe([{'分类': label, '包含文献': len(store.resolve_scope([key]) or [])} for key, label in labels.items()], hide_index=True, width='stretch')
    with inspection:
        st.subheader('对照原文')
        if not papers:
            st.info('导入文献后，可以在这里核对PDF与提取文字。')
            return
        paper = st.selectbox('选择文献', list(names), format_func=lambda p: paper_label(p, names), key='ws_inspect_paper')
        row = next(p for p in papers if p['id'] == paper)
        if st.button('检查文献更新状态（本地）'):
            stats = index_status(root)
            if stats.get('document_issues'):
                for key, issue in stats['document_issues'].items(): st.warning('文献' + key + '：' + issue)
            elif stats.get('unavailable'): st.warning('文献状态暂时无法读取，请检查文件是否仍在原位置。')
            else: st.success('当前文献来源与已读取的版本一致。')
        if st.button('更新此文献的文字与表格解析'):
            try:
                with st.spinner('正在本地整理文字和候选表格…'): parse_paper(root, paper)
                st.success('已更新。请创建新任务使用当前版本。')
            except (ValueError, RuntimeError, OSError) as exc: st.warning(error_message(exc))
        try:
            parsed = load_parsed(root, row, source_path(root, row['text_path']).read_bytes())
            if parsed:
                page = st.selectbox('页码', parsed['pages'], format_func=lambda p: '第' + str(p['page']) + '页', key='ws_inspect_page')
                for warning in page['warnings']: st.warning(plain(warning))
                left, right = st.columns(2)
                with left:
                    st.markdown('**提取文字**')
                    st.write(plain(page['text']))
                    for i, table in enumerate(page['tables'], 1):
                        st.caption('候选表格 ' + str(i) + ' · 请核对单元格与原页')
                        st.dataframe(table, hide_index=True)
                with right:
                    if st.button('显示PDF原页', key='ws_inspect_show'):
                        st.session_state['ws_inspect_preview'] = (paper, page['page'], hashlib.sha256(source_path(root, row['pdf_path']).read_bytes()).hexdigest())
                    current = st.session_state.get('ws_inspect_preview')
                    if current and current[:2] == (paper, page['page']):
                        st.image(page_preview(root, paper, page['page']), caption='PDF原页')
            else:
                st.info('已有基础文字可用于分析；如需原页对照与表格检查，可先更新此文献的解析。')
        except (ValueError, RuntimeError, OSError) as exc: st.warning(error_message(exc))
