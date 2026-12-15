"""Readable analysis sessions, grounded answers, and source inspection."""
import streamlit as st
import uuid
from pathlib import Path
from biopaper.job_service import JobService,JobStore,profile
from biopaper.scope_rules import paper_order
from biopaper.workspace_engine import Workspace, MAX_SESSION_PAPERS, MAX_ANALYSIS_PAPERS
from biopaper.model_gateway import Gateway, MODEL_OPTIONS, model_settings, available_model_options
from biopaper.document_parser import page_preview
from biopaper.ui_shared import TASKS, plain, paper_label, session_label, navigate, error_message, index_status, answer_view, report_html


def create_session_form(store, names, labels):
    st.subheader('开始一次新的阅读')
    category = st.selectbox('选择主题范围', [None] + list(labels), format_func=lambda x: '全部文献' if x is None else labels[x], key='ws_scope_category')
    candidates = list(names) if category is None else [p for p in store.resolve_scope([category]) or [] if p in names]
    draft = [p for p in st.session_state.get('ws_draft_papers', []) if p in candidates]
    specific = st.multiselect('选择具体文献（留空表示使用上方范围）', candidates, default=draft, format_func=lambda p: paper_label(p, names), key='ws_scope_specific_' + str(category), placeholder='可选：只分析其中几篇')
    scope = specific or candidates
    st.markdown('**将分析 ' + str(len(scope)) + ' 篇文献**')
    if not scope:
        st.info('这个分类里还没有文献，请先在文献库中归类。')
    else:
        if len(scope) > 6:
            with st.expander('查看本次允许的全部文献'):
                for p in scope: st.caption(paper_label(p, names))
        else:
            for p in scope: st.caption(paper_label(p, names))
    if len(scope) > MAX_SESSION_PAPERS: st.warning(f'一次问答范围最多{MAX_SESSION_PAPERS}篇，请按分类进一步选择。')
    elif len(scope) > MAX_ANALYSIS_PAPERS: st.info(f'可以在这些文献中问答；逐篇比较或报告时，请在问题中指定最多{MAX_ANALYSIS_PAPERS}篇。')
    title = st.text_input('给这次阅读起个名字', placeholder='例如：方法对比、这周的精读')
    share = st.checkbox('与这个主题下的其他会话衔接分析记忆', value=category is not None, disabled=category is None)
    st.caption('文献范围创建后固定。后续调整分类或添加文献时，请新建会话选择新范围。')
    if st.button('创建并进入分析', type='primary', disabled=not scope or len(scope) > MAX_SESSION_PAPERS):
        topic = category if category and share else ''
        key = store.new_session(title.strip() or (labels.get(category, '文献') + '阅读'), paper_order(scope), topic)
        st.session_state.pop('ws_draft_papers', None)
        navigate('分析与对话', key)


