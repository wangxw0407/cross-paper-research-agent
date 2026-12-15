"""Provider-enforced shapes. Source ownership and factual support remain local checks."""


def response_format(purpose,data):
    text={'type':'string'}
    def obj(properties):return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
    def arr(item,maximum=None):return {'type':'array','items':item,**({'maxItems':maximum} if maximum is not None else {})}
    def strings(values):
        ids=list(dict.fromkeys(v for v in values if isinstance(v,str)))
        return {'type':'string',**({'enum':ids} if ids else {})}
    base=purpose.split(':',1)[0]
    if base=='synthesis':
        schema=obj({'status':{'type':'string','enum':['answered','insufficient']},
            'claims':arr(obj({'kind':{'type':'string','enum':['fact','inference','proposal']},'text':text,'citations':arr(strings(data.get('allowed_ids',[]))),
                              'proposal':{'anyOf':[{'type':'null'},obj({k:text for k in ('basis','variable','fixed_conditions','readout','hypothesis')})]},
                              'source_quote':{'type':['string','null']},
                              'judgment':{'anyOf':[{'type':'null'},obj({'conclusion':{'type':'string','enum':['supported','not_established','unknown']},'evidence_id':strings(data.get('allowed_ids',[])),'source_quote':text,'scope':text})]}}),24),'reason':text})
    elif base=='judgment_verifier':
        rows=data.get('checks',[])
        schema=obj({'relations':arr(obj({'index':{'type':'integer','minimum':0,'maximum':max(0,len(rows)-1)},
            'relationship':{'type':'string','enum':['supported','not_established','unknown']}}),24)})
    elif base=='verifier':
        checks=data.get('checks',[])
        index={'type':'integer','minimum':0,'maximum':max(0,len(checks)-1)}
        ids=[s['span_id'] for c in checks for e in c['cited_evidence'] for s in e['source_spans']]
        schema=obj({'unsupported_indices':arr(index),
                    'support_checks':arr(obj({'index':index,'span_ids':arr(strings(ids),6)})), 'notes':text})
    elif base=='coverage':
        index={'type':'integer','minimum':0,'maximum':max(0,len(data.get('claims',[]))-1)}
        schema=obj({'requirements':arr(obj({'id':text,'request_quote':text,'requirement':text,
            'status':{'type':'string','enum':['covered','bounded','partial','missing','uncertain']},'claim_indices':arr(index),'gap':text}),24)})
    elif base=='planner':
        schema=obj({'task':{'type':'string','enum':['qa','compare','report','gaps']},'standalone_question':text,
            'queries':arr(text,3),'dimensions':arr(text,6),'paper_ids':arr(strings(data.get('selected_papers',{}))),
            'decision':{'type':'string','enum':['proceed','clarify']},
            'subtasks':arr(obj({'id':text,'task':{'type':'string','enum':['qa','compare','report','gaps']},'request_quote':text,'depends_on':arr(text,7)}),8),
            'clarification':text,'clarification_fields':arr({'type':'string','enum':['cell_types','cell_stage','induction_method','evaluation_goal','paper_scope','term_definition']},6),
            'clarification_subject':{'type':'string','enum':['user','scope','literature','none']}})
    elif base=='analyst':
        dimensions=strings(data.get('required_dimensions',[]))
        schema=obj({'fields':arr(obj({'field':dimensions,'text':text,'citations':arr(strings(data.get('allowed_ids',[])))}),12),
                    'missing':text,'missing_fields':arr(dimensions,6)})
    elif base=='rerank':schema=obj({'ordered_ids':arr(strings(data.get('allowed_ids',[])))})
    elif base=='repair_queries':schema=obj({'queries':arr(text,3)})
    else:return {'type':'json_object'}
    return {'type':'json_schema','json_schema':{'name':'literature_'+base,'strict':True,'schema':schema}}
