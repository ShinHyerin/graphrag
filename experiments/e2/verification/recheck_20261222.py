# score.py를 import하지 않고 요소 판정과 예산을 다시 계산해 report.json과 비교한다
import json, sys
from tokenizers import Tokenizer
sys.path.insert(0, '.')
from src.embedding import bge_m3   # 토크나이저 위치만 쓴다
tok = Tokenizer.from_file(str(bge_m3.model_dir() / 'tokenizer.json')); tok.no_truncation()
lines = lambda p: [json.loads(l) for l in open(p, encoding='utf-8').read().split('\n') if l]
norm = lambda s: ' '.join(s.split())
B = 'data/processed/e2/runs/e2_20261222'; T = B + '_terms_ref'
gold = {q['id']: q['gold']['required_elements'] for q in lines('research/evaluation/PILOT_QUESTIONS_v7.jsonl')}
passages = {p['passage_id']: p for p in lines('data/processed/e2/passages_v2.jsonl')}
sets = {'main': [B+'/c1', B+'/c2', B+'/c3', B+'/c4_1', B+'/c4_2'], 'ref': [B+'/c1', T+'/c2', T+'/c3', B+'/c4_1', B+'/c4_2']}
for name, files in sets.items():
    rep = json.load(open((B if name == 'main' else T) + '/report.json'))
    want = {(r['query_id'], r['method'], r['budget'], e['element_id']): e['recovered'] for r in rep['rows'] for e in r['elements']}
    got, over, differ = {}, 0, 0
    for f in files:
        for rec in lines(f + '.jsonl'):
            src = [i for i in rec['items'] if i['contains_source_text']]
            context = '\n\n'.join(i['text'] for i in rec['items'])
            if len(tok.encode(context, add_special_tokens=False).ids) > rec['budget']: over += 1
            for n, i in enumerate(rec['items']):
                if not i['contains_source_text']: continue
                p = passages[i['source_chunk_uids'][0]]
                full = p['header'] + '\n' + p['text']
                # 마지막 항목만 예산에서 잘릴 수 있다
                if not (i['text'] == full or (n == len(rec['items']) - 1 and full.startswith(i['text']))): differ += 1
            for e in gold[rec['query_id']]:
                ok = any(all(any(i['source_chunk_uids'][0] in g['passage_ids'] and norm(g['span']) in norm(i['text']) for i in src)
                             for g in group) for group in e['evidence_groups'])
                got[(rec['query_id'], rec['method'], rec['budget'], e['element_id'])] = ok
    bad = [k for k in want.keys() | got.keys() if want.get(k) != got.get(k)]
    print(name, '판정', len(got), '불일치', len(bad), '예산 초과', over, 'passage 원문과 다름', differ, bad[:5])