def analysis_settings(root):
    defaults=model_settings(root)
    saved = st.session_state.get('ws_saved_options', {'mode': 'hybrid', 'model': defaults['generation_model'], 'verifier_model':defaults['verification_model'], 'rerank': False})
    revision=defaults.get('profile_revision')
    if revision and saved.get('profile_revision')!=revision:
        saved={**saved,'model':defaults['generation_model'],'verifier_model':defaults['verification_model']}
        st.session_state.pop('ws_model',None)
        st.session_state.pop('ws_verifier_model',None)
    labels={'qwen-plus':'通义千问 Plus','qwen-turbo':'通义千问 Turbo','qwen4-max':'通义千问 Max','deepseek-v4-pro':'DeepSeek Pro','deepseek-flash':'DeepSeek Flash'}
    supported=available_model_options(root)
    if supported==('deepseek-v4-pro','deepseek-flash'):
        if saved['model'] not in supported:
            saved['model']=defaults['generation_model'];st.session_state.pop('ws_model',None)
        if saved.get('verifier_model') is not None and saved['verifier_model'] not in supported:
            saved['verifier_model']=None;st.session_state.pop('ws_verifier_model',None)
    models=list(dict.fromkeys(supported+(saved['model'],)))
    with st.expander('分析设置', expanded=False):
        a, b = st.columns(2)
        mode = a.selectbox('怎样查找原文', ['hybrid', 'bm25'], index=['hybrid', 'bm25'].index(saved['mode']), format_func=lambda x: '关键词与语义结合' if x == 'hybrid' else '只匹配关键词', key='ws_retrieval')
        model = b.selectbox('回答模型', models, index=models.index(saved['model']), format_func=lambda x:labels.get(x,x), key='ws_model')
        verifiers=list(dict.fromkeys([None]+models+[saved.get('verifier_model')]))
        verifier=st.selectbox('核查模型',verifiers,index=verifiers.index(saved.get('verifier_model')),format_func=lambda x:'跟随回答模型' if x is None else labels.get(x,x),key='ws_verifier_model')
        from biopaper.grounded_answer import provider_base
        from urllib.parse import urlparse
        from biopaper.evidence_priority_retrieval import load_precision_profile
        precision=load_precision_profile(root) if mode=='hybrid' else None
        dedicated=mode=='hybrid' and defaults.get('retrieval_policy')=='preserved_rerank' and urlparse(provider_base(root,'embedding')).hostname=='llmapi.paratera.com'
        if precision:
            rerank=st.checkbox('优先选择能回答问题的原文证据',value=saved['rerank'],key='ws_rerank',help='结合具体问题比较候选原文，保留方法证据与来源；会增加等待时间和模型用量。')
            st.caption('此选项改善原文证据的排序，分析结论仍可通过引用查看原文。')
        elif dedicated:
            rerank=st.checkbox('进一步筛选候选证据（试验）',value=saved['rerank'],key='ws_rerank',help='使用专用相关性模型，保留关键方法和原有补查证据；会增加请求，尚未证明能稳定改善完整回答。')
            st.caption('默认保留原检索。试验筛选在部分题目上有提升，也有退步。')
        else:
            rerank = st.checkbox('进一步筛选候选证据', value=saved['rerank'], key='ws_rerank', help='增加一次相关性筛选，可能增加等待时间和模型用量。')
        st.caption('语义检索会使用向量模型，已有内容按缓存复用。模型调用会产生费用。')
    st.session_state['ws_saved_options'] = {'mode': mode, 'model': model, 'verifier_model':verifier, 'rerank': rerank,'profile_revision':revision}
    return mode, model, verifier, rerank


def execute(root, store, session, question, mode, model, rerank, task, resume=None, verifier_model=None):
    if st.session_state.get('ws_background',False) and resume is None:
        try:
            service=background_service(str(root));gateway=Gateway(root,store,model,verifier_model=verifier_model)
            args={'question':question,'mode':mode,'model':model,'verifier_model':verifier_model,'rerank':rerank,'task':task}
            job,_=service.jobs.submit(session,{'request':args,'profile':profile(root,store,gateway)},'ui:'+uuid.uuid4().hex)
            st.session_state['ws_pending_job']=job['id'];st.rerun()
        except (ValueError,RuntimeError,OSError) as exc:st.error(error_message(exc))
        return
    with st.status('正在理解问题…', expanded=False) as status:
        def progress(stage):
            if stage.startswith('analysis:'): text = '正在分析文献 ' + stage.split(':')[1] + '…'
            else: text = {'memory_snapshot': '正在衔接历史分析…', 'planner': '已理解问题，准备查找原文…',
                          'retrieval': '已找到候选证据，正在阅读…', 'synthesis': '正在核对回答与引用…',
                          'initial_verification': '正在检查证据是否充分…', 'verification': '已完成引用核查',
                          'initial_coverage':'正在检查是否答全问题…','final_coverage':'正在复核最终答案的完整性…',
                          'answer_repair_retrieval': '正在补充缺少的证据…', 'answer_repair_synthesis': '正在整理补充后的回答…'}.get(stage, '正在分析…')
            status.update(label=text)
        try:
            result = Workspace(root, store, Gateway(root, store, model, verifier_model=verifier_model), progress=progress).run(session, question, mode, rerank, task, resume=resume)
            status.update(label='分析已完成', state='complete')
            st.session_state['workspace_result_' + session] = result
            st.rerun()
        except (ValueError, RuntimeError, OSError) as exc:
            status.update(label='本次分析暂未完成', state='error', expanded=True)
            st.error(error_message(exc))


