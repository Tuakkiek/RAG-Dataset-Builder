"""Finalize reviewed Gold using supplied historical split artifacts, without resampling.

Run --apply to sync; --validate-only to audit; --freeze to create a checksummed
gold_eval_v1.0 snapshot only after every check and regression test passes.
"""
import argparse
import ast
import copy
import itertools
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import prepare_gold_eval as prep
import split_gold_eval as split

ROOT = prep.ROOT
OUT = ROOT/'reports/gold_evidence_review/finalization'
PDF = 'TLieu-timthem/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/EN_UM_UCB_000_lec01.pdf'
NOTE = 'Tài liệu nguồn trang PDF 85 dùng dấu bằng sai cho quy tắc Resolution. Resolvent là hệ quả logic của hai mệnh đề cha, không tương đương logic với phép hội của chúng. Đáp án và rubric đã được hiệu chỉnh kiến thức theo yêu cầu người quản lý ngày 2026-12-02; Evidence nguyên văn được bảo toàn, kể cả lỗi ký hiệu trong nguồn.'
ANSWER = 'Để chứng minh mệnh đề P bằng phản chứng, kết hợp tập tiên đề Γ với phủ định ¬P, rồi đưa các công thức về dạng mệnh đề (clause) thích hợp. Áp dụng quy tắc Resolution để suy ra và bổ sung các mệnh đề mới: chẳng hạn từ A ∨ B và ¬B ∨ C suy ra resolvent A ∨ C bằng cách loại cặp literal đối ngẫu B và ¬B. Resolvent là hệ quả logic của hai mệnh đề cha: ((A ∨ B) ∧ (¬B ∨ C)) ⊨ (A ∨ C); không khẳng định phép hội ban đầu tương đương logic với A ∨ C. Tiếp tục phân giải cho đến khi suy ra mệnh đề rỗng □, biểu thị mâu thuẫn. Khi đó Γ ∪ {¬P} không thỏa được, nên Γ ⊨ P.'
POINTS = ['Kết hợp tập tiên đề Γ với phủ định ¬P và chuyển về dạng clause để chứng minh bằng phản chứng.',
          'Resolution từ A ∨ B và ¬B ∨ C suy ra resolvent A ∨ C bằng cách loại cặp literal đối ngẫu.',
          'Resolvent là hệ quả logic của hai mệnh đề cha; không tương đương logic với phép hội ban đầu.',
          'Suy ra mệnh đề rỗng □ biểu thị mâu thuẫn, chứng minh Γ ∪ {¬P} không thỏa được và Γ ⊨ P.']
FORBIDDEN = ['Không khẳng định (A ∨ B) ∧ (¬B ∨ C) tương đương logic với A ∨ C.',
             'Không coi Resolution là phép rút gọn đại số của phép hội; đây là quy tắc suy diễn bảo toàn hệ quả logic.',
             'Không bỏ bước thêm phủ định mục tiêu ¬P vào tập tiên đề.',
             'Không khẳng định cặp literal cùng dấu có thể bị loại bằng Resolution.',
             'Không coi việc chưa tìm được mệnh đề rỗng là bằng chứng P sai.']


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def norm(s):
    return re.sub(r'\s+', ' ', s.casefold()).strip()


