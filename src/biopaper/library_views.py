"""Reader-facing classification columns and explicit all-tag filtering."""

FACETS=('研究对象','研究主题','研究方法','验证内容','资料类型')


def classification_columns(member_ids,labels):
    groups={name:[] for name in FACETS}
    other=[]
    for key in member_ids:
        path=labels.get(key)
        if not path:continue
        head,sep,tail=path.partition(' / ')
        if head in groups:groups[head].append(tail if sep else head)
        else:other.append(path)
    if not any(groups.values()):
        return {'分类':'、'.join(sorted(set(other))) or '未分类'}
    result={name:'、'.join(sorted(set(values))) or '—' for name,values in groups.items()}
    if other:result['其他分类']='、'.join(sorted(set(other)))
    return result


def match_all_labels(paper_ids,selected_labels,resolve_scope):
    result=set(paper_ids)
    for label in selected_labels:
        result.intersection_update(resolve_scope([label]) or [])
    return result
