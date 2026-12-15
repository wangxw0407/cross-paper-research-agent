"""User feedback and manual review with plain language and downloadable records."""
import json
import streamlit as st
from biopaper.ui_shared import answer_view, plain, error_message


def render_review(root, store, papers, labels):
    names = {p['id']: p['title'] for p in papers}
    st.title('反馈与评估')
    st.caption('核对一个具体回答，把问题记录下来，形成可复查的改进依据。')
    sessions = store.sessions()
    completed = []
    for s in sessions:
        for t in store.tasks(s['id']):
            if t['status'] == 'completed':
                record = store.task(t['id'])
                completed.append({'id': t['id'], 'session': s['id'], 'session_title': s['title'], 'result': record['result']})
    if not completed:
        st.info('完成一次分析后，可以从回答下方进入这里反馈或核对。')
        return
    by_id = {t['id']: t for t in completed}
    requested = st.session_state.pop('_ws_review_task', None)
    if requested in by_id: st.session_state['ws_review_task'] = requested
    if st.session_state.get('ws_review_task') not in by_id:
        st.session_state.pop('ws_review_task', None)
    # Identical titles/questions are common when rerunning an experiment. Browser
    # selectboxes serialize display labels, so collisions can select another task
    # on the first form submission and silently discard the intended feedback.
    ordinals={task_id:i+1 for i,task_id in enumerate(by_id)}
    key = st.selectbox('选择要核对的回答', list(by_id), format_func=lambda x: '第' + str(ordinals[x]) + '份 · ' + by_id[x]['session_title'] + ' · ' + plain(by_id[x]['result']['question'])[:75], key='ws_review_task')
    record = by_id[key]
    result = record['result']
    with st.expander('查看这次回答', expanded=True):
        answer_view(result, names)
    feedback, review = st.tabs(['记录问题', '逐项核对'])
    with feedback:
        claims = result.get('answer', {}).get('claims', [])
        with st.form('ws_feedback_' + key):
            category = st.selectbox('发现了什么问题', ['证据不支持', '遗漏内容', '记错上下文', '其他'])
            claim_index = st.selectbox('对应哪条结论', [None] + list(range(len(claims))), format_func=lambda i: '整条回答' if i is None else str(i + 1) + ' · ' + plain(claims[i]['text'])[:90])
            note = st.text_area('具体说明', placeholder='例如：引用的这一页没有支持该结论，或漏掉了一个重要实验条件。')
            alternatives = [t['id'] for t in completed if t['session'] == record['session'] and t['id'] != key]
            replacement = st.selectbox('关联已修正的另一份回答（可选）', [None] + alternatives, format_func=lambda x: '暂不关联' if x is None else plain(by_id[x]['result']['question'])[:80])
            st.caption('标记“证据不支持”后，对应结论不再进入后续记忆。你的纠正说明不会自动变成论文事实。')
            if st.form_submit_button('保存反馈', type='primary'):
                try:
                    store.add_feedback(key, category, note, claim_index, replacement)
                    st.success('已保存，感谢指出具体问题。')
                except ValueError as exc: st.warning(error_message(exc))
        saved = [r for r in store.feedback(record['session']) if r['task'] == key]
        if saved:
            st.markdown('**已记录的问题**')
            st.dataframe([{'问题': r['category'], '说明': plain(r['note']) or '未补充说明', '对应结论': '整条回答' if r['claim_index'] is None else str(r['claim_index'] + 1)} for r in saved], hide_index=True, width='stretch')
    with review:
        st.caption('请结合原文判断；未核对或不适用的项目不会计为通过。')
        values = store.review(key)
        titles = {'answer_correct': '回答的事实是否正确', 'citation_supported': '引用是否确实支持结论', 'comparison_complete': '比较是否覆盖所要求的维度', 'abstention_correct': '证据不足时的处理是否恰当', 'memory_correct': '上下文与记忆是否衔接正确'}
        with st.form('ws_review_' + key):
            updated = {k: st.selectbox(label, [None, True, False], index=[None, True, False].index(values[k]), format_func=lambda x: '未核对 / 不适用' if x is None else '通过' if x else '需要改进') for k, label in titles.items()}
            if st.form_submit_button('保存人工核对结果'):
                store.review(key, updated)
                st.success('已保存核对结果。')
        current = store.review(key)
        checked = [v for v in current.values() if v is not None]
        st.caption('本回答已核对 ' + str(len(checked)) + ' 项，其中 ' + str(sum(checked)) + ' 项通过。')
    records = store.evaluation_records(record['session'])
    st.download_button('下载此会话的评估记录', '\n'.join(json.dumps(r, ensure_ascii=False) for r in records), '阅读评估记录.jsonl', 'application/x-ndjson')