def verify_provenance(gold):
    original = ROOT/'data/evaluation/split_manifest.json'
    script = ROOT/'data/evaluation/split_gold_eval.py'
    assert original.is_file() and script.is_file(), 'Both supplied original split artifacts required'
    history = OUT/'original_split_artifacts'
    history.mkdir(parents=True, exist_ok=True)
    for p in (original, script):
        target = history/p.name
        if target.exists():
            assert target.read_bytes() == p.read_bytes(), 'Historical artifact changed'
        else:
            shutil.copyfile(p, target)
    m = load(original)
    tree = ast.parse(script.read_text(encoding='utf-8-sig'))
    constants = {n.targets[0].id:ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                 and n.targets[0].id in ('SEED','QUOTAS','DIFFICULTY')}
    assert constants['SEED'] == m['seed'] == 42
    current = load(split.MANIFEST)
    result = dict(seed=42, strategy=m['strategy'], original_artifacts_sha256={
        p.name:split.sha256(p) for p in (original,script)}, original_script_executed=False,
        seed_and_constraints_verified_by='Static AST and source review; optimizer never executed', splits={})
    for name, filename in [('dev','dev_30.jsonl'),('test','test_120.jsonl')]:
        rows = prep.read_jsonl(split.SPLITS/filename)
        ids = [g['id'] for g in rows]
        expected = m[name]['question_ids']
        result['splits'][name] = dict(count=len(ids), membership_match=set(ids)==set(expected),
            order_match=ids==expected, missing=sorted(set(expected)-set(ids)), added=sorted(set(ids)-set(expected)))
        assert ids == expected == current[name+'_question_ids'], result
        assert dict(Counter(g['difficulty'] or 'unlabeled' for g in rows)) == m[name]['difficulty']
        assert dict(Counter(g['category'] for g in rows)) == m[name]['categories']
        assert dict(Counter(g['language'] for g in rows)) == m[name]['languages']
        if name=='dev':
            assert Counter(g['difficulty'] for g in rows)==Counter(constants['DIFFICULTY'])
            for category,(vi,en) in constants['QUOTAS'].items():
                assert Counter(g['language'] for g in rows if g['category'].startswith(category+'_'))==Counter(vi=vi,en=en)
        actual_variants = prep.variants_for(rows)
        # Preserve current variant IDs and text, verify historical IDs by deterministic alias.
        aliases = [f"{v['question_id']}-V{v['variant_index']:02}" for v in actual_variants]
        assert aliases == m[name]['variant_ids']
        result['splits'][name]['variant_order_and_parent_links_match'] = True
    linked = defaultdict(set)
    for g in gold:
        for key in ('relevant_chunk_ids','relevant_parent_ids'):
            for value in g[key]:
                linked[(key,value)].add(g['id'])
        for e in g['evidence']:
            linked[('quote',e['doc_id'],norm(e.get('quote_clean') or e['quote']))].add(g['id'])
    pairs = set()
    for ids in linked.values():
        for a,b in itertools.combinations(sorted(ids),2):
            pairs.add((a,b))
    for a,b in itertools.combinations(gold,2):
        if a['language']==b['language'] and SequenceMatcher(None,norm(a['question']),norm(b['question']),autojunk=False).ratio()>=.88:
            pairs.add(tuple(sorted((a['id'],b['id']))))
    dev = set(m['dev']['question_ids'])
    assert all((a in dev)==(b in dev) for a,b in pairs)
    assert all((a in dev)==(b in dev) for a,b in m['checks']['grouped_question_pairs'])
    result['group_constraints_pass'] = True
    result['grouped_pairs_checked'] = sorted(pairs)
    result['historical_warning_quota'] = '3 of the original 15 missing-evidence questions in Dev; historical only, not reapplied after correction'
    backup = ROOT/'reports/gold_evidence_review/backup/data/evaluation'
    result['historical_gold_checksum_match'] = split.sha256(backup/'processed/gold_eval_150.jsonl')==m['source_sha256']['gold_eval_150.jsonl']
    result['historical_split_checksums_match'] = all(split.sha256(backup/'splits'/f)==m['output_sha256'][f] for f in ('dev_30.jsonl','test_120.jsonl'))
    assert result['historical_gold_checksum_match'] and result['historical_split_checksums_match']
    dump(OUT/'provenance_verification.json', result)
    return m, result


def expected_sources(backup):
    sources = prep.load_sources(backup/'gold')
    result = [(ROOT/'data/evaluation/gold'/p.name, copy.deepcopy(rows)) for p,rows in sources]
    for _, rows in result:
        for g in rows:
            if g['id']=='GOLD-01-017':
                g.update(answer=ANSWER, key_points=POINTS, must_not_claim=FORBIDDEN,
                         evidence_clean=None, source_quality_notes=[NOTE])
                g.pop('needs_manual_review',None)
            if g['id']=='GOLD-09-016':
                g['source_file']=PDF
                g.pop('needs_manual_review',None)
                g['source_verification']=dict(status='verified_original_pdf',pdf_path=PDF,
                    pdf_sha256=split.sha256(ROOT/PDF),pdf_page=41,page_index=40,page_count=74,
                    document='CS 188: Artificial Intelligence, Introduction, Fall 2025, University of California, Berkeley',
                    method='PDF title/count/text and rendered page 41 visually checked; MinerU _SUCCESS source basename and 74-page count agree')
    return result


