"""Verify the package files and map all conditions back to the selected questions."""
import csv
from collections import Counter
import hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        yield from csv.DictReader(f)


def files():
    for r in rows(ROOT/'checksums.csv'):
        path=ROOT/r['file']
        with path.open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==r['sha256'],r['file']
    print('All fusion files verified.')


def link(questions):
    ids={}
    for r in rows(questions):
        if r['stage'] not in ('test','hold') or r['status']!='keep':
            continue
        assert r['qid'] not in ids
        ids[r['qid']]=(r['db_id'].replace('__','_').strip('_'),r['refs'],r['stage'])
    assert len(ids)==9272+12566
    seen=Counter()
    for r in rows(ROOT/'outcomes.csv'):
        q=r['qid']
        db,num,stage=ids[q]
        assert r['db']==db and r['refs']==num
        assert (r['catalog']=='SynSQL 91')==(stage=='hold')
        seen[q]+=1
    assert set(seen)==set(ids)
    for q,(_,_,stage) in ids.items():
        assert seen[q]==(6 if stage=='test' else 1)
    print('All 68,198 rows matched to 21,838 questions.')


if __name__=='__main__':
    assert __debug__, 'Run without -O'
    files()
    link(ROOT.parent/'selection'/'questions.csv')