@st.cache_resource
def background_service(root):
    service=JobService(Path(root),gateway_factory=lambda *a,**k:Gateway(*a,**k))
    service.start()
    return service


@st.fragment(run_every=2)
def background_jobs_view(root,store,session):
    jobs=JobStore(store);rows=jobs.for_session(session)
    if not rows:return
    running=any(r['state'] in ('queued','running') for r in rows)
    if running:background_service(str(root))
    # A timed fragment recreates expander defaults. Collapsing it as a job
    # finishes can hide its result button during the user's click.
    with st.container(border=True):
        st.markdown('**后台分析进度**')
        labels={'queued':'等待执行','running':'正在分析','succeeded':'分析完成','failed':'暂未完成','cancelled':'已停止'}
        for index,row in enumerate(rows):
            st.write(str(index+1)+' · '+plain(row['input']['request']['question'])[:100]+' · '+labels[row['state']])
            if row['state']=='succeeded':
                if st.button('查看后台回答',key='ws_job_result_'+row['id']):
                    st.session_state['workspace_result_'+session]=store.task(row['task_id'])['result'];st.rerun()
            elif row['state'] in ('queued','running'):
                if st.button('停止这次后台分析',key='ws_job_cancel_'+row['id']):jobs.cancel(row['id']);st.rerun()
            elif row['state'] in ('failed','cancelled'):
                if row.get('error'):st.warning(error_message(row['error']))
                if st.button('恢复这次后台分析',key='ws_job_resume_'+row['id']):
                    try:jobs.resume(row['id']);background_service(str(root));st.rerun()
                    except ValueError as exc:st.warning(error_message(exc))
        st.caption('后台任务保存在本地。刷新后选择同一阅读会话即可找回；停止请求会在当前服务调用结束后生效。')
    pending=st.session_state.get('ws_pending_job')
    match=next((r for r in rows if r['id']==pending),None)
    if match and match['state'] in ('succeeded','failed','cancelled'):
        st.session_state.pop('ws_pending_job',None)
        if match['state']=='succeeded':st.session_state['workspace_result_'+session]=store.task(match['task_id'])['result']
        st.rerun()


