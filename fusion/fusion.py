"""Implement RRF+DB and check each archived outcome using the original input ranks."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
ENC = {'bge':'BGE-small','e5':'E5-small','large':'BGE-large'}


def read(name):
    with (ROOT / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def unpack(packed, shape):
    """Eight low bits per rank, then four pairs of upper bits in each byte."""
    size = shape[0] * shape[1]
    high = ((packed[size:,None] >> np.arange(0,8,2)) & 3).ravel()[:size]
    return (packed[:size].astype(np.int32) + 256 * high.astype(np.int32)).reshape(shape)


def best_ranks(L, S, owner):
    """For every table, give the minimum rank in its own DB for each ranker."""
    _, group = np.unique(owner, return_inverse=True)
    order = group.argsort(kind='stable')
    starts = np.r_[0, np.flatnonzero(np.diff(group[order])) + 1]
    def minimum(ranks):
        db = np.minimum.reduceat(ranks[:, order], starts, axis=1)
        return db[:, group]
    return minimum(L), minimum(S)


def rank_by(score, L, S):
    """Sort descending. Columns already have the common deterministic tie order."""
    no_words = L.min(1) > L.shape[1]
    score[no_words] = -S[no_words]
    return np.argsort(-score, axis=1, kind='stable')


def fuse(L, S, owner, k=1, weight=1):
    """L and S have shape [queries, tables]. Return ordered zero-based table indices."""
    table = 1 / (k + L) + 1 / (k + S)
    if weight:
        x, y = best_ranks(L, S, owner)
        bonus = 1 / (k + x) + 1 / (k + y)
        table = table + weight * bonus
    return rank_by(table, L, S)


def grouped(plain, owner, L):
    """Group in order of first DB occurrence in plain RRF(1)."""
    ordered = owner[plain]
    rows, cols = plain.shape
    first = np.full((rows, int(owner.max()) + 1), cols)
    ix = np.arange(rows)[:,None]
    np.minimum.at(first, (ix, ordered), np.arange(cols)[None,:])
    db_order = np.argsort(first[ix, ordered], axis=1, kind='stable')
    result = np.take_along_axis(plain, db_order, axis=1)
    no_words = L.min(1) > cols
    result[no_words] = plain[no_words]
    return result


def logistic(L,S,owner,fit):
    x, y = best_ranks(L, S, owner)
    features = np.log(np.stack([L,S,x,y],axis=-1).astype(np.float64))
    scaled = (features - fit['mean']) / fit['std']
    score = (scaled * fit['coef']).sum(2) + fit['intercept']
    return rank_by(score,L,S)


def coverage(order, gold, k=5):
    """All@k trial: every required table must occur in the first k positions."""
    return np.take_along_axis(gold, order[:,:k], axis=1).sum(1) == gold.sum(1)


def last_position(order, owner, gold):
    needed = np.take_along_axis(gold, order, axis=1)
    pos = order.shape[1] - needed[:,::-1].argmax(1)
    own = owner[gold.argmax(1)]
    upto = np.arange(order.shape[1])[None,:] < pos[:,None]
    j = ((owner[order] == own[:,None]) & upto).sum(1)
    return j, pos - j


def selected():
    """Recover the tuning decisions using the supplied development scores."""
    games = {}
    for r in read('development.csv'):
        games.setdefault((r['encoder'], r['split'], r['method']), []).append(r)
    settings = {}
    for key, group in games.items():
        assert len(group) == (5 if key[2]=='RRF' else 70)
        best = max(group, key=lambda r:(round(float(r['all5_pct']),11),
                                      -float(r['weight']),-int(r['k'])))
        assert [r for r in group if r['selected']=='1'] == [best]
        settings[key] = int(best['k']),float(best['weight'])
    return settings


def check():
    choices = selected()
    fits = {r['tag']:r for r in json.loads((ROOT/'lr_parameters.json').read_text('utf8'))['fits']}
    lookup = {(r['encoder'],r['catalog'],r['qid']):r for r in read('outcomes.csv')}
    assert len(lookup)==68198
    n=0
    for tag in ['sp','bi','pool','hold']:
        catalog = {'pool':'Pooled','hold':'SynSQL 91'}.get(tag,'Separate')
        tuning = 'pool' if tag=='hold' else tag
        with np.load(ROOT/'ranks'/(tag+'.npz'), allow_pickle=False) as f:
            ids,owner,dbs,refs,qids = [f[k] for k in ['ids','owner','dbs','gold','qids']]
            assert sorted(ids,key=lambda t:hashlib.sha256(t.encode('utf8')).hexdigest()) == list(ids)
            assert all(t.split('__',1)[0]==dbs[d] for t,d in zip(ids,owner))
            shape = (len(qids),len(ids))
            lexical = unpack(f['lex'],shape)
            assert lexical.min()>=1 and lexical.max()<=len(ids)+1
            for key, encoder in ENC.items():
                if tag=='hold' and key!='bge':
                    continue
                semantic = unpack(f[key],shape)
                k,zero = choices[encoder,tuning,'RRF']
                assert zero==0
                for start in range(0,len(qids),256):
                    span = slice(start,start+256)
                    L,S = lexical[span],semantic[span]
                    assert np.all(np.sort(S,axis=1)==np.arange(1,len(ids)+1))
                    # Retrieval uses only rank matrices, membership and fitted constants.
                    plain = fuse(L,S,owner,k,0)
                    proposed = fuse(L,S,owner)
                    if key=='bge':
                        one = fuse(L,S,owner,1,0)
                        buckets = grouped(one,owner,L)
                        tuned = fuse(L,S,owner,*choices[encoder,tuning,'Weighted'])
                        if tag!='hold':
                            lr = logistic(L,S,owner,fits[tag])
                    # Gold labels are applied only to the resulting orders.
                    gold = np.zeros(L.shape, dtype=bool)
                    a,b = np.where(refs[span]>=0)
                    gold[a,refs[span][a,b]] = True
                    assert np.all(gold.sum(1)>0)
                    source_db = owner[gold.argmax(1)]
                    assert np.all(owner[refs[span][a,b]]==source_db[a])
                    tests = dict(refs=gold.sum(1),rrf=coverage(plain,gold),rrf_db=coverage(proposed,gold))
                    if key=='bge':
                        tests.update(rrf1=coverage(one,gold),grouped=coverage(buckets,gold),tuned=coverage(tuned,gold))
                        if tag!='hold':
                            j,c0 = last_position(one,owner,gold)
                            same,c1 = last_position(proposed,owner,gold)
                            np.testing.assert_array_equal(j,same)
                            tests.update(j=j,c_rrf1=c0,c_rrf_db=c1,rrf3=coverage(plain,gold,3),
                                         rrf_db3=coverage(proposed,gold,3),rrf10=coverage(plain,gold,10),
                                         rrf_db10=coverage(proposed,gold,10),lr5=coverage(lr,gold),
                                         lr10=coverage(lr,gold,10))
                    records = [lookup.pop((encoder,catalog,q)) for q in qids[span]]
                    for i,r in enumerate(records):
                        assert r['db']==dbs[source_db[i]] and int(r['k'])==k
                        assert r['source']==('syn' if tag=='hold' else r['qid'][:2])
                    for field,values in tests.items():
                        expected = [int(r[field]) for r in records]
                        np.testing.assert_array_equal(values, expected,err_msg=f'{tag} {encoder} {start} {field}')
                    n+=len(records)
                print('OK',encoder,tag,len(qids),flush=True)
    assert not lookup
    print('Rank-based checks passed for',n,'question-condition rows.')


if __name__=='__main__':
    assert __debug__, 'Run without -O'
    check()
