"""Conservative recovery of model permutations; never uses relevance labels."""
def complete_permutation(indices,size):
    if not isinstance(indices,list) or not indices or any(type(i)is not int or not 0<=i<size for i in indices):
        raise ValueError('Model ranking contains an invalid candidate index')
    unique=list(dict.fromkeys(indices))
    if len(unique)<min(5,size):raise ValueError('Model did not rank enough valid candidates')
    remaining=[i for i in range(size) if i not in set(unique)]
    return unique+remaining,{'duplicates_removed':len(indices)-len(unique),'unranked_appended':len(remaining),
                            'tail_policy':'unranked candidates retain input order after all model-ranked candidates'}
