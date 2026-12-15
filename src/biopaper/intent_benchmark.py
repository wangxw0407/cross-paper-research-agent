"""Routing benchmark data validation, safe inputs, and deterministic scoring.

No reference label is needed by the production planner adapter. No model judge is
used for task scores; answer correctness is outside this benchmark.
"""
from __future__ import annotations
import copy,hashlib,json,math,re,unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

TASKS=('qa','compare','report','gaps')
MODEL_FIELDS=('question','history','preferences','selected_papers')
def read_json(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def read_inputs(folder,split):
    if split not in ('development','heldout'):raise ValueError('Unknown split')
    return [json.loads(line) for line in (Path(folder)/(split+'.inputs.jsonl')).read_text(encoding='utf-8').splitlines() if line.strip()]
def model_inputs(row):
    """Positive allowlist: IDs, split, strata, annotation fields never reach models."""
    return copy.deepcopy({key:row[key] for key in MODEL_FIELDS})
def normalized(text):return re.sub(r'\s+','',unicodedata.normalize('NFKC',text)).casefold()

def validate_suite(folder):
    folder=Path(folder);issues=[];protocol=read_json(folder/'protocol.json');frozen=read_json(folder/'freeze.json')
    for name,digest in frozen['sha256'].items():
        path=folder/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:issues.append('Changed frozen file: '+name)
    if issues:return {'valid':False,'issues':issues,'api_calls':0}
    catalog=read_json(folder/'catalog.json')['documents'];all_rows=[];all_labels={};families={};counts={};primary={};strata={}
    for split in ('development','heldout'):
        rows=read_inputs(folder,split);labels=read_json(folder/(split+'.labels.json'))
        counts[split]=len(rows);primary[split]=dict(Counter(labels[r['id']]['primary_task'] for r in rows if labels[r['id']]['score_primary']))
        strata[split]=dict(Counter(r['stratum'] for r in rows))
        if len(rows)!=protocol['split_counts'][split]:issues.append('Split count mismatch: '+split)
        if set(labels)!={r['id'] for r in rows}:issues.append('Input/reference ID mismatch: '+split)
        for row in rows:
            label=labels[row['id']];cid=row['id'];base=set(row['selected_papers']);h=row['history']
            if row['split']!=split or label['split']!=split or row['family_id']!=label['family_id']:issues.append(cid+': partition metadata mismatch')
            if row['family_id'] in families and families[row['family_id']]!=split:issues.append(cid+': family crosses splits')
            families[row['family_id']]=split
            if not row['question'].strip() or len(row['question'])>6000:issues.append(cid+': invalid question')
            if not base or not base<=set(catalog):issues.append(cid+': unknown selected document')
            if h.get('focus') and not set(h['focus'])<=base:issues.append(cid+': history focus leaves scope')
            if bool(h.get('recent_turns'))!=row['synthetic_history_fixture']:issues.append(cid+': history provenance mismatch')
            if any(not set(t['scope'])<=base for t in h.get('recent_turns',[])):issues.append(cid+': prior scope leaves session')
            if label['primary_task'] is not None and label['primary_task'] not in TASKS:issues.append(cid+': invalid primary task')
            if label['score_primary'] and (label['primary_task'] is None or label['decision']!='proceed'):issues.append(cid+': invalid classification denominator')
            intents=label['required_intents']
            if len(intents)!=len(set(intents)) or not set(intents)<=set(TASKS):issues.append(cid+': invalid required intent set')
            if label['primary_task'] is not None and label['primary_task'] not in intents:issues.append(cid+': primary missing from intent set')
            if (row['stratum']=='compound')!=(len(intents)>1):issues.append(cid+': compound tag mismatch')
            if label['decision']=='proceed' and (not label['scope'] or not set(label['scope'])<=base):issues.append(cid+': invalid expected scope')
            if label['decision']!='proceed' and label['scope'] is not None:issues.append(cid+': blocked request must not invent a resolved scope')
            if not label['rationale'].strip():issues.append(cid+': missing annotation rationale')
            for req in label.get('requirements',[]):
                if req['request_quote'] not in row['question'] or req['task'] not in intents:issues.append(cid+': invalid subtask anchor')
            payload=model_inputs(row)
            if set(payload)!=set(MODEL_FIELDS):issues.append(cid+': model input allowlist failed')
        all_rows+=rows;all_labels.update(labels)
    if len({r['id'] for r in all_rows})!=len(all_rows):issues.append('Duplicate case IDs')
    signatures=[json.dumps(model_inputs(r),sort_keys=True,ensure_ascii=False) for r in all_rows]
    if len(set(signatures))!=len(signatures):issues.append('Duplicate full model inputs')
    # Review obvious near-paraphrases across the split, not just exact duplicates.
    near=[]
    dev=[r for r in all_rows if r['split']=='development'];held=[r for r in all_rows if r['split']=='heldout']
    for a in dev:
        for b in held:
            ratio=SequenceMatcher(None,normalized(a['question']),normalized(b['question'])).ratio()
            if ratio>=.88:near.append({'development':a['id'],'heldout':b['id'],'ratio':round(ratio,4)})
    if near:issues.append('Cross-split near duplicates require review')
    return {'valid':not issues,'issues':issues,'cases':len(all_rows),'families':len(families),'splits':counts,
            'strata':strata,'primary_scored_counts':primary,'near_duplicate_threshold':.88,'near_duplicate_pairs':near,
            'reference_labels_independently_human_reviewed':False,'api_calls':0}

def scope_exception(exc):
    text=str(exc)
    return 'reject_scope' if any(t in text for t in ('范围外','序号不在','排除后没有')) else 'clarify'

def current_planner(row,catalog,gateway):
    """Exercise existing planner + deterministic guards; never retrieve or answer.

    Synthetic memory is supplied explicitly; full-library recall, semantic source
    discovery and answer quality are not tested here. Production code is unmodified.
    """
    from biopaper.workspace_engine import plan_task,planner_memory,MAX_ANALYSIS_PAPERS
    from biopaper.scope_rules import resolve_turn_scope,uses_context_reference
    from biopaper.task_planning import planned_tasks,structured_task
    data=model_inputs(row);question=data['question'];base=set(data['selected_papers'])
    names={p:[v['title']]+v['aliases'] for p,v in catalog.items()}
    try:
        if not uses_context_reference(question):
            resolve_turn_scope(question,base,None,paper_names=names)
    except ValueError as exc:
        return {'execution':'completed','decision':scope_exception(exc),'task':None,'tasks':[],
                'scope':[],'native_subtask_output':False,'guard_stage':'before_planner','message':str(exc)}
    history=planner_memory(data['history'],[])
    plan=plan_task(question,history,data['preferences'],data['selected_papers'],gateway,'auto')
    try:
        scope=resolve_turn_scope(question,base,history['focus'],plan.get('paper_ids'),names)
    except ValueError as exc:
        return {'execution':'completed','decision':scope_exception(exc),'task':plan['task'],'tasks':[plan['task']],
                'scope':[],'native_subtask_output':bool(plan.get('native_subtasks')),'guard_stage':'after_planner','message':str(exc),'plan':plan}
    compare_missing='compare' in planned_tasks(plan) and len(scope)<2
    over_limit=structured_task(plan) and len(scope)>MAX_ANALYSIS_PAPERS
    decision='clarify' if plan.get('clarification') or compare_missing or over_limit else 'proceed'
    return {'execution':'completed','decision':decision,'task':plan['task'],'tasks':planned_tasks(plan),
            'scope':scope,'native_subtask_output':bool(plan.get('native_subtasks')),'guard_stage':'planner_and_scope','plan':plan,
            'adapter_note':'Native validated subtasks when present; legacy single-task fallback explicitly marked.'}

def score_predictions(inputs,labels,predictions):
    by={r['case_id']:r for r in predictions}
    if len(by)!=len(predictions):raise ValueError('Duplicate prediction ID')
    if set(by)!={r['id'] for r in inputs}:raise ValueError('Predictions must cover exactly the requested input IDs')
    rows=[];matrix={t:{p:0 for p in TASKS+('_invalid_',)} for t in TASKS};counts=Counter()
    for data in inputs:
        cid=data['id'];gold=labels[cid];pred=by[cid];ok=pred.get('execution')=='completed'
        task=pred.get('task') if ok and pred.get('task') in TASKS else '_invalid_'
        actual=set(pred.get('tasks',[])) if ok else set()
        if not actual<=set(TASKS):raise ValueError('Prediction contains undefined task')
        expected=set(gold['required_intents']);decision=pred.get('decision') if ok else None
        if gold['score_primary']:matrix[gold['primary_task']][task]+=1
        counts['execution_completed']+=ok
        counts['decision_correct']+=decision==gold['decision']
        if gold['decision']=='proceed':
            counts['proceed_total']+=1
            counts['false_clarification']+=decision=='clarify'
            counts['scope_exact']+=ok and decision=='proceed' and set(pred.get('scope',[]))==set(gold['scope'])
        if gold['decision']=='clarify':
            counts['clarify_total']+=1;counts['clarify_recalled']+=decision=='clarify'
        if gold['decision']=='reject_scope':
            counts['reject_total']+=1;counts['reject_correct']+=decision=='reject_scope'
        if decision=='clarify':
            counts['clarify_predicted']+=1;counts['clarify_tp']+=gold['decision']=='clarify'
        if len(expected)>1:
            counts['compound_total']+=1;counts['compound_exact']+=actual==expected
            counts['compound_tp']+=len(actual&expected);counts['compound_fp']+=len(actual-expected);counts['compound_fn']+=len(expected-actual)
            counts['compound_native']+=bool(pred.get('native_subtask_output'))
        rows.append({'case_id':cid,'stratum':data['stratum'],'expected_task':gold['primary_task'],'task_scored':gold['score_primary'],
                     'actual_task':None if task=='_invalid_' else task,'primary_correct':task==gold['primary_task'] if gold['score_primary'] else None,
                     'expected_decision':gold['decision'],'actual_decision':decision,'decision_correct':decision==gold['decision'],
                     'expected_scope':gold['scope'],'actual_scope':pred.get('scope'),
                     'required_intents':sorted(expected),'represented_intents':sorted(actual),'execution':pred.get('execution'),
                     'annotation_rationale':gold['rationale']})
    div=lambda a,b:a/b if b else None
    per_class={};correct=0;total=0
    for task in TASKS:
        tp=matrix[task][task];fn=sum(matrix[task].values())-tp;fp=sum(matrix[t][task] for t in TASKS if t!=task)
        support=sum(matrix[task].values());correct+=tp;total+=support
        precision=div(tp,tp+fp);recall=div(tp,tp+fn);f1=div(2*tp,2*tp+fp+fn)
        per_class[task]={'support':support,'precision':precision or 0.,'recall':recall or 0.,'f1':f1 or 0.}
    latencies=sorted(r.get('elapsed_ms',0) for r in predictions if r.get('execution')=='completed')
    return {'rows':rows,'summary':{'cases':len(inputs),'execution_completed':counts['execution_completed'],
            'primary_task':{'correct':correct,'total':total,'accuracy':div(correct,total),
                'macro_f1':sum(v['f1'] for v in per_class.values())/len(TASKS),'per_class':per_class,'confusion_matrix':matrix},
            'decision_accuracy':div(counts['decision_correct'],len(inputs)),
            'false_clarification_rate':div(counts['false_clarification'],counts['proceed_total']),
            'clarification_precision':div(counts['clarify_tp'],counts['clarify_predicted']),
            'clarification_recall':div(counts['clarify_recalled'],counts['clarify_total']),
            'clarification_support':counts['clarify_total'],'proceed_support':counts['proceed_total'],
            'scope_exact_match':div(counts['scope_exact'],counts['proceed_total']),
            'scope_rejection_accuracy':div(counts['reject_correct'],counts['reject_total']),'scope_rejection_support':counts['reject_total'],
            'compound_native_subtask_cases':counts['compound_native'],'compound_cases':counts['compound_total'],
            'compound_task_set_diagnostic':{'exact_match':div(counts['compound_exact'],counts['compound_total']),
               'micro_precision':div(counts['compound_tp'],counts['compound_tp']+counts['compound_fp']),
               'micro_recall':div(counts['compound_tp'],counts['compound_tp']+counts['compound_fn']),
               'not_actual_answer_omission_rate':True,'not_a_supported_native_capability':counts['compound_native']<counts['compound_total']},
            'median_elapsed_ms':latencies[len(latencies)//2] if latencies else None,
            'p95_elapsed_ms':latencies[math.ceil(.95*len(latencies))-1] if latencies else None,
            'counts':dict(counts)},'label_source':'agent-authored, not independent human annotations',
            'errors_remain_in_metric_denominators':True,'no_answer_accuracy_claim':True}