def run(args):
    OUT.mkdir(parents=True,exist_ok=True)
    backup = OUT/'backup_before_finalization'
    if not backup.exists():
        shutil.copytree(ROOT/'data/evaluation/gold',backup/'gold')
        shutil.copytree(prep.PROCESSED,backup/'processed')
        shutil.copytree(split.SPLITS,backup/'splits')
    old = prep.read_jsonl(backup/'processed/gold_eval_150.jsonl')
    historical, provenance = verify_provenance(old)
    sources = expected_sources(backup)
    for p, rows in sources:
        current = prep.read_jsonl(p)
        original = prep.read_jsonl(backup/'gold'/p.name)
        assert current in (rows,original), 'Unrelated source edits: '+str(p)
        if args.apply and current != rows:
            prep.write_jsonl(p,rows)
        else:
            assert current==rows, 'Run --apply first'
    refs, parents, counts = prep.load_references(sources)
    gold = prep.normalize(prep.load_sources(),refs)
    for a,b in zip(old,gold):
        assert a['id']==b['id']
        keys = ['question','query_variants','language','relevant_doc_ids','relevant_chunk_ids','relevant_parent_ids']
        assert all(a[k]==b[k] for k in keys)
        assert [e['quote'] for e in a['evidence']]==[e['quote'] for e in b['evidence']]
        if a['id']!='GOLD-01-017':
            assert a['answer']==b['answer']
        else:
            assert all({k:v for k,v in x.items() if k!='quote_clean'}=={k:v for k,v in y.items() if k!='quote_clean'} for x,y in zip(a['evidence'],b['evidence']))
    for p,rows in [(prep.PROCESSED/'gold_eval_150.jsonl',gold),(prep.PROCESSED/'query_variants_150.jsonl',prep.variants_for(gold))]:
        if args.apply:
            prep.write_jsonl(p,rows)
        else:
            assert prep.read_jsonl(p)==rows
    report,traces=prep.validate(gold,refs,parents)
    report['dataset_counts']=counts
    assert not report['errors'] and not report['warnings'], report
    dump(prep.PROCESSED/'validation_report.json', report)
    prep.write_jsonl(OUT/'page_traces_final.jsonl',traces)
    m=load(split.MANIFEST)
    if args.apply:
        m.update(random_seed=42, original_split_method=historical['strategy'],
            provenance='Verified supplied original manifest and script against ordered IDs and historical checksums',
            provenance_verification=provenance, original_artifacts_directory='reports/gold_evidence_review/finalization/original_split_artifacts',
            limitations=['Question-level split; one source document is shared by Dev/Test. Not a document holdout.',
                'Original near-duplicate grouping is lexical (SequenceMatcher >= 0.88) and shared-label based.',
                'Source GOLD-01-017 contains an incorrect equality sign; quotations retain it, corrected answer/rubric explicitly reject equivalence.'])
        dump(split.MANIFEST,m)
    assert m['random_seed']==42 and m['original_split_method']==historical['strategy']
    split.rebuild(validate_only=not args.apply)
    protected=load(ROOT/'reports/gold_evidence_review/protected_sha256_before.json')
    changed=[p for p,h in protected.items() if split.sha256(ROOT/p)!=h]
    assert not changed, changed
    tests=[]
    for command in ([sys.executable,'-m','unittest','discover','-s','scripts','-p','test_gold*.py','-v'],
                    [sys.executable,'scripts/build_gold_eval_01_02.py','--validate-only','--verify-pdf']):
        done=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
        logfile=OUT/('regression_tests.log' if '-m' in command else 'legacy_validation.log')
        logfile.write_text(done.stdout+'\n'+done.stderr,encoding='utf-8')
        tests.append(dict(command=command,exit_code=done.returncode))
        assert done.returncode==0, logfile
    final=dict(version='gold_eval_v1.0',validation=report,provenance=provenance,
        protected_files_verified=len(protected),protected_files_changed=changed,
        chunk_sha256=protected['data/chunked/chunks.jsonl'],parent_sha256=protected['data/chunked/parents.jsonl'],
        gold_sha256=split.sha256(prep.PROCESSED/'gold_eval_150.jsonl'),tests=tests,
        remaining_validation_warnings=[], known_limitations=load(split.MANIFEST)['limitations'],
        question_changes=0,answer_changes=['GOLD-01-017'],evidence_quote_changes=0,
        dev_test_membership_and_order_preserved=True, frozen=False)
    prep.write_jsonl(OUT/'manual_review_required.jsonl',[])
    if args.freeze:
        release=ROOT/'data/evaluation/releases/gold_eval_v1.0'
        paths=list((ROOT/'data/evaluation/gold').glob('*.jsonl'))+list(prep.PROCESSED.glob('*'))+list(split.SPLITS.glob('*'))
        paths+=[OUT/'original_split_artifacts'/name for name in ('split_manifest.json','split_gold_eval.py')]
        paths+=[ROOT/'scripts'/name for name in ('prepare_gold_eval.py','split_gold_eval.py','finalize_gold_eval.py','test_gold_evidence_review.py','test_gold_finalization.py')]
        hashes={}
        for p in paths:
            if not p.is_file():
                continue
            rel=p.relative_to(ROOT)
            target=release/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists():
                assert target.read_bytes()==p.read_bytes(), 'Frozen release differs; create a new version'
            else:
                shutil.copyfile(p,target)
            hashes[rel.as_posix()]=split.sha256(target)
        final['frozen']=True
        final['release_directory']=release.relative_to(ROOT).as_posix()
        dump(release/'release_manifest.json',dict(version='gold_eval_v1.0',date='2026-12-02',status='frozen',
            gold_sha256=final['gold_sha256'],files_sha256=hashes,external_source_pdf=dict(path=PDF,sha256=split.sha256(ROOT/PDF)),
            limitations=final['known_limitations'],validation_errors=0,validation_warnings=0))
    elif (ROOT/'data/evaluation/releases/gold_eval_v1.0/release_manifest.json').is_file():
        release=ROOT/'data/evaluation/releases/gold_eval_v1.0'
        locked=load(release/'release_manifest.json')
        assert locked['gold_sha256']==final['gold_sha256']
        for path,digest in locked['files_sha256'].items():
            assert split.sha256(release/path)==digest, 'Frozen artifact altered: '+path
            assert split.sha256(ROOT/path)==digest, 'Working file differs from frozen release: '+path
        final['frozen']=True
        final['release_directory']=release.relative_to(ROOT).as_posix()
    dump(OUT/'finalization_summary.json',final)
    write_report(final)
    prior=OUT/'prior_review_reports'
    prior.mkdir(exist_ok=True)
    review=ROOT/'reports/gold_evidence_review'
    for name in ('manual_review_required.jsonl','evidence_review_summary.json','final_validation.json','evidence_review_report.md'):
        source=review/name
        if not (prior/name).exists():
            shutil.copyfile(source,prior/name)
    prep.write_jsonl(review/'manual_review_required.jsonl',[])
    dump(review/'final_validation.json',dict(errors=report['errors'],warnings=report['warnings'],
         finalization_summary='finalization/finalization_summary.json',gold_sha256=final['gold_sha256'],
         protected_files_changed=changed,dev_test_membership_and_order_preserved=True))
    summary=load(prior/'evidence_review_summary.json')
    summary.update(status='superseded_by_finalization',current_state='finalization/finalization_summary.json',
         final_validation_errors=0,final_validation_warnings=0,manual_review_remaining=0,
         original_split_seed=42,original_split_method=historical['strategy'],
         ready_for_unqualified_chunking_baseline=False,
         readiness_reason='Finalized for RAG experiments with documented benchmark limitations; see finalization report.',
         frozen_version='gold_eval_v1.0' if final['frozen'] else None)
    dump(review/'evidence_review_summary.json',summary)
    banner='> CẬP NHẬT 2026-12-02: Các kết luận dưới đây là lịch sử review ban đầu. Đã hiệu chỉnh GOLD-01-017, tìm thấy PDF GOLD-09-016 và xác minh provenance seed 42. Trạng thái hiện tại: 0 lỗi, 0 cảnh báo validation; xem [báo cáo hoàn tất](finalization/finalization_report.md). Hồ sơ cũ được lưu tại finalization/prior_review_reports/.\n\n'
    (review/'evidence_review_report.md').write_text(banner+(prior/'evidence_review_report.md').read_text(encoding='utf-8'),encoding='utf-8')
    print(json.dumps(final,ensure_ascii=False,indent=2))


