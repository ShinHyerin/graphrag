import json, copy, collections, sys
sys.path.insert(0,'.')
from experiments.scoring.verdict import decide
lines = lambda p: [json.loads(l) for l in open(p, encoding='utf-8').read().split('\n') if l]
R1='data/processed/e1/runs/e1_20261222'; R2='data/processed/e2/runs/e2_20261222'
a=json.load(open(R1+'/report.json')); b=json.load(open(R2+'/report.json'))
key=lambda rep:{(r['budget'],r['query_id'],r['method'],e['element_id']):e for r in rep['rows'] for e in r['elements']}
x,y=key(a),key(b)
print('recovered changed E1->E2:',[(k,x[k]['recovered'],y[k]['recovered']) for k in x if x[k]['recovered']!=y[k]['recovered']])
print('cause changed:',[(k,x[k]['cause'],y[k]['cause']) for k in x if x[k]['cause']!=y[k]['cause']])
print('reachable changed:',[(k,x[k]['reachable'],y[k]['reachable']) for k in x if x[k]['reachable']!=y[k]['reachable']])
print('\nelement | rank E1>E2 per method (4000)')
methods=['C1','C2','C3','C4-1','C4-2']
els=sorted({(k[1],k[3]) for k in x})
for q,e in els:
    print(e, ' | '.join(f"{m} {x[(4000,q,m,e)]['needed_rank']}>{y[(4000,q,m,e)]['needed_rank']}{'o' if y[(4000,q,m,e)]['recovered'] else 'x'}" for m in methods))
e1ids={p['passage_id'] for p in lines('data/processed/e1/passages_v2.jsonl')}
e2={p['passage_id']:p for p in lines('data/processed/e2/passages_v2.jsonl')}
print('\npassages', len(e1ids), len(e2))
files={'C1':'c1','C2':'c2','C3':'c3','C4-1':'c4_1','C4-2':'c4_2'}
for m,f in files.items():
    recs=lines(f'{R2}/{f}.jsonl'); cand=json.load(open(f'{R2}/{f}.candidates.json')); c1=json.load(open(f'{R1}/{f}.candidates.json'))
    for budget in (4000,2000):
        n=tot=nt=tt=0; keps=collections.Counter(); per={}
        for r in recs:
            if r['budget']!=budget: continue
            k=0
            for i in r['items']:
                tt+=i['tokens']; tot+=1
                ids=i['source_chunk_uids']
                if i['contains_source_text'] and ids[0] not in e1ids:
                    n+=1; k+=1; nt+=i['tokens']; keps[e2[ids[0]]['kep']]+=1
            per[r['query_id']]=k
        print(m,budget,'new passages',n,'/',tot,'token share',round(nt/tt,3),per,keps.most_common(5))
    print(m,'candidates per query E1',{q:len(v) for q,v in c1.items()},'\n      E2',{q:len(v) for q,v in cand.items()},
          'share E2',{q:round(len(v)/len(e2),3) for q,v in cand.items()}, 'new in candidates',{q:sum(p not in e1ids for p in v) for q,v in cand.items()})
rows=copy.deepcopy(b['rows'])
for r in rows:
    for e in r['elements']:
        if e['element_id']=='M6-E4' and r['method'] in ('C1','C2'): e['recovered']=False
    r['element_recall']=sum(e['recovered'] for e in r['elements'])/len(r['elements']); r['all_elements']=int(r['element_recall']==1)
d=decide(rows); print('\nwithout CL evidence for M6-E4:',d['code'],d['missed_by_all_baselines'],d['reached_by_c4'])
for name in ('fact_report',):
    pass