def result_view(root, store, result, names):
    st.subheader(plain(result['question']))
    scope = result.get('effective_scope') or []
    st.caption('本轮实际阅读：' + '、'.join('文献' + p for p in scope))
    answer_view(result, names)
    if result.get('coverage',{}).get('missing_requests'):
        st.warning('自动检查提示可能仍需补充：'+'；'.join(result['coverage']['missing_requests']))
    if result.get('coverage',{}).get('review_requests'):
        st.info('以下提问的覆盖情况待复核：'+'；'.join(result['coverage']['review_requests']))
    if result.get('coverage',{}).get('bounded_requests'):
        st.caption('自动检查：已覆盖可确定的信息，并保留了证据边界。')
    if store.corrected_result(result).get('correction_notice'):
        st.warning('这份历史回答有结论被标记为不支持，相关结论已退出后续记忆。原始报告仍保留供核对。')
    if result.get('matrix'):
        with st.expander('展开逐篇比较', expanded=False):
            rows = [{'文献': names.get(row['paper_id'], row['paper_id']), '分析维度': f.get('field') or '结论', '原文支持的内容': plain(f['text'])}
                    for row in result['matrix'] for f in row.get('fields', [])]
            if rows: st.dataframe(rows, hide_index=True, width='stretch')
            for row in result['matrix']:
                if row.get('missing_fields'):
                    st.caption('文献' + row['paper_id'] + ' 尚未找到完整证据的维度：' + '、'.join(row['missing_fields']))
    evidence = result.get('evidence', [])
    if evidence:
        with st.expander('核对原文与引用', expanded=False):
            stats = index_status(root)
            current = store.result_current(result, stats['fingerprint'], stats['document_versions']) and not stats.get('unavailable')
            if not current: st.warning('原文版本已变化或无法核对。这里保留历史证据文字；请重新分析后再对照当前PDF。')
            i = st.selectbox('选择引用', list(range(len(evidence))), format_func=lambda n: f"[{n+1}] 文献{evidence[n]['paper_id']} · PDF第{evidence[n]['page']}页", key='ws_source_' + result['task_id'])
            e = evidence[i]
            st.markdown('**' + plain(names.get(e['paper_id'], e['title'])) + '**')
            left, right = st.columns(2)
            left.write(plain(e['text']))
            with right:
                if st.button('查看对应PDF原页', disabled=not current, key='ws_pdf_' + result['task_id']):
                    st.session_state['ws_source_preview'] = (result['task_id'], i)
                if current and st.session_state.get('ws_source_preview') == (result['task_id'], i):
                    try: st.image(page_preview(root, e['paper_id'], e['page']), caption='PDF第' + str(e['page']) + '页')
                    except (ValueError, RuntimeError, OSError) as exc: st.warning(error_message(exc))
    a, b = st.columns(2)
    a.download_button('下载阅读报告', report_html(result, names), '文献阅读报告.html', 'text/html', width='stretch')
    if b.button('反馈或评估这次回答', key='ws_to_review_' + result['task_id'], width='stretch'):
        st.session_state['_ws_review_task'] = result['task_id']
        navigate('反馈与评估')
    with st.expander('本次分析概况', expanded=False):
        config=result.get('model_configuration',{})
        if config:
            labels={'qwen-plus':'通义千问 Plus','qwen-turbo':'通义千问 Turbo','qwen4-max':'通义千问 Max'}
            st.caption('本次配置：回答 '+labels.get(config.get('generation_model'),config.get('generation_model','未知'))+'；核查 '+labels.get(config.get('verification_model'),config.get('verification_model','未知')))
        calls = result.get('model_calls', [])
        a, b, c = st.columns(3)
        a.metric('有效运行时间', f"{result.get('elapsed_ms', 0) / 1000:.1f} 秒")
        b.metric('服务请求', len(calls))
        c.metric('已报告词元用量', sum(x.get('usage', {}).get('total_tokens', 0) for x in calls))
        st.caption('仅统计服务已报告的用量；失败请求可能有未报告用量。模型核查仍需结合原文判断。')
        stages = {'memory_snapshot': '衔接记忆', 'planner': '理解问题', 'retrieval': '查找证据', 'synthesis': '整理回答',
                  'initial_verification': '初次核查', 'verification': '完成核查', 'failed': '暂时中断',
                  'answer_repair_retrieval': '补充证据', 'answer_repair_synthesis': '更新回答'}
        st.dataframe([{'步骤': '阅读文献' + t['stage'].split(':')[1] if t['stage'].startswith('analysis:') else stages.get(t['stage'], '处理任务'), '累计运行秒数': round(t.get('elapsed_ms', 0) / 1000, 1)} for t in result.get('trace', [])], hide_index=True, width='stretch')