def write_report(final):
    text=f'''# Hoàn tất Gold Evidence Review và gold_eval_v1.0

Ngày: 2026-12-02 (Asia/Saigon). Trạng thái đóng băng: {final['frozen']}.

## GOLD-01-017

{NOTE}

Đáp án hiệu chỉnh: {ANSWER}

Giữ nguyên câu hỏi, ID, nhãn Child/Parent/Doc, mọi quote nguyên văn và tài liệu nguồn. evidence_clean/quote_clean của đoạn chứa công thức sai được đặt null để không tiếp tục phát tán diễn giải sai. Cập nhật key_points, must_not_claim; note chất lượng nguồn đi cùng Gold và Query Variants. Phần mệnh đề rỗng là hiệu chỉnh kiến thức được người quản lý cho phép, không được trình bày như trích dẫn mới từ nguồn.

## GOLD-09-016

Đã tìm thấy PDF gốc ở `{PDF}`. 74 trang, CS188 Introduction Fall 2025, Berkeley; PDF trang 41 (index 40) đã đối chiếu nội dung và xem ảnh render. _SUCCESS.json MinerU ghi cùng tên và 74 trang. Cập nhật đường dẫn đến tệp thật, không tạo/sửa/copy PDF hay gán sang tài liệu khác. Mọi quote và nhãn giữ nguyên. Trang 42 lặp nội dung với thêm dòng cuối; Evidence khai báo trang 41 khớp đầy đủ.

## Nguồn gốc Dev/Test

Đã lưu riêng hai file gốc tại `original_split_artifacts/` cùng SHA-256. Đã đọc mã nguồn bằng AST, không chạy script/optimizer. Seed 42; quota theo nhóm/ngôn ngữ và độ khó (kể cả unlabeled), gom Child/Parent/quote chung và câu cùng ngôn ngữ gần trùng >=0.88; mục tiêu giảm tài liệu chung và tie-break ngẫu nhiên có seed. Ràng buộc lịch sử 3/15 câu thiếu Evidence trong Dev không áp lại sau khi sửa nhãn.

30 ID Dev và 120 ID Test khớp cả thành phần lẫn thứ tự trong manifest gốc, manifest hiện tại và JSONL. Hash Gold trước review và hai split trong backup khớp hash lịch sử. Đã kiểm tra quota và gom nhóm hiện tại, không có giao Child/Parent/quote mới. Một tài liệu chung giữ nguyên. ID Query Variants hiện tại dùng -QV-xx do pipeline khôi phục trước đó; alias lịch sử -Vxx đã đối chiếu đúng thứ tự và câu gốc, không thay ID hay nội dung hiện tại. Các checksum cũ chỉ lưu làm lịch sử; manifest hiện tại dùng hash bản đã hiệu chỉnh.

## Validation và tính toàn vẹn

150 Gold, 150 biến thể, 75 vi/75 en; Dev 30/Test 120. 170 nhãn Child, 155 nhãn Parent, 171 Evidence. 0 lỗi và 0 cảnh báo validation; tất cả quote khớp Child và block/trang MinerU. Đáp án chỉ đổi GOLD-01-017 theo yêu cầu. SHA-256 của {final['protected_files_verified']} tệp được bảo vệ khớp trước review, gồm chunks/parents và toàn bộ raw, 380 structured_content, src và metadata.

SHA-256 Gold cuối: `{final['gold_sha256']}`.

Toàn bộ hồi quy và validator tương thích cũ đã đạt; log ở `regression_tests.log` và `legacy_validation.log`. Chi tiết kiểm tra provenance ở `provenance_verification.json`; các trang/block cuối ở `page_traces_final.jsonl`; bản sao dữ liệu ngay trước hiệu chỉnh ở `backup_before_finalization/`. Báo cáo review cũ là hồ sơ lịch sử; báo cáo này và finalization_summary.json là trạng thái hiện tại, thay thế các kết luận cũ về ba vấn đề còn mở.

## Giới hạn và sử dụng

Không còn trường hợp cần rà soát thủ công. Benchmark vẫn có lỗi dấu bằng trong tài liệu nguồn (đã chú thích và sửa đáp án), split ở mức câu hỏi dùng chung một tài liệu; phát hiện câu gần trùng dựa từ vựng không đảm bảo bắt mọi paraphrase ngữ nghĩa. Không tuyên bố đã thẩm định ngữ nghĩa lại toàn bộ 150 đáp án. Phiên bản có thể dùng cho thực nghiệm RAG với các giới hạn công bố này khi trạng thái frozen=true.

Snapshot ở `data/evaluation/releases/gold_eval_v1.0/`; `release_manifest.json` ghi SHA-256 từng file. Không ghi đè snapshot khác nội dung; thay đổi sau này cần phiên bản mới. Mã chia tập gốc trong snapshot chỉ là hồ sơ provenance, không được chạy để tạo split mới.

Chạy kiểm tra: `.venv/Scripts/python.exe scripts/finalize_gold_eval.py --validate-only`.
Đóng băng sau kiểm tra: `.venv/Scripts/python.exe scripts/finalize_gold_eval.py --validate-only --freeze`.
Script review_gold_evidence.py cũ tái lập giai đoạn review ban đầu, sẽ từ chối Gold đã hiệu chỉnh vì kiểm tra thay đổi không liên quan; không dùng --apply của script cũ cho phiên bản này.
'''
    (OUT/'finalization_report.md').write_text(text,encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--validate-only',action='store_true')
    parser.add_argument('--freeze',action='store_true')
    run(parser.parse_args())
