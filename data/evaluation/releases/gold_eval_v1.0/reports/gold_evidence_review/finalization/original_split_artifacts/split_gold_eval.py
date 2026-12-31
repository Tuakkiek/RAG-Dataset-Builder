"""Reproduce the question-level 30/120 split. Requires scipy and numpy.
Usage: python split_gold_eval.py --input-dir data/evaluation/processed --output-dir data/evaluation/splits
"""
import argparse, hashlib, json, random, re
from collections import Counter, defaultdict
from pathlib import Path
from difflib import SequenceMatcher
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

SEED = 42
# Exact category-language quotas for this 150-question dataset.
QUOTAS = {'01':(2,2),'02':(1,1),'03':(3,3),'04':(3,1),'05':(0,2),'06':(2,2),'07':(1,1),'08':(1,1),'09':(2,2)}  # vi,en
DIFFICULTY = {'easy':5,'medium':10,'hard':3,None:12}

def load(p):
    return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]

def dump(p, rows):
    p.write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in rows), encoding='utf-8')

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def norm(s):
    return re.sub(r'\s+', ' ', s.casefold()).strip()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input-dir',type=Path,required=True)
    ap.add_argument('--output-dir',type=Path,required=True)
    a=ap.parse_args(); p=a.input_dir; out=a.output_dir
    gold_path=p/'gold_eval_150.jsonl'; variant_path=p/'query_variants_150.jsonl'
    gold=load(gold_path); variants=load(variant_path)
    n=len(gold); assert n==150 and len(variants)==150
    ids=[x['id'] for x in gold]; assert len(set(ids))==n
    assert len({v['id'] for v in variants})==len(variants) and all(v['gold_id'] in ids for v in variants)
    # Group questions sharing chunk/parent/quote, or almost identical same-language wording.
    linked=defaultdict(set); docs=defaultdict(set)
    for i,x in enumerate(gold):
        for field in ('relevant_chunk_ids','relevant_parent_ids'):
            for val in x[field]: linked[(field,val)].add(i)
        for e in x['evidence']:
            q=norm(e.get('quote_clean') or e.get('quote') or '')
            if q: linked[('quote',e['doc_id'],q)].add(i)
        for d in x['relevant_doc_ids']: docs[d].add(i)
    same_pairs=set()
    for indices in linked.values():
        ii=sorted(indices)
        for j in ii[1:]: same_pairs.add((ii[0],j))
    for i,x in enumerate(gold):
        for j in range(i+1,n):
            y=gold[j]
            if x['language']==y['language'] and SequenceMatcher(None,norm(x['question']),norm(y['question']),autojunk=False).ratio()>=.88:
                same_pairs.add((i,j))
    # Binary variables x_i: dev membership; z_d: document spans both splits.
    multi_docs={d:sorted(ii) for d,ii in sorted(docs.items()) if len(ii)>1}
    m=n+len(multi_docs); cons=[]
    def add(coefs,lo,hi): cons.append((coefs,lo,hi))
    for cat,(vi,en) in QUOTAS.items():
        for lang,target in [('vi',vi),('en',en)]:
            add({i:1 for i,x in enumerate(gold) if x['category'].startswith(cat+'_') and x['language']==lang},target,target)
    for diff,target in DIFFICULTY.items():
        add({i:1 for i,x in enumerate(gold) if x.get('difficulty')==diff},target,target)
    for i,j in sorted(same_pairs): add({i:1,j:-1},0,0)
    # Keep known-evidence warning cases proportionate (3 of 15) rather than silently discarding them.
    add({i:1 for i,x in enumerate(gold) if x.get('unquoted_relevant_chunk_ids')},3,3)
    for k,ii in enumerate(multi_docs.values(),n):
        for j in ii[1:]:
            add({ii[0]:1,j:-1,k:-1},-np.inf,0)
            add({ii[0]:-1,j:1,k:-1},-np.inf,0)
    mat=lil_matrix((len(cons),m)); lb=[]; ub=[]
    for row,(coefs,lo,hi) in enumerate(cons):
        for j,val in coefs.items(): mat[row,j]=val
        lb.append(lo);ub.append(hi)
    rng=random.Random(SEED)
    costs=np.array([rng.random()/1000 for _ in range(n)]+[1.0]*(m-n))
    result=milp(costs,integrality=np.ones(m),bounds=Bounds(0,1),constraints=LinearConstraint(mat.tocsr(),lb,ub), options={'mip_rel_gap':0.0})
    if not result.success: raise RuntimeError(result.message)
    dev_idx={i for i in range(n) if result.x[i]>.5}
    assert len(dev_idx)==30
    dev=[x for i,x in enumerate(gold) if i in dev_idx]; test=[x for i,x in enumerate(gold) if i not in dev_idx]
    did={x['id'] for x in dev}; tid={x['id'] for x in test}
    dv=[x for x in variants if x['gold_id'] in did]; tv=[x for x in variants if x['gold_id'] in tid]
    assert not did&tid and did|tid==set(ids) and len(test)==120 and len(dv)+len(tv)==150
    assert all((i in dev_idx)==(j in dev_idx) for i,j in same_pairs)
    def union(rows,field): return {v for x in rows for v in x[field]}
    cross_chunk=union(dev,'relevant_chunk_ids')&union(test,'relevant_chunk_ids'); cross_parent=union(dev,'relevant_parent_ids')&union(test,'relevant_parent_ids'); cross_docs=union(dev,'relevant_doc_ids')&union(test,'relevant_doc_ids')
    assert not cross_chunk and not cross_parent
    def stats(rows,vs):
        return {'questions':len(rows),'languages':dict(Counter(x['language'] for x in rows)),'categories':dict(Counter(x['category'] for x in rows)),'category_language':{cat:dict(Counter(x['language'] for x in rows if x['category']==cat)) for cat in sorted({x['category'] for x in rows})},'difficulty':dict(Counter(x.get('difficulty') or 'unlabeled' for x in rows)),'question_ids':[x['id'] for x in rows],'variants':len(vs),'variant_ids':[x['id'] for x in vs],'unique_docs':len(union(rows,'relevant_doc_ids')),'questions_with_unquoted_relevant_chunks':sum(bool(x.get('unquoted_relevant_chunk_ids')) for x in rows)}
    out.mkdir(parents=True,exist_ok=True)
    for name,rows in [('dev_30.jsonl',dev),('test_120.jsonl',test),('dev_query_variants.jsonl',dv),('test_query_variants.jsonl',tv)]: dump(out/name,rows)
    manifest={'schema_version':1,'seed':SEED,'strategy':'question-level exact category-language and difficulty quotas; group shared child/parent/quote and same-language near-identical questions (SequenceMatcher >= 0.88); minimize number of shared documents; seeded tie-breaker','source_sha256':{gold_path.name:sha(gold_path),variant_path.name:sha(variant_path)},'dev':stats(dev,dv),'test':stats(test,tv),'checks':{'overlapping_question_ids':len(did&tid),'overlapping_child_ids':sorted(cross_chunk),'overlapping_parent_ids':sorted(cross_parent),'shared_documents':sorted(cross_docs),'grouped_question_pairs':[[ids[i],ids[j]] for i,j in sorted(same_pairs)],'all_variants_follow_gold_split':True,'original_records_preserved':True},'limitations':['Question-level split, not document-level holdout. Both sets retrieve against the full corpus.','Near-duplicate detection is lexical and shared-label based; semantic paraphrases across different source documents may remain.','No answers or evidence were changed; warnings in the input remain.']}
    manifest['output_sha256']={f.name:sha(f) for f in sorted(out.glob('*.jsonl'))}
    (out/'split_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in manifest.items() if k in ('dev','test','checks')},ensure_ascii=False,indent=2))

if __name__=='__main__': main()
