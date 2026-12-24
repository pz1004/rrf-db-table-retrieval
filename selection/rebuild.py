"""Rebuild the records from pre-downloaded data, then compare to the adjacent CSVs.

Use Python 3.12, sqlglot 28.5.0. Run python rebuild.py INPUT_FOLDER.
No network access. Does not write files.
"""
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict, Counter
from pathlib import Path
import sqlglot
from sqlglot.optimizer.scope import traverse_scope
from sqlglot.errors import SqlglotError

BASE=Path(__file__).resolve().parent

def read_csv(name):
    with (BASE/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def hashed(s):
    return hashlib.sha256(s.encode('utf8')).hexdigest()

def clean(s):
    return re.sub('[^a-z0-9]','',s.lower())

def structure(schema):
    return {t:[c for j,c in schema['column_names_original'] if j==i]
            for i,t in enumerate(schema['table_names_original'])}

def spider_refs(obj):
    if isinstance(obj,dict):
        for v in obj.values():
            yield from spider_refs(v)
    elif isinstance(obj,list):
        if obj and obj[0]=='table_unit':
            yield obj[1]
        else:
            for v in obj:
                yield from spider_refs(v)

def external_refs(sql,st):
    try:
        stmt,=[q for q in sqlglot.parse(sql,read='sqlite') if q is not None]
        if not isinstance(stmt,sqlglot.exp.Query):
            return set(),'not_query'
        tags={t.name.casefold() for s in traverse_scope(stmt)
              for _,t in s.selected_sources.values() if isinstance(t,sqlglot.exp.Table)}
        names={t.casefold():t for t in st}
        assert len(names)==len(st)
        if not tags:
            return set(),'empty_refs'
        if tags-names.keys():
            return set(),'unknown_table'
        return {names[t] for t in tags},''
    except (SqlglotError,ValueError,RecursionError):
        return set(),'parse'

class Prior:
    def __init__(self):
        self.db={}; self.tables={}; self.pair={}; self.text=set()

    def match(self,db,st,add=False):
        keys=[('id',self.db,clean(db)), ('table_set',self.tables,frozenset(map(clean,st)))]
        for t,c in st.items():
            keys.append(('table_columns',self.pair,(clean(t),frozenset(map(clean,c)))))
        found=[(kind,m[key]) for kind,m,key in keys if key in m]
        if add:
            for _,m,key in keys:
                m[key]=db
        return found

def rebuild(paths):
    def obj(name):
        return json.loads(paths[name].read_bytes())
    def rows(name):
        if name.endswith('.jsonl'):
            return [json.loads(x) for x in paths[name].read_bytes().splitlines()]
        return obj(name)
    main,synthetic,human,questions,excluded=[],[],[],[],[]
    def register(source,db,stage,position,qid,status,nrefs=0):
        questions.append(dict(source=source,db_id=db,stage=stage,index=position,qid=qid,
                              status=status,refs=nrefs or ''))
    # Original overlap list. DB names only lowercased for this one step.
    prompts=set()
    olddb=defaultdict(set)
    for c in ('spider','bird','beaver'):
        for r in rows(c+'_corpus.jsonl'):
            olddb[r['_id'].split('__')[0].lower()].add(c)
        prompts.update(clean(r['text']) for r in rows(c+'_queries.jsonl'))
    past=set(prompts)
    manual={'soccer_1','bike_1','world_1','sakila_1'}
    for src,prefix,stfile,files in [
         ('BIRD','bi','train_tables.json',['bird23-train-filtered.jsonl']),
         ('Spider','sp','tables.json',['train_spider.json','dev.json'])]:
        schema={r['db_id']:r for r in obj(stfile)}
        examples=[(fname,i,x) for fname in files for i,x in enumerate(rows(fname))]
        n=Counter(row['db_id'] for _,_,row in examples)
        skipped={}
        groups=defaultdict(list)
        for d in sorted(schema):
            if not n[d]:
                skipped[d]='no_questions'
            elif d.lower() in olddb:
                skipped[d]='prior_id'
            elif src=='Spider' and d in manual:
                skipped[d]='source_review'
            else:
                sig=tuple(sorted(map(clean,schema[d]['table_names_original'])))
                groups[sig].append(d)
        assert not (set(n)-set(schema))
        by_db={}
        for j,members in enumerate(sorted(groups.values(),key=lambda values:hashed(values[0])),1):
            representative=members[0]
            stage='dev' if j<=round(.38*len(groups)) else 'test'
            for d in members:
                by_db[d]=(representative,j,stage)
        kept=Counter()
        single=Counter()
        for stage in ('dev','test'):
            current=set()
            for i,(fname,index,r) in enumerate(examples):
                db=r['db_id']
                if db not in by_db or by_db[db][2]!=stage:
                    continue
                text=clean(r['question'].strip())
                qid=prefix+str(i).zfill(5)
                status=('prior_question' if text in past else 'earlier_split' if text in prompts
                        else 'dup' if text in current else 'keep')
                refs=set()
                if status=='keep':
                    names=schema[db]['table_names_original']
                    if src=='Spider':
                        refs={names[j] for j in spider_refs(r['sql'])}
                    else:
                        lookup={t.lower():t for t in names}
                        tree=sqlglot.parse_one(r['SQL'],read='sqlite')
                        refs={lookup[t.name.lower()] for t in tree.find_all(sqlglot.exp.Table)}
                    assert refs
                    current.add(text)
                    kept[db]+=1
                    single[db]+=int(len(refs)==1)
                register(src,db,stage,i,qid,status,len(refs))
            prompts.update(current)
        for d in sorted(schema):
            representative,j,stage=by_db.get(d,('','','excluded'))
            main.append(dict(source=src,db_id=d,stage=stage,reason=skipped.get(d,''),
                             matched_source='|'.join(sorted(olddb.get(d.lower(),set()))),
                             representative=representative,group_order=j,
                             tables=len(schema[d]['table_names_original']),raw=n[d],kept=kept[d],
                             single=single[d],multi=kept[d]-single[d]))
        print(src,'DBs',Counter(r['stage'] for r in main if r['source']==src),flush=True)
    # Reproduce the broader overlap registry for human and synthetic sets.
    prior=Prior()
    for f in ('tables.json','train_tables.json'):
        for st in obj(f):
            prior.match(st['db_id'],structure(st),True)
    for f in ('dev.json','train_spider.json','train.json','bird23-train-filtered.jsonl'):
        prior.text.update(clean(r['question']) for r in rows(f))
    for c in ('beaver','bird','livesqlbench_large_table','livesqlbench_table','spider'):
        prior.text.update(clean(r['text']) for r in rows(c+'_queries.jsonl'))
        structs=defaultdict(dict)
        for r in rows(c+'_corpus.jsonl'):
            d,t=r['_id'].split('__',1)
            if c=='livesqlbench_table':
                lines=r['text'].split(');')[0].splitlines()[4:]
                cols=[x.split()[0].strip('"') for x in lines if not x.startswith(' ')]
            elif c=='livesqlbench_large_table':
                lines=r['text'].splitlines()
                cols=lines[lines.index(');',4)+3].split()
            else:
                cols=[a.strip() for a in r['text'].splitlines()[0].strip(' |').split('|')]
            structs[d][t]=cols
        for db,st in structs.items():
            prior.match(db,st,True)
    assert (len(prior.db),len(prior.tables),len(prior.pair),len(prior.text))==(331,329,3052,21669)
    previous=set(prior.text)
    def matches(src,db,stage,found):
        for (kind,other),n in Counter(found).items():
            excluded.append(dict(source=src,db_id=db,stage=stage,match_type=kind,matched_db=other,occurrences=n))
    def count(src,db,stage,prefix,st,data,old):
        kept=single=0
        assert not prior.match(db,st)
        for i,r in enumerate(data):
            q=clean(r['question'].strip())
            qid=f'{prefix}-{i:04}'
            status='blank' if not q else 'old' if q in old else 'dup' if q in prior.text else ''
            gold=set()
            if not status:
                gold,status=external_refs(r['query' if stage=='human' else 'sql'],st)
            if not status:
                status='keep'
                prior.text.add(q)
                kept+=1
                single+=int(len(gold)==1)
            register(src,db,stage,i,qid,status,len(gold))
        assert kept>0
        prior.match(db,st,True)
        return dict(kept=kept,single=single,multi=kept-single)
    sets=[]
    for k in ('cordis','sdss','oncomx'):
        a,=obj(k+'_tables.json')
        sets.append(('ScienceBenchmark',a,obj(k+'_dev.json')))
    for a in obj('kt.json'):
        sets.append(('KaggleDBQA',a,obj(a['db_id']+'.json')))
    human_order=0
    for i,(src,a,data) in enumerate(sets,1):
        d,st=a['db_id'],structure(a)
        found=prior.match(d,st)
        reason=('source_review' if d in ('WhatCDHipHop','TheHistoryofBaseball','WorldSoccerDataBase')
                else 'overlap' if found else '')
        rec=dict(source=src,db_id=d,input_order=i,stage='excluded' if reason else 'human',
                 reason=reason,selection_order='',tables=len(st),raw=len(data),kept=0,single=0,multi=0)
        if not reason:
            rec.update(count(src,d,'human',f'human-{human_order:02}',st,data,previous))
            human_order+=1
            rec['selection_order']=human_order
        else:
            matches(src,d,'human',found)
        human.append(rec)
    assert human_order==8
    # Preserve byte windows, remove boundary DBs before sorting by raw ID hash.
    records={}
    windows=[]
    for i in range(4):
        buf=paths[f'syn{i}.part'].read_bytes()
        first=buf.find(b'\n  {')
        last=buf.rfind(b'\n  },')+4
        assert 0<=first<last
        parsed=json.loads(b'['+buf[first:last]+b']')
        data=defaultdict(list)
        for r in parsed:
            data[r['db_id']].append(r)
        assert records.keys().isdisjoint(data.keys())
        windows.append((i+1,parsed[0]['db_id'],parsed[-1]['db_id'],data))
        records.update(data)
    # Only the structures seen in a sampled window are needed in memory.
    all_ids=[]
    structures={}
    for s in obj('st.json'):
        d=s['db_id']
        all_ids.append(d)
        if d in records:
            structures[d]=structure(s)
    assert len(set(all_ids))==len(all_ids)==16583 and set(structures)==set(records)
    outside=[dict(db_id=d) for d in sorted(set(all_ids)-records.keys())]
    quota=[]
    for w,left,right,data in windows:
        accepted=0
        order=[left]+sorted(set(data)-{left,right},key=hashed)+[right]
        for i,db in enumerate(order):
            src='SynSQL'
            st=structures[db]
            rec=dict(window=w,db_id=db,hash_order='',first_pass='',second_pass='',stage='excluded',
                     selection_order='',tables=len(st),raw=len(data[db]),kept=0,single=0,multi=0)
            if db in {left,right}:
                rec['first_pass']='first_boundary' if db==left else 'last_boundary'
            else:
                rec['hash_order']=i
                found=prior.match(db,st)
                if found:
                    rec['first_pass']='overlap'
                    matches(src,db,'first',found)
                elif accepted==50:
                    rec['first_pass']='quota'
                    quota.append(rec)
                else:
                    rec['first_pass']='selected'
                    rec['stage']=f'syn{w}'
                    rec.update(count(src,db,f'syn{w}',f'syn{w}-{accepted:02}',st,data[db],previous))
                    accepted+=1
                    rec['selection_order']=accepted
            synthetic.append(rec)
        assert accepted==50
        print('SynSQL',w,'window',len(data),'selected',accepted,flush=True)
    previous=set(prior.text)
    assert len(previous)==51768
    accepted=0
    for rec in quota:
        db=rec['db_id']
        st=structures[db]
        found=prior.match(db,st)
        if found:
            rec['second_pass']='overlap'
            matches('SynSQL',db,'second',found)
            continue
        rec['second_pass']='selected'
        rec['stage']='hold'
        rec.update(count('SynSQL',db,'hold',f'hold-{accepted:03}',st,records[db],previous))
        accepted+=1
        rec['selection_order']=accepted
    assert (len(quota),accepted)==(101,91)
    return {'main_db.csv':main,'human_db.csv':human,'synsql_db.csv':synthetic,
            'synsql_outside.csv':outside,'matches.csv':excluded,'questions.csv':questions}

def main():
    assert __debug__ and sqlglot.__version__=='28.5.0'
    paths={}
    for r in read_csv('sources.csv'):
        f=Path(sys.argv[1])/r['filename']
        with f.open('rb') as stream:
            assert hashlib.file_digest(stream,'sha256').hexdigest()==r['sha256'],r['filename']
        paths[r['filename']]=f
    for fname,entries in rebuild(paths).items():
        for row,saved in zip(entries,read_csv(fname),strict=True):
            assert {k:str(v) for k,v in row.items()}==saved,(fname,row,saved)
        print('OK',fname,len(entries))
if __name__=='__main__':
    main()
