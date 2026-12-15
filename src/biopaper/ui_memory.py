"""Readable memory management without exposing internal structures."""
import streamlit as st
from biopaper.ui_shared import index_status, plain, paper_label, session_label, error_message
from biopaper.research_memory import ResearchMemory
import uuid


def render_memory(root, store, papers, labels):
    names = {p['id']: p['title'] for p in papers}
    st.title('记忆与偏好')
    st.caption('让阅读可以延续，也能看清记住了什么、哪些内容需要纠正。')
    preferences, history = st.tabs(['阅读偏好', '历史分析与主题'],key='ws_memory_sections')
    with preferences:
        st.subheader('按你的方式整理回答')
        topic = st.selectbox('这些偏好用于哪里', [''] + list(labels), format_func=lambda x: labels.get(x, '所有主题'))
        values = store.preferences(topic)
        st.caption('主题偏好优先于全局偏好。只有你在这里明确保存的内容才会成为偏好。')
        with st.form('ws_preferences_' + topic):
            focus = st.text_area('优先关注哪些内容', value=values.get('focus', ''), placeholder='例如：方法差异、实验条件、验证证据和局限')
            style = st.text_area('希望怎样呈现', value=values.get('style', ''), placeholder='例如：中文，先给简明结论，再解释依据')
            if st.form_submit_button('保存阅读偏好', type='primary'):
                store.set_preference('focus', focus, topic)
                store.set_preference('style', style, topic)
                st.success('已保存，下次分析会使用这些偏好。清空后保存可移除对应偏好。')
    with history:
        sessions = store.sessions()
        if not sessions:
            st.info('完成第一次分析后，这里会出现历史记录。')
            return
        session_names = {s['id']: session_label(s) for s in sessions}
        session = st.selectbox('查看哪个会话', list(session_names), format_func=session_names.get, key='ws_memory_session')
        st.caption('分析记忆只作为查找线索，回答事实仍需回到原文；不会把历史回答直接当作新证据。')
        stats = index_status(root)
        card=ResearchMemory(store).context(session,stats['document_versions'],store.session_scope(session))
        with st.expander('当前研究任务与未完成事项',expanded=True):
            st.caption('这里记录你提出的目标和条件，不作为论文事实。保存后仅用于当前会话。')
            with st.form('ws_research_card_'+session):
                goal=st.text_area('当前研究目标',value=(card.get('goal') or {}).get('value',''))
                conditions=st.text_area('持续限制条件（每行一条）',value='\n'.join(v['value'] for v in card['conditions'].values() if v['lifetime']=='session'))
                rejected=st.text_area('暂不采用的方案及原因（每行一条）',value='\n'.join(r['value'] for r in card['rejected_options']))
                if st.form_submit_button('保存当前研究任务'):
                    try:
                        ResearchMemory(store).replace_user_card(session,goal,conditions,rejected,'ui:'+uuid.uuid4().hex)
                        st.success('当前研究任务已保存。')
                    except (ValueError,RuntimeError) as exc:st.warning(error_message(exc))
            for item in card['open_items']:
                st.write('待补充：'+plain(item['requirement']))
                if item.get('gap'):st.caption(plain(item['gap']))
            if not card['open_items']:st.caption('当前没有已记录且仍适用的未完成要求。')
        working = store.memory_context(session, stats['fingerprint'], versions=stats['document_versions'])
        with st.container(border=True):
            st.markdown('**这段对话正在关注**')
            if working['focus']:
                for p in working['focus']: st.write(paper_label(p, names))
            else: st.caption('还没有与当前文献版本匹配的分析焦点。')
            st.caption('最近可衔接 ' + str(len(working['recent_turns'])) + ' 次分析；较旧或不适用的记录会按范围、版本与长度筛选，不会删除历史报告。')
            for turn in working['recent_turns'][-3:]:
                st.write('• ' + plain(turn['question']))
        query = st.text_input('查找以前分析过的问题', placeholder='输入主题、方法或你曾问过的内容')
        if st.button('检索历史分析（本地）'):
            results = store.analysis_memory(session, stats['fingerprint'], query, versions=stats['document_versions']) if query.strip() else []
            st.session_state['ws_memory_search'] = {'session': session, 'query': query, 'results': results}
        saved = st.session_state.get('ws_memory_search', {})
        if saved.get('session') == session:
            # Reapply current corrections and source versions instead of showing a stale cached result.
            matches = store.analysis_memory(session, stats['fingerprint'], saved['query'], versions=stats['document_versions']) if saved['query'].strip() else []
            if not matches: st.info('未找到当前范围和文献版本下的匹配记录。')
            for item in matches:
                with st.container(border=True):
                    st.markdown('**' + plain(item['question']) + '**')
                    st.caption('来自：' + session_names.get(item['source_session'], '同主题阅读') + ' · 文献' + '、'.join(item['scope']))
                    for claim in item['claims']:
                        st.write(plain(claim['text']))
        current = store.session_topic(session)
        topic = st.selectbox('此会话归属的主题', [''] + list(labels), index=([''] + list(labels)).index(current) if current in labels else 0, format_func=lambda x: labels.get(x, '仅在本会话内衔接'))
        st.caption('同主题的其他会话可以召回分析，但仍只能使用新会话允许的文献。')
        if st.button('保存会话主题'):
            try:
                store.set_session_topic(session, topic)
                st.success('主题已保存。')
            except RuntimeError as exc: st.warning(error_message(exc))
