"""Validated task composition, separate from the action to clarify or proceed."""
import re

TASK_TYPES=('qa','compare','report','gaps')
TASK_NAMES={'qa':'回答具体问题','compare':'跨文献比较','report':'整理阅读报告','gaps':'提出待验证研究问题'}

PLANNING_RULES='''任务类别与处理动作分开：task只能是qa/compare/report/gaps；decision只能是proceed/clarify。clarification不是任务类别。
qa回答具体文献事实或解释；compare对照多篇论文；report把已有证据组织成完整报告、阅读卡片或汇报；gaps提出新的待验证问题/假设。
只解释论文中的比较实验，或整理作者已有局限，不等于要求跨篇比较或新研究。不要被否定的任务词误导。
主任务遵循用户明确的最终交付/主要目标：先比较再写报告，主任务report；先比较再提出研究问题且重点是后续研究，主任务gaps。
复合请求不能只保留主任务。subtasks按需要的先后顺序列出每项明确要求，包括具体问题、比较、报告和后续研究；不要把报告常规背景方法章节无故拆成新意图。
每项为 {"id":"S1","task":"qa|compare|report|gaps","request_quote":"逐字摘录本轮用户原话中的连续片段","depends_on":[]}；后项可引用前项id。最多8项，不虚构用户没有要求的任务。
子任务只能说明要做什么，不能预填论文结论或假设实验已做。报告和新建议不相互替代；需要两条建议时保留该数量要求的原话。
“报告正文必须逐项比较”仍明确要求compare和report；“报告中必须单独回答某个具体问题”仍要求qa和report，不能用一个笼统report节点吞掉明确动作。单纯逐篇阅读/浏览是获取证据的内部过程，不是用户额外提出的qa任务；只有具体事实问题或解释请求才单列qa。
只问一句普通问题也提供一项。指代追问可引用实际history中的用户原话，但不得添加未来对话或其他背景。
需要用户补必要目标/条件时decision=clarify，并说明clarification与clarification_fields；此时task仅作为暂定类别，未知则qa，不执行任务。
无法知道分析目标/选择标准时应澄清；用户只是没有提供论文中的方法、术语或结果，应检索原文而不是要求用户补答。
能先解释原文依据与迁移边界时不要因缺少个人设备或产品详情拒绝整个请求。只是概念性的研究假设不要求先给个人全部实验参数。
不需澄清时decision=proceed，clarification为空。不要用task=clarification或额外新类别。'''

def explicit_deliverable(question):
    """Only explicit delivery phrases, not mentions of a report as source data."""
    candidates=[]
    pattern=r'(最终(?:我要|要|交付|需要(?:的是)?)|主要(?:交付|目标|任务|是)|重点(?:是|在)|我需要|我想要)([^，,。！？\n:：;；]{1,55})'
    for match in re.finditer(pattern,question):
        marker,phrase=match.groups();phrase=phrase.strip().strip('“”「」\"')
        if re.search(r'不要|不需要|不想|不是|无需|不必',marker+phrase):continue
        task=None
        if re.search(r'(?:报告|汇报材料|阅读笔记|研究档案)$',phrase):task='report'
        elif re.search(r'(?:后续研究|研究方向(?:清单)?|研究问题(?:清单)?|研究提案|假设(?:清单)?)$',phrase):task='gaps'
        if task:candidates.append((0 if marker in ('我需要','我想要') else 1,match.start(),task))
    return max(candidates)[2] if candidates else None

