"""Versioned user requirements and unfinished work; never a source of paper facts."""
import hashlib,json,re
from datetime import datetime,timezone

SCHEMA='''CREATE TABLE IF NOT EXISTS research_states(
session TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,revision INTEGER NOT NULL,data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_events(
id INTEGER PRIMARY KEY AUTOINCREMENT,session TEXT REFERENCES sessions(id) ON DELETE CASCADE,
source TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,created TEXT NOT NULL,UNIQUE(session,source,kind));'''

def timestamp():return datetime.now(timezone.utc).isoformat()
def fresh(topic=''):
    return {'topic':topic,'goal':None,'conditions':{},'rejected_options':[],
            'focus':[],'document_versions':{},'open_items':[],'last_question':'','revision':0}

def explicit_updates(question):
    """Conservative commands only. Free-form requirements can also be edited in UI."""
    updates=[]
    default_lifetime='turn' if re.search(r'本次|这次|这一轮|本轮',question[:16]) else 'session'
    for clause in re.split(r'[，,。；;\n]',question):
        clause=clause.strip()
        if not clause or re.search(r'[？?]|能否|是否|是不是|吗$',clause):continue
        if not re.match(r'^(?:现在|接下来|本次|这次|本轮|以后|只|仅|先|暂|改为|我(?:现在|希望|要求|想))',clause):continue
        lifetime='turn' if re.search(r'本次|这次|这一轮|本轮',clause) else ('session' if re.search(r'以后|今后|接下来',clause) else default_lifetime)
        option=re.search(r'(?:不考虑|不采用|不使用|不用|排除)([^，。；？?]{1,80})',clause)
        allow=re.search(r'(?:恢复考虑|可以考虑|重新考虑|允许使用|允许采用)([^，。；？?]{1,80})',clause)
        if option or allow:
            target=re.split(r'因为|原因是|：|:',(option or allow).group(1))[0].strip().rstrip('了')
            updates.append({'key':'选项:'+target,'value':clause,'source_quote':clause,'lifetime':lifetime,
                            'option':target,'kind':'rejected_option' if option else 'allowed_option'})
            continue
        if re.search(r'(?:只|仅)(?:讨论|考虑|分析|看|关注|研究)?.{0,8}体外',clause) and not re.search(r'不是只|不要只|并非只',clause):
            updates.append({'key':'研究环境','value':'仅讨论体外条件','source_quote':clause,'lifetime':lifetime})
        elif re.search(r'(?:只|仅)(?:讨论|考虑|分析|看|关注|研究)?.{0,8}体内',clause) and not re.search(r'不是只|不要只|并非只',clause):
            updates.append({'key':'研究环境','value':'仅讨论体内条件','source_quote':clause,'lifetime':lifetime})
        elif re.search(r'^(?:现在|接下来|以后|本次|这次|本轮)?(?:先|暂时|暂)?(?:不要|不考虑|不采用|不使用|排除|只看|只讨论)',clause):
            key='限制-'+hashlib.sha256(clause.encode()).hexdigest()[:10]
            updates.append({'key':key,'value':clause,'source_quote':clause,'lifetime':lifetime})
    goal=re.search(r'(?:我的目标是|本次目标是|研究目标是|目标改为)[：:\s]*(.{2,400})',question)
    return updates,goal.group(1) if goal else None

def update_only(question,updates,has_history):
    if not updates or not has_history:return False
    return (len(question)<=250 and not re.search(r'[？?]|什么|怎样|如何|多少|比较|整理|推荐|说明|解释|概括|提出|生成|查询|分析一下',question)
            and bool(re.match(r'^(?:现在|接下来|本次|这次|本轮|以后|改为|先不|暂)',question.strip())))

