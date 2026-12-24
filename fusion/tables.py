"""Compute Tables 2–5 from per-question outcomes. No model files required."""
from collections import defaultdict
import csv
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
ENCODERS=['BGE-small','E5-small','BGE-large']
CATALOGS=['Separate','Pooled','SynSQL 91']
SUBSETS=['Single','Multi','All']


def read(name):
    with (ROOT/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def select(rows,subset):
    return [r for r in rows if subset=='All' or (int(r['refs'])==1)==(subset=='Single')]


def compare(rows,control='rrf',target='rrf_db',interval=False):
    """Compute source-balanced means and a paired, source-stratified DB bootstrap."""
    groups=defaultdict(lambda:defaultdict(list))
    wins=losses=0
    for r in rows:
        a,b=int(r[control]),int(r[target])
        groups[r['source']][r['db']].append([a,b])
        wins+=int(b>a)
        losses+=int(a>b)
    means=[]
    samples=[]
    rng=np.random.default_rng(2026)
    if 'syn' in groups:
        assert set(groups)=={'syn'}
        seeds=[('syn',rng)]
    else:
        assert set(groups)=={'sp','bi'}
        seeds=zip(('sp','bi'),rng.spawn(2))
    for source,stream in seeds:
        x=np.array([np.mean(rows_db,axis=0)*100 for _,rows_db in sorted(groups[source].items())])
        means.append(x.mean(0))
        if interval:
            draw=stream.integers(0,len(x),size=(10000,len(x)))
            samples.append((x[:,1]-x[:,0])[draw].mean(1))
    a,b=np.mean(means,axis=0)
    result=dict(base=a,proposed=b,delta=b-a,gain=wins,loss=losses)
    if interval:
        low,high=np.percentile(np.mean(samples,axis=0),[2.5,97.5])
        result.update(lo=low,hi=high)
    return result


def rate(x):
    return f'{x:.2f}'


def gap(x):
    return f'{x:+.2f}'.replace('-','−')


def ci(x):
    return '['+rate(x['lo'])+', '+rate(x['hi'])+']'


def aggregate():
    data=defaultdict(list)
    seen=set()
    for r in read('outcomes.csv'):
        name=(r['encoder'],r['catalog'],r['qid'])
        assert name not in seen
        seen.add(name)
        assert int(r['refs'])>0
        if int(r['refs'])>5:
            assert all(r[k] in ('','0') for k in ('rrf','rrf_db','rrf1','grouped','tuned','lr5'))
        data[name[:2]].append(r)
    assert len(seen)==68198 and len(data)==7
    t2=[['Encoder','Catalog','Tuned RRF','RRF+DB','Delta All','95% CI for Delta All','Delta Multi','Delta Single']]
    for encoder in ENCODERS:
        for cat in CATALOGS[:2]:
            rows=data[encoder,cat]
            assert len(rows)==9272
            assert sum(int(r['refs'])>5 for r in rows)==3
            z=compare(rows,interval=True)
            t2.append([encoder,cat,rate(z['base']),rate(z['proposed']),gap(z['delta']),ci(z),
                       gap(compare(select(rows,'Multi'))['delta']),gap(compare(select(rows,'Single'))['delta'])])
    t3=[['Catalog','Refs','j > 5','RRF (1)','RRF+DB']]
    t4=[['Catalog','Refs','RRF','Grouped','RRF+DB','Delta']]
    t5=[['Type','RRF','RRF+DB','Delta','Gain','Loss']]
    for cat in CATALOGS:
        for label,sub in zip(('1','≥ 2','All'),SUBSETS):
            rows=select(data['BGE-small',cat],sub)
            if cat!='SynSQL 91':
                n=sum(int(r['j'])>5 for r in rows)
                failures=[]
                for field in ('rrf1','rrf_db'):
                    assert all(int(r[field])==int(int(r['j'])+int(r['c_'+field])<=5) for r in rows)
                    failures.append(sum(int(r['j'])<=5 and int(r[field])==0 for r in rows))
                t3.append([cat,label]+[f'{x:,}' for x in [n,*failures]])
            z=compare(rows)
            if sub!='All':
                grouped=compare(rows,'grouped')
                t4.append([cat,label,rate(z['base']),rate(grouped['base']),rate(z['proposed']),gap(grouped['delta'])])
            if cat=='SynSQL 91':
                if sub=='All':
                    assert len(rows)==12566 and sum(int(r['refs'])>5 for r in rows)==339
                t5.append([sub,rate(z['base']),rate(z['proposed']),gap(z['delta']),
                           f"{z['gain']:,}",f"{z['loss']:,}"])
    return [t2,t3,t4,t5],data


def main():
    tables,data=aggregate()
    for i,rows in enumerate(tables,2):
        print('\nTable',i)
        for row in rows:
            print(' | '.join(row).replace('−','-').replace('≥','>='))
        expected=read('table'+str(i)+'.csv')
        assert [list(r.values()) for r in expected]==rows[1:]
    print('\nBGE-small: RRF+DB minus comparator (percentage points)')
    for cat in CATALOGS:
        rows=data['BGE-small',cat]
        methods=[('rrf','rrf_db'),('grouped','rrf_db'),('tuned','rrf_db')]
        if cat!='SynSQL 91':
            methods.extend([('rrf1','rrf_db'),('lr5','rrf_db'),('rrf3','rrf_db3'),
                            ('rrf10','rrf_db10'),('lr10','rrf_db10')])
        for a,b in methods:
            z=compare(rows,a,b,True)
            print(cat,b,'vs',a,gap(z['delta']).replace('−','-'),ci(z))


if __name__=='__main__':
    assert __debug__, 'Run without -O'
    main()