def render_analysis(root, store, papers, labels):
    names = {p['id']: p['title'] for p in papers}
    st.title('分析与对话')
    st.caption('先确认这次阅读的文献范围，再提问、比较或继续追问。')
    sessions = store.sessions()
    session_names = {s['id']: session_label(s) for s in sessions}
    if 'ws_session' not in st.session_state:
        active = st.session_state.get('ws_active_session')
        st.session_state['ws_session'] = active if active in session_names else None
    elif st.session_state.get('ws_session') not in session_names:
        st.session_state['ws_session'] = None
    session = st.selectbox('阅读会话', [None] + list(session_names), format_func=lambda x: '＋ 新建一次分析' if x is None else session_names[x], key='ws_session', placeholder='新建一次分析，或选择已有会话')
    st.session_state['ws_active_session'] = session
    if session is None:
        create_session_form(store, names, labels)
        return
    scope = store.session_scope(session) or []
    st.markdown('**允许阅读 ' + str(len(scope)) + ' 篇文献**　·　' + labels.get(store.session_topic(session), '仅衔接本次对话'))
    with st.expander('查看范围与会话管理', expanded=False):
        for p in scope: st.write(paper_label(p, names))
        st.caption('范围创建后固定。修改分类、加入新文献或扩大范围时，请新建分析。可在提问中说“只看第二篇”或“全部但不包括文献2”。')
        if st.button('以这些文献新建分析'):
            st.session_state['ws_draft_papers'] = scope
            st.session_state['_ws_next_session'] = None
            navigate('分析与对话')
        confirm = st.checkbox('确认删除此会话及它的分析记忆', key='ws_delete_ack_' + session)
        if st.button('删除此会话', disabled=not confirm):
            try:
                store.delete_session(session)
                st.session_state.pop('workspace_result_' + session, None)
                st.session_state['_ws_next_session'] = None
                navigate('分析与对话')
            except RuntimeError as exc: st.warning(error_message(exc))
    mode, model, verifier_model, rerank = analysis_settings(root)
    st.checkbox('后台执行，可刷新后找回结果',value=False,key='ws_background',help='适合较长的比较或报告。执行进度、结果和检查点会保存到本地。')
    background_jobs_view(root,store,session)
    task = st.selectbox('这次想做什么', list(TASKS), format_func=TASKS.get, key='ws_task_type')
    tasks = store.tasks(session)
    result_key = 'workspace_result_' + session
    if result_key not in st.session_state:
        completed = next((t for t in tasks if t['status'] == 'completed'), None)
        if completed: st.session_state[result_key] = store.task(completed['id'])['result']
    if tasks:
        with st.expander('历史回答与未完成任务', expanded=False):
            if len(tasks) > 20: st.caption('这里显示最近20条；更早的分析可在“记忆与偏好”中查找。')
            for t in tasks[:20]:
                record = store.task(t['id'])
                st.markdown('**' + plain(record['request'].get('question') or record['result'].get('question', '阅读任务')) + '**')
                if t['status'] == 'completed':
                    if st.button('查看这次回答', key='ws_history_' + t['id']):
                        st.session_state[result_key] = record['result']
                        st.rerun()
                else:
                    st.caption('未完成的步骤可以恢复；旧版本或文献变化后的任务需要重新提交。')
                    if st.button('继续未完成的分析', key='ws_resume_' + t['id']):
                        request = record['request']
                        execute(root, store, session, request['question'], request['mode'], request.get('model', model), request['rerank'], request['requested'], t['id'], verifier_model=request.get('model_configuration',{}).get('verification_model'))
    if result_key in st.session_state:
        result_view(root, store, st.session_state[result_key], names)
    else:
        st.info('已经准备好。可以问“这篇文献的核心问题与主要结论是什么”，也可以选择多篇比较。')
    st.caption('提问会使用已配置的模型服务，并发送问题、相关历史和原文片段；导入与分类在本地完成。')
    question = st.chat_input('向这些文献提问，或继续追问…', key='ws_chat')
    if question: execute(root, store, session, question, mode, model, rerank, task, verifier_model=verifier_model)