def augment_question(question,state):
    if not re.search(r'没答完|未完成|没完成|漏答|继续补|补上.{0,8}(?:遗漏|缺口)|补齐.{0,8}(?:遗漏|缺口)',question):return question,[]
    items=state.get('open_items',[])
    if not items:return question,[]
    latest=items[-1]['source_task'];items=[i for i in items if i['source_task']==latest][-6:]
    quotes=list(dict.fromkeys(i['request_quote'] for i in items))
    return question+'\n\n用户此前尚未完成的要求（原始提问原话，仅作任务条件）：\n'+'\n'.join(quotes),[i['id'] for i in items]

def compact_state(state):
    return {'goal':(state.get('goal') or {}).get('value','')[:400],
            'conditions':[{'key':v['key'],'value':v['value'][:200],'lifetime':v['lifetime']} for v in list(state['conditions'].values())[-8:]],
            'rejected_options':[r['value'][:150] for r in state['rejected_options'][-4:]],
            'open_items':[{'request_quote':r['request_quote'][:250],'requirement':r['requirement'][:180]} for r in state['open_items'][-4:]],
            'role':'user requirements and pending work; never evidence for paper facts'}


class ResearchMemory:
    def __init__(self,store):self.store=store
    def _load(self,db,session):
        topic=db.execute('SELECT topic FROM sessions WHERE id=?',(session,)).fetchone()
        if not topic:raise ValueError('会话不存在')
        row=db.execute('SELECT revision,data FROM research_states WHERE session=?',(session,)).fetchone()
        data=json.loads(row['data']) if row else fresh(topic[0])
        if data['topic']!=topic[0]:data=fresh(topic[0])
        data['revision']=row['revision'] if row else 0
        return data
    def _save(self,db,session,data,source,kind,payload):
        exists=db.execute('SELECT 1 FROM research_events WHERE session=? AND source=? AND kind=?',(session,source,kind)).fetchone()
        if exists:return False
        data['revision']+=1
        db.execute('INSERT OR REPLACE INTO research_states VALUES(?,?,?)',(session,data['revision'],json.dumps(data,ensure_ascii=False)))
        db.execute('INSERT INTO research_events(session,source,kind,payload,created) VALUES(?,?,?,?,?)',
                   (session,source,kind,json.dumps(payload,ensure_ascii=False),timestamp()))
        return True
    def context(self,session,versions=None,scope=None):
        with self.store.db() as db:
            data=self._load(db,session)
            allowed=set(scope) if scope is not None else None
            data['open_items']=[i for i in data['open_items'] if
                (allowed is None or set(i['scope'])<=allowed) and
                (versions is None or all(versions.get(p)==v for p,v in i.get('document_versions',{}).items()))]
            if versions is not None and any(versions.get(p)!=v for p,v in data['document_versions'].items()):data['focus']=[]
            return data
    def apply_input(self,session,question,task):
        updates,goal=explicit_updates(question)
        with self.store.db() as db:
            data=self._load(db,session)
            if db.execute('SELECT 1 FROM research_events WHERE session=? AND source=? AND kind=?',(session,task,'user_input')).fetchone():return data
            restored={}
            for k,v in data['conditions'].items():
                if v['lifetime']!='turn' or v['source_task']==task:restored[k]=v
                elif v.get('shadowed_condition'):restored[k]=v['shadowed_condition']
            data['conditions']=restored
            data['rejected_options']=[v for v in data['rejected_options'] if not v.get('option')]+[v for v in restored.values() if v.get('kind')=='rejected_option']
            for update in updates:
                if update['source_quote'] not in question:raise ValueError('记忆更新缺少用户原话')
                old=data['conditions'].get(update['key'])
                data['conditions'][update['key']]={**update,'source_task':task,'updated':timestamp(),'origin':'user_requirement'}
                if old and update['lifetime']=='turn':data['conditions'][update['key']]['shadowed_condition']=old.get('shadowed_condition',old)
                if update.get('option'):
                    data['rejected_options']=[v for v in data['rejected_options'] if v.get('option')!=update['option']]
                    if update['kind']=='rejected_option':data['rejected_options'].append(data['conditions'][update['key']])
            if len(data['conditions'])>8:raise ValueError('有效研究限制超过8条，请在任务卡中合并或清理后重试。')
            data['rejected_options']=data['rejected_options'][-8:]
            if goal:data['goal']={'value':goal,'source_quote':question[:1000],'source_task':task,'updated':timestamp(),'origin':'user_requirement'}
            self._save(db,session,data,task,'user_input',{'updates':updates,'goal':goal})
            return data
    def replace_user_card(self,session,goal,conditions,rejected,source):
        if any(len(x)>2000 for x in (goal,conditions,rejected)):raise ValueError('任务记忆每项最多2000字符')
        if len([x for x in conditions.splitlines() if x.strip()])>8 or len([x for x in rejected.splitlines() if x.strip()])>8:raise ValueError('请将持续条件、暂不采用方案分别合并为8条以内。')
        with self.store.session_lock(session),self.store.db() as db:
            data=self._load(db,session);updated=timestamp()
            data['goal']={'value':goal.strip(),'source_quote':goal.strip(),'updated':updated,'origin':'user_requirement'} if goal.strip() else None
            data['conditions']={f'用户条件{i+1}':{'key':f'用户条件{i+1}','value':line.strip(),'source_quote':line.strip(),
                'lifetime':'session','source_task':source,'updated':updated,'origin':'user_requirement'}
                for i,line in enumerate(conditions.splitlines()[:12]) if line.strip()}
            data['rejected_options']=[{'value':line.strip(),'source_quote':line.strip(),'updated':updated,'origin':'user_requirement'} for line in rejected.splitlines()[:8] if line.strip()]
            self._save(db,session,data,source,'user_card',{'explicit_user_edit':True})
    def record_result(self,db,session,task,result):
        data=self._load(db,session)
        if result.get('memory_update_only'):
            data.update(focus=result.get('effective_scope',[]),document_versions=result.get('document_versions',{}))
            self._save(db,session,data,task,'task_result',{'memory_update_only':True})
            return
        data.update(focus=result.get('effective_scope',[]),document_versions=result.get('document_versions',{}),last_question=result['question'])
        if not data['goal']:data['goal']={'value':result['question'][:500],'source_quote':result['question'][:1000],'source_task':task,'origin':'user_request'}
        inherited=set(result.get('memory_info',{}).get('inherited_requirement_ids',[]))
        coverage=result.get('coverage',{})
        if coverage.get('complete'):data['open_items']=[i for i in data['open_items'] if i['id'] not in inherited]
        for row in coverage.get('requirements',[]):
            if row['status'] not in ('partial','missing','uncertain'):continue
            data['open_items'].append({'id':task+':'+row['id'],'source_task':task,'request_quote':row['request_quote'],
                'requirement':row['requirement'],'gap':row.get('gap',''),'status':row['status'],
                'scope':result.get('effective_scope',[]),'document_versions':result.get('document_versions',{}),'updated':timestamp(),
                'origin':'uncompleted_user_request; not_a_paper_fact'})
        data['open_items']=data['open_items'][-12:]
        self._save(db,session,data,task,'task_result',{'inherited':list(inherited),'complete':coverage.get('complete')})
    def record_correction(self,db,session,task,result,source):
        data=self._load(db,session)
        data['open_items'].append({'id':source,'source_task':task,'request_quote':result['question'][:500],
            'requirement':'重新核对被标记为证据不支持的原问题','gap':'用户已撤销部分结论，应重新检索原文，纠正说明本身不是论文证据。',
            'status':'uncertain','scope':result.get('effective_scope',[]),'document_versions':result.get('document_versions',{}),
            'origin':'user_correction_requires_recheck','updated':timestamp()})
        data['open_items']=data['open_items'][-12:]
        self._save(db,session,data,source,'correction',{'task':task})
