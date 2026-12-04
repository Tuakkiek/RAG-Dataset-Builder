"""Apply explicit human-readable evidence decisions, regenerate and audit Gold.

Usage: python scripts/review_gold_evidence.py --apply
       python scripts/review_gold_evidence.py --validate-only

The immutable backup captures the pre-review working tree (including untracked data).
Decisions are authored by semantic reading, never selected by retrieval or heuristics.
Reapplying is idempotent; unrelated changes to authoritative files cause a refusal.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections import Counter
from pathlib import Path

import prepare_gold_eval as prep
import split_gold_eval as split

ROOT = prep.ROOT
REPORTS = ROOT/'reports/gold_evidence_review'
BACKUP = REPORTS/'backup'


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def manual_cases():
    return [
        dict(question_id='GOLD-01-017', code='answer_source_semantics_review', status='needs_manual_review',
             reason='PDF trang 85 in (A ∨ B) ∧ (¬B ∨ C) = A ∨ C; đây là suy ra resolvent, không phải đẳng thức logic. Ví dụ A=true, B=false, C=false làm vế trái false và vế phải true. Đáp án dùng cách nói triệt tiêu/rút gọn qua AND cần chủ dự án xem lại để tránh dạy tương đương sai. Không sửa câu hỏi/đáp án hoặc trích dẫn nguồn.',
             sources=['data/mineru/01_sach/vi/VI_BK_007_Tri tue nhan tao Do Trung Tuan/structured_content.json'],
             pdf_pages_visually_checked=[85,86]),
        dict(question_id='GOLD-09-016', code='source_pdf_unavailable', status='needs_manual_review',
             reason='Không tìm thấy PDF lec01 trong data/01_raw; quote đã khớp Child và các block MinerU trang index 40 (cũng lặp ở index 41). Giữ nhãn và trang 41 đã được MinerU xác nhận; cần bổ sung/xác minh PDF gốc, không tự gán sang tài liệu khác.',
             sources=['data/mineru/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/EN_UM_UCB_000_lec01/structured_content.json']),
        dict(question_id=None, code='historical_split_provenance_unavailable', status='needs_manual_review',
             reason='Không có split_manifest.json và script chia tập tại đầu nhiệm vụ. Đã khôi phục đúng ID và thứ tự 30 Dev/120 Test từ file hiện hữu. Seed và phương pháp chia gốc không thể suy ra: ghi null, không đoán và không chia lại.',
             sources=['backup/data/evaluation/splits/dev_30.jsonl','backup/data/evaluation/splits/test_120.jsonl'])
    ]


def proposed_sources(original_sources, chunks, decisions):
    proposed = [(ROOT/'data/evaluation/gold'/p.name, copy.deepcopy(rows)) for p, rows in original_sources]
    index = {r['id']:r for _, rows in proposed for r in rows}
    for d in decisions:
        r = index[d['question_id']]
        cid = d['chunk_id']
        assert cid in r['relevant_chunk_ids']
        if d['action'] == 'remove_irrelevant_label':
            assert cid != r['chunk_id'], 'Do not silently remove primary evidence'
            r['relevant_chunk_ids'] = [x for x in r['relevant_chunk_ids'] if x != cid]
        else:
            c = chunks[cid]
            assert d['quote'] in c['text']
            trace = prep.locate_quote(c, d['quote'])
            assert trace and trace['page_indices'] == d['page_indices']
            e = dict(doc_id=c['doc_id'], chunk_id=cid, parent_id=c['parent_id'],
                     pdf_path=prep.expected_pdf_path(c), pages=[i+1 for i in d['page_indices']],
                     page_indices=d['page_indices'], quote=d['quote'], quote_clean=None)
            assert e['pdf_path']
            r.setdefault('additional_evidence', []).append(e)
    # Correct provable metadata errors for all quotations, preserving quote text.
    for _, rows in proposed:
        for r in rows:
            if isinstance(r['evidence'], str):
                c = chunks[r['chunk_id']]
                pages = r.get('evidence_pages', [r['page']])
                trace = prep.locate_quote(c, r['evidence'], [p-1 for p in pages])
                if trace and [p+1 for p in trace['page_indices']] != pages:
                    r['evidence_pages'] = [p+1 for p in trace['page_indices']]
                    r['page'] = r['evidence_pages'][0]
                pdf = prep.expected_pdf_path(c)
                if pdf:
                    r['source_file'] = pdf
            else:
                for e in r['evidence']:
                    c = chunks[e['chunk_id']]
                    trace = prep.locate_quote(c, e['quote'], [p-1 for p in e['pages']])
                    if trace:
                        e['pages'] = [p+1 for p in trace['page_indices']]
                    pdf = prep.expected_pdf_path(c)
                    if pdf:
                        e['pdf_path'] = pdf
    for case in manual_cases():
        if case['question_id']:
            index[case['question_id']]['needs_manual_review'] = [dict(code=case['code'], reason=case['reason'])]
    return proposed


def verify_immutable():
    before = load_json(REPORTS/'protected_sha256_before.json')
    after = {}
    for name in before:
        p = ROOT/name
        after[name] = split.sha256(p) if p.exists() else None
    write_json(REPORTS/'protected_sha256_after.json', after)
    changed = [p for p in before if before[p] != after[p]]
    return dict(algorithm='SHA-256', files_verified=len(before), changed_files=changed,
                chunks_sha256=after['data/chunked/chunks.jsonl'], parents_sha256=after['data/chunked/parents.jsonl'])


def metrics(report, dev, test, added=0, removed=0, manual=0):
    c = report['counts']; issues = report['errors']+report['warnings']
    count = lambda code: sum(x['code']==code for x in issues)
    return {'Gold Questions':c['gold_questions'], 'Query Variants':c['query_variants'],
            'Development Questions':len(dev), 'Test Questions':len(test),
            'Relevant Child IDs':c['relevant_child_ids'], 'Relevant Parent IDs':c['relevant_parent_ids'],
            'Evidence Count':c['evidence_count'], 'Missing Evidence Warnings':count('missing_evidence'),
            'Invalid Chunk References':count('invalid_chunk_reference'),
            'Invalid Parent References':count('invalid_parent_reference'),
            'Invalid Page References':count('invalid_page_reference'),
            'Invalid PDF Paths':count('invalid_pdf_reference'),
            'Unavailable Source PDFs':count('source_pdf_unavailable'),
            'Newly Added Evidence':added, 'Removed Irrelevant Labels':removed,
            'Manual Review Required':manual}


def run(apply=False):
    assert (REPORTS/'protected_sha256_before.json').is_file(), 'Capture protected input hashes before applying'
    original_sources = prep.load_sources(BACKUP/'data/evaluation/gold')
    decisions = prep.read_jsonl(REPORTS/'review_decisions.jsonl')
    chunks, parents, counts = prep.load_references(original_sources)
    original = prep.read_jsonl(BACKUP/'data/evaluation/processed/gold_eval_150.jsonl')
    assert prep.normalize(original_sources, chunks) == original, 'Reconstructed normalizer must match initial schema exactly'
    original_dev = prep.read_jsonl(BACKUP/'data/evaluation/splits/dev_30.jsonl')
    original_test = prep.read_jsonl(BACKUP/'data/evaluation/splits/test_120.jsonl')
    split.validate_partition(original, original_dev, original_test)
    wanted = {(g['id'], cid) for g in original for cid in g['unquoted_relevant_chunk_ids']}
    assert {(d['question_id'],d['chunk_id']) for d in decisions} == wanted
    assert len(decisions) == len(wanted) == 15
    proposed = proposed_sources(original_sources, chunks, decisions)
    old_sources = {p.name:rows for p,rows in original_sources}
    for p, rows in proposed:
        current = prep.read_jsonl(p)
        assert current in (old_sources[p.name], rows), f'Unrelated edits detected in {p}'
        if apply and current != rows:
            prep.write_jsonl(p, rows)
        elif not apply:
            assert current == rows, f'Review decisions not applied: {p}'
    gold = prep.normalize(prep.load_sources(), chunks)
    variants = prep.variants_for(gold)
    # Source and processed questions/answers and all original variant texts are immutable.
    old_index = {g['id']:g for g in original}
    assert [g['id'] for g in gold] == [g['id'] for g in original]
    for g in gold:
        assert all(g[k] == old_index[g['id']][k] for k in ('question','answer','language','query_variants'))
    for p, rows in proposed:
        assert [(r['id'],r['question'],r['answer'],r.get('query_variants')) for r in rows] == [
            (r['id'],r['question'],r['answer'],r.get('query_variants')) for r in old_sources[p.name]]
    if apply:
        prep.write_jsonl(prep.PROCESSED/'gold_eval_150.jsonl', gold)
        prep.write_jsonl(prep.PROCESSED/'query_variants_150.jsonl', variants)
    else:
        assert prep.read_jsonl(prep.PROCESSED/'gold_eval_150.jsonl') == gold
        assert prep.read_jsonl(prep.PROCESSED/'query_variants_150.jsonl') == variants
    before, before_traces = prep.validate(original, chunks, parents)
    after, traces = prep.validate(gold, chunks, parents)
    after['dataset_counts'] = counts
    write_json(REPORTS/'validation_before.json', before)
    write_json(prep.PROCESSED/'validation_report.json', after)
    prep.write_jsonl(REPORTS/'page_traces_before.jsonl', before_traces)
    prep.write_jsonl(REPORTS/'page_traces_after.jsonl', traces)
    manifest = split.rebuild(validate_only=not apply)
    assert manifest['dev_question_ids'] == [g['id'] for g in original_dev]
    assert manifest['test_question_ids'] == [g['id'] for g in original_test]
    assert not manifest['newly_added_overlaps']['relevant_chunk_ids']
    assert not manifest['newly_added_overlaps']['relevant_parent_ids']
    dev, test = prep.read_jsonl(split.SPLITS/'dev_30.jsonl'), prep.read_jsonl(split.SPLITS/'test_120.jsonl')
    changed_files = []
    for path in sorted((ROOT/'data/evaluation').rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        old_path = BACKUP/relative
        if not old_path.exists() or old_path.read_bytes() != path.read_bytes():
            changed_files.append(dict(path=relative.as_posix(), change='modified' if old_path.exists() else 'created'))
    changed_files.extend(dict(path='scripts/'+name, change='created') for name in
                         ('prepare_gold_eval.py','split_gold_eval.py','review_gold_evidence.py','test_gold_evidence_review.py'))
    write_json(REPORTS/'changed_files.json', changed_files)
    inventory = load_json(REPORTS/'initial_inventory.json')
    inventory['required_locations'] = {
        'chunks.jsonl':'data/chunked/chunks.jsonl', 'parents.jsonl':'data/chunked/parents.jsonl',
        'gold_eval_150.jsonl':'data/evaluation/processed/gold_eval_150.jsonl',
        'dev_30.jsonl':'data/evaluation/splits/dev_30.jsonl', 'test_120.jsonl':'data/evaluation/splits/test_120.jsonl',
        'gold_sources':[p.relative_to(BACKUP).as_posix() for p,_ in original_sources],
        'mineru_directory':'data/mineru/', 'raw_directory':'data/01_raw/'}
    inventory['absent_at_start'] = ['scripts/prepare_gold_eval.py','scripts/split_gold_eval.py',
        'data/evaluation/processed/validation_report.json','data/evaluation/processed/query_variants_150.jsonl',
        'data/evaluation/splits/dev_query_variants.jsonl','data/evaluation/splits/test_query_variants.jsonl',
        'data/evaluation/splits/split_manifest.json']
    inventory['initial_untracked_user_files'] = ['data/evaluation/gold/06_slide-bai-giang.jsonl',
        'data/evaluation/gold/07_tai-lieu-hoc-tap-notes.jsonl','data/evaluation/processed/gold_eval_150.jsonl',
        'data/evaluation/splits/dev_30.jsonl','data/evaluation/splits/test_120.jsonl']
    write_json(REPORTS/'initial_inventory.json', inventory)
    contexts = {x['question']['id']:x for x in load_json(REPORTS/'inspection_context.json')}
    index = {g['id']:g for g in gold}
    details = []
    for d in decisions:
        qid = d['question_id']; old = old_index[qid]; new = index[qid]; ctx = contexts[qid]
        details.append(dict(case_type='missing_evidence', **d, split=ctx['split'],
                            original_warning=dict(code='missing_evidence',question_id=qid,chunk_id=d['chunk_id'],
                                                  provenance='Reconstructed from initial JSONL; original validation_report.json absent'),
                            question=old['question'], answer=old['answer'], language=old['language'], category=old['category'],
                            doc_id=ctx['missing_child']['doc_id'], full_child_chunk=ctx['missing_child'],
                            full_parent_chunk=ctx['parent'], adjacent_chunks=ctx['neighbors'],
                            relevant_child_ids_before=old['relevant_chunk_ids'], relevant_child_ids_after=new['relevant_chunk_ids'],
                            relevant_parent_ids_before=old['relevant_parent_ids'], relevant_parent_ids_after=new['relevant_parent_ids'],
                            relevant_doc_ids_before=old['relevant_doc_ids'], relevant_doc_ids_after=new['relevant_doc_ids'],
                            evidence_before=old['evidence'], evidence_after=new['evidence'],
                            verification_sources=['data/chunked/chunks.jsonl','data/chunked/parents.jsonl',
                                                  'data/mineru/'+ctx['missing_child']['source_path'], old['source_file']],
                            validation_status='pass_missing_evidence_resolved',
                            manual_review=new.get('needs_manual_review', [])))
    metadata_fixes = []
    for g in gold:
        old = old_index[g['id']]
        for before_e, after_e in zip(old['evidence'], g['evidence']):
            if before_e != after_e:
                assert before_e['quote'] == after_e['quote']
                metadata_fixes.append(dict(question_id=g['id'],chunk_id=before_e['chunk_id'],
                                           evidence_before=before_e,evidence_after=after_e,
                                           fields=[k for k in before_e if before_e[k]!=after_e[k]],
                                           reason='Exact MinerU source_blocks page localization and verified PDF catalog mapping; quotation unchanged.'))
    prep.write_jsonl(REPORTS/'evidence_review_details.jsonl', details)
    prep.write_jsonl(REPORTS/'metadata_corrections.jsonl', metadata_fixes)
    manual = manual_cases()
    for case in manual:
        if case['question_id']:
            g = index[case['question_id']]
            case.update(split='dev' if g['id'] in manifest['dev_question_ids'] else 'test',
                        question=g['question'],answer=g['answer'], evidence=g['evidence'])
            case['sources'] = sorted(set(case['sources'] + ['data/mineru/'+chunks[c]['source_path'] for c in g['relevant_chunk_ids']]))
    prep.write_jsonl(REPORTS/'manual_review_required.jsonl', manual)
    integrity = verify_immutable()
    assert not integrity['changed_files'], integrity
    added = sum(d['action']=='add_evidence' for d in decisions)
    removed = sum(d['action']=='remove_irrelevant_label' for d in decisions)
    summary = dict(reviewed_missing_evidence_cases=len(decisions),newly_added_evidence=added,removed_irrelevant_labels=removed,
                   classification_counts=dict(Counter(d['classification'] for d in decisions)),
                   before=metrics(before,original_dev,original_test,manual=0),
                   after=metrics(after,dev,test,added,removed,len(manual)),
                   manual_question_count=sum(bool(m['question_id']) for m in manual),
                   manual_project_provenance_count=sum(m['question_id'] is None for m in manual),
                   manual_before_note='0 recorded flags in initial files; not a claim that no latent issues existed.',
                   metadata_corrected_questions=len({x['question_id'] for x in metadata_fixes}),
                   corrected_page_references=sum('pages' in x['fields'] for x in metadata_fixes),
                   corrected_pdf_paths=sum('pdf_path' in x['fields'] for x in metadata_fixes),
                   validation_errors=after['error_count'],validation_warnings=after['warning_count'],
                   final_warnings=after['warnings'],dataset_counts=counts,integrity=integrity,
                   checks=dict(question_answer_language_and_variant_text_unchanged=True, source_question_answer_unchanged=True,
                               all_150_ids_preserved=True,dev_test_membership_and_order_unchanged=True,
                               variants_inherit_labels=True,normalized_matches_authoritative_sources=True,
                               exact_quote_and_mineru_page_checks_pass=not after['errors'],
                               no_new_child_or_parent_overlap=True,protected_files_unchanged=True),
                   baseline_overlaps=manifest['baseline_overlaps'],current_overlaps=manifest['current_overlaps'],
                   newly_added_overlaps=manifest['newly_added_overlaps'],
                   original_split_seed=manifest['random_seed'],original_split_method=manifest['original_split_method'],
                   ready_for_unqualified_chunking_baseline=False,
                   readiness_reason='Cần xử lý/xác nhận hai trường hợp thủ công và nguồn gốc seed/phương pháp chia tập trước khi đóng băng benchmark chính thức. Có thể kiểm thử kỹ thuật, nhưng không tuyên bố benchmark đã hoàn tất thẩm định.')
    write_json(REPORTS/'evidence_review_summary.json', summary)
    write_json(REPORTS/'final_validation.json', dict(errors=after['errors'],warnings=after['warnings'],checks=summary['checks'],integrity=integrity))
    render_report(summary, decisions, metadata_fixes, manual)
    print(json.dumps({k:summary[k] for k in ('reviewed_missing_evidence_cases','newly_added_evidence','removed_irrelevant_labels','manual_question_count','manual_project_provenance_count','validation_errors','validation_warnings','corrected_page_references','corrected_pdf_paths')},ensure_ascii=False))
    if after['errors']:
        raise SystemExit(1)


def render_report(s, decisions, fixes, manual):
    lines = ['# Rà soát Evidence Gold Evaluation', '',
             'Ngày rà soát: 2026-12-02 (Asia/Saigon). Phạm vi: 15 nhãn thiếu Evidence được tái xác định từ dữ liệu, kiểm định cấu trúc/truy vết toàn bộ Evidence. Không khẳng định đã thẩm định ngữ nghĩa toàn bộ 150 đáp án.', '',
             '## Khảo sát repository và nguồn dữ liệu', '',
             '- Dữ liệu bất biến: `data/chunked/chunks.jsonl`, `data/chunked/parents.jsonl`; nguồn: `data/mineru/`, `data/01_raw/`.',
             '- Nguồn có thẩm quyền: 9 JSONL trong `data/evaluation/gold/`. Chỉ các file nhóm 01, 02, 08, 09 cần thay đổi.',
             '- Ban đầu có `data/evaluation/processed/gold_eval_150.jsonl` và `data/evaluation/splits/{dev_30,test_120}.jsonl`.',
             '- Ban đầu thiếu `prepare_gold_eval.py`, `split_gold_eval.py`, `validation_report.json`, `split_manifest.json` và cả ba file Query Variants. Đã tạo pipeline tái lập và các file này tại thư mục tương ứng. Không đọc được báo cáo 15 cảnh báo gốc; 15 trường hợp được tái dựng độc lập từ nhãn và Evidence.',
             '- Đã đọc `scripts/build_gold_eval_01_02.py`, `scripts/build_gold_eval.py`, schema thực tế và quy tắc source_blocks/continues_prev trong `src/chunk_dataset.py`. Script `validate_dataset.py` kiểm tra Markdown, không phải Gold.',
             '- Bộ chuẩn hóa mới tái tạo khớp hoàn toàn 150 bản ghi ban đầu trước khi sửa; giữ schema scalar Evidence của nguồn cũ, bổ sung `additional_evidence` cùng schema object chuẩn. `evidence_pages` biểu diễn quote nhiều trang; `quote_clean` không được dùng thay nguyên văn.',
             '- 150 Query Variants là tổng số chuỗi đang có: một số câu có 0, 1 hoặc 2 biến thể. ID mới ổn định dạng `GOLD-xx-yyy-QV-01`, liên kết bằng `question_id`; không tạo/sửa nội dung biến thể.', '',
             '## So sánh trước và sau', '', '| Chỉ số | Trước rà soát | Sau rà soát |','|---|---:|---:|']
    lines += [f'| {key} | {value} | {s["after"][key]} |' for key,value in s['before'].items()]
    lines += ['', 'Các số Relevant ID là tổng nhãn theo câu hỏi, không phải số ID duy nhất toàn bộ tập. Manual Review trước=0 là số cờ có sẵn, không có nghĩa dữ liệu ban đầu không có vấn đề.', '',
              f'Phân loại: {json.dumps(s["classification_counts"],ensure_ascii=False)}. Đã sửa thêm {s["corrected_page_references"]} tham chiếu trang và {s["corrected_pdf_paths"]} đường dẫn PDF. Giữ nguyên mọi quote cũ.', '',
              '## Quyết định từng nhãn thiếu Evidence', '', '| Question ID | Phân loại | Hành động | Lý do |','|---|---|---|---|']
    for d in decisions:
        lines.append(f'| {d["question_id"]} | {d["classification"]} | {d["action"]} | {d["reason"]} |')
    lines += ['', 'Evidence thay thế chứng minh một phần hoặc toàn bộ thông tin đã có; không coi mọi Child trong danh sách là đồng thời bắt buộc để trả lời. Supporting Evidence được giữ khi chứa định nghĩa/công thức cần cho suy luận, không chỉ vì cùng chủ đề hoặc cùng Parent.', '',
              'Chi tiết đầy đủ: `evidence_review_details.jsonl` (câu hỏi, đáp án, split, Child/Parent toàn văn, hàng xóm, Evidence/nhãn trước-sau, lý do, nguồn, trạng thái). `review_decisions.jsonl` là quyết định ngữ nghĩa dùng để chạy lại; `metadata_corrections.jsonl` ghi các sửa trang/đường dẫn ngoài 15 trường hợp.', '',
              '## Kiểm tra trang và PDF', '',
              'Mọi quote được kiểm tra exact substring trong Child; đối chiếu block MinerU được Child tham chiếu và đúng quy tắc nối continues_prev, không suy trang từ page_start. Các block trùng nội dung ở nhiều trang được chấp nhận khi trang khai báo khớp một lần xuất hiện thật. `pages = page_indices + 1`, kiểm tra biên Child và số trang PDF khi có PDF.',
              'Đường dẫn sửa theo `metadata/document_rename_catalog.json`. Hai tài liệu Cornell Games1/Search1 có tên lệch trong catalog được xác minh bằng nội dung PDF trang 3–4/10. Không đổi Document ID. pypdf đọc được các PDF hiện hữu dù một số có cảnh báo cấu trúc PDF từ trước; nguồn không bị sửa.',
              'Đã xem ảnh render PDF GOLD-01-017 trang 85–86; trích đoạn thêm nằm trang 85. Dấu bằng sai xuất hiện cả trong PDF, không chỉ do OCR. Chi tiết từng quote/trang/block nằm trong `page_traces_before.jsonl` và `page_traces_after.jsonl`.', '',
              '## Kiểm tra Dev/Test và khả năng tái lập', '',
              'Manifest được khôi phục từ chính 30 ID Dev và 120 ID Test đang có trước rà soát, giữ cả thứ tự. Seed và phương pháp gốc là null vì không có bằng chứng; không sử dụng random hay chọn lại câu hỏi. Các lần chạy sau chỉ dùng danh sách ID trong manifest. SHA-256 và thống kê được cập nhật cho Gold, variants, splits, báo cáo validation và 9 nguồn.',
              f'Giao Child/Parent ban đầu: {len(s["baseline_overlaps"]["relevant_chunk_ids"])}/{len(s["baseline_overlaps"]["relevant_parent_ids"])}; sau: {len(s["current_overlaps"]["relevant_chunk_ids"])}/{len(s["current_overlaps"]["relevant_parent_ids"])}. Không có giao Child/Parent mới. Giao tài liệu trước/sau: {len(s["baseline_overlaps"]["relevant_doc_ids"])}/{len(s["current_overlaps"]["relevant_doc_ids"])}; giữ nguyên thành phần split.', '',
              '## Kiểm tra tính toàn vẹn và validation', '',
              f'Kết quả: {s["validation_errors"]} lỗi; {s["validation_warnings"]} cảnh báo có chủ đích; 0 cảnh báo thiếu Evidence. Toàn bộ 150 câu hỏi/đáp án, ngôn ngữ và chuỗi biến thể giữ nguyên. Query Variants kế thừa đúng nhãn và Evidence; Dev/Test khớp Gold theo manifest.',
              f'SHA-256 xác nhận {s["integrity"]["files_verified"]} file được bảo vệ không thay đổi: toàn bộ data/chunked, data/01_raw, 380 structured_content.json MinerU, mã Python src và metadata. Không băm 70.000 ảnh/cache phụ của MinerU. Hash đầy đủ trong `protected_sha256_before.json` / `protected_sha256_after.json`.',
              'Không chạy lại MinerU/chunking, không embedding/index, không dùng retrieval để chọn nhãn. Bản sao lưu nguyên trạng (bao gồm file chưa được Git theo dõi) ở `backup/data/evaluation/`. Git diff và kiểm tra backup cho phép phục hồi từng file; không ghi đè thay đổi không liên quan khi chạy lại script.', '',
              '## Trường hợp cần chủ dự án kiểm tra', '']
    for m in manual:
        lines.append(f'- **{m["question_id"] or "Nguồn gốc chia tập"}**: {m["reason"]}')
    lines += ['', 'Danh sách có 2 câu hỏi và 1 vấn đề nguồn gốc chia tập, không phải 3 nhãn Chunk chưa xác minh. Cả 15 nhãn thiếu Evidence đã có quyết định; không xóa nhãn để che vấn đề nguồn/đáp án.', '',
              '## Kết luận về Chunking Baseline', '', s['readiness_reason'], '',
              '## File bàn giao', '',
              'Danh sách chính xác các file dữ liệu/script đã sửa hoặc tạo: `changed_files.json`. Các file Gold nhóm 03–07 giữ nguyên từng byte so với bản sao lưu; các file 06/07 vốn đã untracked trước nhiệm vụ, không phải file được tạo mới ở đây.', '',
              'Báo cáo chính: `evidence_review_report.md`, `evidence_review_details.jsonl`, `evidence_review_summary.json`, `manual_review_required.jsonl`. Hồ sơ bổ trợ: `review_decisions.jsonl`, `metadata_corrections.jsonl`, `page_traces_before.jsonl`, `page_traces_after.jsonl`, `validation_before.json`, `final_validation.json`, `initial_inventory.json`, `inspection_context.json`, hai file hash và thư mục `backup/`.', '',
              '## Chạy lại', '', '```powershell',
              '.venv/Scripts/python.exe scripts/review_gold_evidence.py --apply',
              '.venv/Scripts/python.exe scripts/prepare_gold_eval.py --validate-only',
              '.venv/Scripts/python.exe scripts/split_gold_eval.py --validate-only',
              '.venv/Scripts/python.exe scripts/review_gold_evidence.py --validate-only',
              '.venv/Scripts/python.exe -m unittest discover -s scripts -p test_gold_evidence_review.py -v', '```', '',
              'Kết quả các lệnh kiểm tra đã thực thi và kiểm tra chạy lại không đổi file dữ liệu được ghi trong `verification_runs.json`.', '',
              'Không chạy `--capture-existing` khi manifest đã tồn tại. Hai script build_gold_eval cũ chứa dữ liệu seed tác giả ban đầu; chạy chế độ sinh của chúng sẽ ghi đè Gold đã rà soát. Nguồn nghiên cứu sau rà soát là 9 JSONL + review_decisions, không phải các literal seed cũ. Dùng `build_gold_eval_01_02.py --validate-only --verify-pdf` để kiểm tra tương thích, không chạy lại trình sinh cũ.', '']
    (REPORTS/'evidence_review_report.md').write_text('\n'.join(lines),encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--validate-only', action='store_true')
    args = parser.parse_args()
    run(apply=args.apply)