def normalize_contract(plan,question,history,requested='auto',scope_size=None):
    """Validate a native DAG; transparently migrate legacy single-task responses."""
    if not isinstance(plan.get('clarification',''),str):raise ValueError('澄清信息必须为字符串')
    raw=plan.get('task')
    if raw=='clarification' and (plan.get('decision')=='clarify' or bool(plan.get('clarification'))):
        plan['task']='qa'
        plan['decision']='proceed' if plan.get('clarification_subject')=='literature' else 'clarify'
        plan['contract_migration']='clarification_is_an_action_not_a_fifth_task'
    if requested!='auto':plan['task']=requested
    decision=plan.get('decision')
    if decision is None:decision='clarify' if plan.get('clarification','').strip() else 'proceed'
    if decision not in ('proceed','clarify'):raise ValueError('处理动作只能为proceed或clarify')
    if plan.get('clarification_subject')=='literature':decision='proceed'
    elif plan.get('clarification','').strip():decision='clarify'
    plan['decision']=decision
    native='subtasks' in plan
    steps=plan.get('subtasks')
    if not native:
        steps=[] if decision=='clarify' else [{'id':'S1','task':plan.get('task'),'request_quote':question[:500],'depends_on':[]}]
    if not isinstance(steps,list) or len(steps)>8 or (decision=='proceed' and not steps):
        raise ValueError('可执行计划需要1至8个子任务')
    anchors=[question]+[t.get('question','') for t in history.get('recent_turns',[])]
    seen=set()
    for step in steps:
        if not isinstance(step,dict) or set(step)!={'id','task','request_quote','depends_on'}:raise ValueError('子任务字段无效')
        key=step['id'];quote=step['request_quote'];deps=step['depends_on']
        if not isinstance(key,str) or not re.fullmatch(r'S[1-8]',key) or key in seen:raise ValueError('子任务编号无效或重复')
        if step['task'] not in TASK_TYPES:raise ValueError('子任务类别无效')
        if not isinstance(quote,str) or not 2<=len(quote)<=500 or not any(quote in a for a in anchors):raise ValueError('子任务必须锚定实际用户原话')
        if not isinstance(deps,list) or len(deps)!=len(set(deps)) or any(not isinstance(d,str) or d not in seen for d in deps):
            raise ValueError('子任务依赖只能引用前面已有的任务，禁止循环')
        seen.add(key)
    if native and decision=='proceed' and requested=='auto' and plan.get('task') not in {s['task'] for s in steps}:
        raise ValueError('主交付必须包含在子任务计划中')
    if native and decision=='proceed':
        present={s['task'] for s in steps}
        delivery=explicit_deliverable(question)
        if delivery and delivery not in present:raise ValueError('用户明示的交付'+delivery+'被计划遗漏；不得在问题重写中删掉原始交付')
        if delivery and requested=='auto' and plan.get('task')!=delivery:raise ValueError('主任务应遵循用户明示交付'+delivery+'；其余要求保留为子任务')
        # Conservative omission checks, never programmatically fabricate steps.
        # Negated commands and quoted descriptions are not positive requests.
        for clause in re.split(r'[，,；;。！？\n]',question):
            if re.search(r'不用|不需要|不要|无需|不必|不做|不能|不想|不是',clause):continue
            if scope_size is not None and scope_size>=2 and re.search(r'逐项比较|作比较|(?:先|再|请|然后|并)\s*(?:逐项)?(?:比较|对照)',clause) and 'compare' not in present:
                raise ValueError('用户明确要求比较，子任务中缺少compare；与报告交付分别保留')
            if re.search(r'先回答|先查明|先查清|单独回答|必须先回答',clause) and 'qa' not in present:
                raise ValueError('用户明确要求单独回答具体问题，子任务中缺少qa')
        for step in steps:
            if step['task']=='qa' and re.match(r'^(?:先|再|请|然后)?(?:逐篇)?(?:阅读|通读|浏览|看完)',step['request_quote']) and not re.search(r'回答|说明|解释|查明|什么|多少|怎样|如何|哪|\?',step['request_quote']):
                raise ValueError('单纯阅读是内部准备，不是独立qa交付；请合并到相应任务并修正依赖')
    plan['subtasks']=steps;plan['native_subtasks']=native
    plan['planning_contract_version']=2 if native else 1
    if decision=='clarify' and not plan.get('clarification','').strip():
        plan['clarification']='请补充本次需要解决的问题或必要条件。'

def planned_tasks(plan):
    return list(dict.fromkeys([s['task'] for s in plan.get('subtasks',[])]+[plan['task']]))

def structured_task(plan):return any(t!='qa' for t in planned_tasks(plan))

def compound_contract(plan,question):
    """Preserve task clauses in completeness checks, without labeling facts as true."""
    if not plan.get('native_subtasks') or len(set(planned_tasks(plan)))<2:return None
    rows=[]
    for step in plan['subtasks']:
        quote=step['request_quote']
        rows.append({'id':'R'+str(len(rows)+1),'request_quote':quote if quote in question else question[:500],
                     'requirement':TASK_NAMES[step['task']]+'：'+quote[:150]})
    return rows

def load_task_skills(root,plan):
    texts=[]
    for task in planned_tasks(plan):
        texts.append('本轮任务规范：'+TASK_NAMES[task]+'\n'+(root/'skills'/(task+'.md')).read_text(encoding='utf-8'))
    return '\n\n'.join(texts)
