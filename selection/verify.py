"""Recompute assignments, counts and DB-level exclusions. Python standard library only."""
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from itertools import chain

BASE=Path(__file__).resolve().parent

def read(name):
    with (BASE/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def digest(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()

def main():
    assert __debug__, 'Use Python without -O'
    for item in read('checksums.csv'):
        data=(BASE/item['filename']).read_bytes()
        assert hashlib.sha256(data).hexdigest()==item['sha256'],item['filename']
    main=read('main_db.csv')
    human=read('human_db.csv')
    syn=read('synsql_db.csv')
    outside=read('synsql_outside.csv')
    allrows=read('questions.csv')
    matches=read('matches.csv')
    assert len(read('sources.csv'))==36
    for source,n_dev,n_test,n_drop in [('Spider',59,96,11),('BIRD',26,43,0)]:
        rows=[r for r in main if r['source']==source]
        valid=[r for r in rows if r['stage']!='excluded']
        assert len(rows)-len(valid)==n_drop
        assert len(valid)==n_dev+n_test
        names=sorted({r['representative'] for r in valid},key=digest)
        for r in valid:
            rank=names.index(r['representative'])+1
            assert int(r['group_order'])==rank
            assert r['stage']==('dev' if rank<=round(.38*len(names)) else 'test')
        assert sum(r['stage']=='dev' for r in valid)==n_dev
    assert (len(human),sum(r['stage']=='human' for r in human))==(11,8)
    assert len({r['db_id'] for r in syn+outside})==16583
    assert len(outside)==16190 and len(syn)==393
    assert sum(int(z['raw']) for z in syn)==56103
    prior=Counter()
    unseen=0
    bystage=defaultdict(set)
    for row in matches:
        bystage[row['stage']].add(row['db_id'])
    for w in range(1,5):
        block=[r for r in syn if int(r['window'])==w]
        assert block[0]['first_pass']=='first_boundary'
        assert block[-1]['first_pass']=='last_boundary'
        body=block[1:-1]
        assert [r['db_id'] for r in body]==sorted([r['db_id'] for r in body],key=digest)
        n=0
        for j,r in enumerate(body,1):
            assert int(r['hash_order'])==j
            d=r['db_id']
            stage='overlap' if d in bystage['first'] else 'selected' if n<50 else 'quota'
            assert r['first_pass']==stage
            prior[stage]+=1
            if stage=='selected':
                n+=1
                assert int(r['selection_order'])==n and r['stage']==f'syn{w}'
            if stage=='quota':
                if d in bystage['second']:
                    assert r['second_pass']=='overlap' and r['stage']=='excluded'
                else:
                    unseen+=1
                    assert r['second_pass']=='selected' and r['stage']=='hold'
                    assert int(r['selection_order'])==unseen
        assert n==50
    assert prior==Counter(overlap=84,selected=200,quota=101)
    assert (unseen,len(bystage['second']))==(91,10)
    assert sum(int(r['raw']) for r in syn if r['first_pass']=='quota')==13985
    assert sum(int(r['raw']) for r in syn if r['second_pass']=='overlap')==1369
    counts=defaultdict(Counter)
    for r in allrows:
        g=counts[r['stage'],r['db_id']]
        g['raw']+=1
        if r['status']=='keep':
            g['kept']+=1
            g['single' if int(r['refs'])==1 else 'multi']+=1
        else:
            assert not r['refs']
    assert len({r['qid'] for r in allrows})==len(allrows)==57076
    totals=defaultdict(Counter)
    for row in chain(main,human,syn):
        s,d=row['stage'],row['db_id']
        if s=='excluded':
            assert int(row['kept'])==0
            continue
        c=counts.pop((s,d))
        for key in ('raw','kept','single','multi'):
            assert c[key]==int(row[key]),(d,key)
        totals[s].update(c)
        totals[s]['dbs']+=1
        totals[s]['tables']+=int(row['tables'])
    assert not counts
    expected={'dev':(85,469,4888),'test':(139,827,9272),'human':(8,58,469),
              'syn1':(50,521,7614),'syn2':(50,523,8400),'syn3':(50,484,7546),
              'syn4':(50,456,6070),'hold':(91,891,12566)}
    for stage,values in expected.items():
        assert tuple(totals[stage][k] for k in ('dbs','tables','kept'))==values
        print('OK',stage,'DBs, tables, questions:',*values)
    print('All records verified.')

if __name__=='__main__':
    main()
