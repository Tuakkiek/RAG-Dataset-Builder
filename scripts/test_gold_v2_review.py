"""Local human-review tests only. No embedding, Test Evaluation or Comparison is run."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from http.server import ThreadingHTTPServer

from embedding_io import atomic_json,read,rows,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_common import RAW_FILES,paths
from gold_v2_review_data import prepare_session
from review_gold_v2 import ReviewStore,handler_for
from test_gold_v2_support import fixture


class GoldV2ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="human-review-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        with redirect_stdout(io.StringIO()):fixture(self.root)
        self.session=self.root/"artifacts/gold_v2_review"
        prepare_session(self.root,self.session,self.root/"reports/gold_v2_migration/review_audit")
        self.store=ReviewStore(self.root,self.session)

    def body(self,qid,intent="approve_question"):
        row=self.store.reviews[qid];dossier=self.store.dossiers[qid]
        return dict(question_id=qid,question_fingerprint=row["question_fingerprint"],reviewer="FIXTURE human action",
                    intent=intent,explicit_confirmation=True,question_answer_variant_checked=True,
                    evidence_pages_source_checked=True,evidence_policy="source_character_union",
                    candidate_decisions={c:"exclude_from_gold" for c in dossier["candidate_equivalent_chunk_ids"]},
                    additional_source_label_decisions={c:"provenance_only_not_required" for c in dossier["additional_source_labels"]},
                    notes="Fixture judgement rationale")

    def test_prepare_has_all_pending_and_correct_schema(self):
        records=list(rows(self.session/"human_reviews.jsonl"))
        self.assertEqual(len(records),4)
        self.assertTrue(all(r["decision"]=="pending" and r["approved_by"] is None and r["approved_at_utc"] is None for r in records))
        self.assertTrue(all(r["question_answer_variant_checked"] is False and r["evidence_pages_source_checked"] is False for r in records))
        approval=read(self.session/"human_approval.json")
        self.assertEqual(approval["schema_version"],"gold_v2_approval_v1")
        self.assertEqual(approval["status"],"awaiting_human_approval")
        self.assertIsNone(approval["review_records_sha256"])

    def test_priority_queue_first_in_files_and_ui(self):
        expected={r["id"] for r in rows(paths(self.root)["release"]/"review_queue.jsonl")}
        ordered=self.store.overview()["items"]
        self.assertEqual({r["question_id"] for r in ordered[:len(expected)]},expected)
        self.assertEqual({r["question_id"] for r in list(rows(self.session/"human_reviews.jsonl"))[:len(expected)]},expected)

    def test_readable_table_contains_full_content_and_labels(self):
        text=(self.session/"review_table.html").read_text(encoding="utf8")
        q=self.store.gold[self.store.order[0]]
        for value in (q["id"],q["question"],q["answer"],q["query_variants"][0],q["evidence"][0]["quote"],
                      q["source_path"],q["relevant_chunk_ids"][0],q["candidate_equivalent_chunk_ids"][0]):
            self.assertIn(value,text)
        self.assertTrue((self.session/"review_table.csv").is_file())

    def test_draft_does_not_approve_even_when_checks_are_true(self):
        qid=self.store.order[0]
        self.store.save(self.body(qid,"save_draft"))
        self.assertEqual(self.store.reviews[qid]["decision"],"pending")
        self.assertIsNone(self.store.reviews[qid]["approved_by"])
        self.assertEqual(self.store.check()["approval"],"awaiting_human_approval")

    def test_explicit_confirmation_is_required(self):
        qid=self.store.order[0];body=self.body(qid);body["explicit_confirmation"]=False
        with self.assertRaises(ValueError):self.store.save(body)
        self.assertEqual(self.store.reviews[qid]["decision"],"pending")

    def test_actual_reviewer_name_is_required(self):
        body=self.body(self.store.order[0]);body["reviewer"]=""
        with self.assertRaises(ValueError):self.store.save(body)

    def test_two_human_checkboxes_required(self):
        for flag in ("question_answer_variant_checked","evidence_pages_source_checked"):
            body=self.body(self.store.order[0]);body[flag]=False
            with self.subTest(flag=flag),self.assertRaises(ValueError):self.store.save(body)

    def test_candidate_has_no_automatic_exclusion(self):
        qid=next(q for q in self.store.order if self.store.dossiers[q]["candidate_equivalent_chunk_ids"])
        self.assertTrue(all(v is None for v in self.store.reviews[qid]["candidate_decisions"].values()))
        body=self.body(qid);body["candidate_decisions"]={k:"equivalent_pending" for k in body["candidate_decisions"]}
        with self.assertRaises(ValueError):self.store.save(body)
        self.assertEqual(self.store.reviews[qid]["decision"],"pending")

    def test_additional_required_quote_blocks_approval(self):
        qid=next(q for q in self.store.order if self.store.dossiers[q]["additional_source_labels"])
        body=self.body(qid);body["additional_source_label_decisions"]={k:"required_needs_quote" for k in body["additional_source_label_decisions"]}
        with self.assertRaises(ValueError):self.store.save(body)

    def test_needs_revision_is_saved_without_approval(self):
        qid=self.store.order[0];body=self.body(qid,"needs_revision");body["notes"]="Need independent evidence decision"
        self.store.save(body)
        self.assertEqual(self.store.reviews[qid]["decision"],"needs_revision")
        self.assertIsNone(self.store.reviews[qid]["approved_by"])

    def test_one_human_click_approves_one_question_only(self):
        qid=self.store.order[0];self.store.save(self.body(qid))
        self.assertEqual(self.store.overview()["approved"],1)
        self.assertEqual(self.store.check()["approval"],"awaiting_human_approval")
        self.assertEqual(sum(r["decision"]=="approved" for r in rows(self.session/"human_reviews.jsonl")),1)

    def test_final_approval_cannot_approve_pending_questions(self):
        with self.assertRaises(ValueError):
            self.store.finalize(dict(reviewer="FIXTURE",explicit_confirmation=True))
        self.assertEqual(read(self.session/"human_approval.json")["status"],"awaiting_human_approval")

    def test_final_confirmation_is_separate_and_binds_review_checksum(self):
        for qid in self.store.order:self.store.save(self.body(qid))
        with self.assertRaises(ValueError):self.store.finalize(dict(reviewer="FIXTURE",explicit_confirmation=False))
        result=self.store.finalize(dict(reviewer="FIXTURE",explicit_confirmation=True))
        self.assertFalse(result["release_published"])
        self.assertEqual(self.store.check()["status"],"ready_for_release")
        self.assertEqual(read(self.session/"human_approval.json")["review_records_sha256"],sha(self.session/"human_reviews.jsonl"))
        self.assertFalse((paths(self.root)["release"]/"release_manifest.json").exists())

    def test_later_review_change_invalidates_global_approval(self):
        for qid in self.store.order:self.store.save(self.body(qid))
        self.store.finalize(dict(reviewer="FIXTURE",explicit_confirmation=True))
        self.store.save(self.body(self.store.order[0],"save_draft"))
        self.assertEqual(self.store.check()["approval"],"awaiting_human_approval")
        self.assertIsNone(read(self.session/"human_approval.json")["approved_by"])

    def test_stale_source_cannot_be_silently_reviewed(self):
        path=paths(self.root)["release"]/"queries.jsonl";path.write_bytes(path.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"changed outside"):
            self.store.save(self.body(self.store.order[0]))

    def test_external_reviews_are_not_overwritten(self):
        path=self.session/"human_reviews.jsonl";content=path.read_bytes()+b"\n";path.write_bytes(content)
        with self.assertRaisesRegex(ValueError,"changed outside"):
            self.store.save(self.body(self.store.order[0]))
        self.assertEqual(path.read_bytes(),content)

    def test_invalid_annotation_rolls_back_all_raw_v2_files(self):
        qid=self.store.order[0];q=self.store.gold[qid]
        before={name:(paths(self.root)["release"]/name).read_bytes() for name in RAW_FILES}
        body=dict(question_id=qid,question_fingerprint=self.store.dossiers[qid]["question_fingerprint"],
                  reviewer="FIXTURE",reason="Invalid page test",explicit_confirmation=True,
                  evidence=[dict(chunk_id=q["chunk_id"],quote=q["evidence"][0]["quote"],pages=[999])])
        with self.assertRaises(ValueError):self.store.edit_evidence(body)
        self.assertEqual(before,{name:(paths(self.root)["release"]/name).read_bytes() for name in RAW_FILES})

    def test_duplicate_review_rows_are_rejected_on_startup(self):
        path=self.session/"human_reviews.jsonl"
        path.write_bytes(path.read_bytes()+jsonl_bytes([next(rows(path))]))
        with self.assertRaisesRegex(ValueError,"duplicated"):
            ReviewStore(self.root,self.session)

    def test_external_review_edit_blocks_final_approval(self):
        for qid in self.store.order:self.store.save(self.body(qid))
        path=self.session/"human_reviews.jsonl";path.write_bytes(path.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"changed outside"):
            self.store.finalize(dict(reviewer="FIXTURE",explicit_confirmation=True))
        self.assertEqual(read(self.session/"human_approval.json")["status"],"awaiting_human_approval")

    def test_external_review_edit_blocks_annotation_before_raw_write(self):
        qid=self.store.order[0];q=self.store.gold[qid]
        before={name:(paths(self.root)["release"]/name).read_bytes() for name in RAW_FILES}
        path=self.session/"human_reviews.jsonl";path.write_bytes(path.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError,"changed outside"):
            self.store.edit_evidence(dict(question_id=qid,question_fingerprint=self.store.dossiers[qid]["question_fingerprint"],
                reviewer="FIXTURE",reason="Source edit",explicit_confirmation=True,
                evidence=[dict(chunk_id=q["chunk_id"],quote="Nội dung",pages=[1])]))
        self.assertEqual(before,{name:(paths(self.root)["release"]/name).read_bytes() for name in RAW_FILES})

    def test_evidence_edit_preserves_content_and_resets_only_changed_question(self):
        qid=self.store.order[0];other=self.store.order[1]
        self.store.save(self.body(qid));self.store.save(self.body(other))
        original=deepcopy(self.store.gold[qid])
        body=dict(question_id=qid,question_fingerprint=self.store.dossiers[qid]["question_fingerprint"],
                  reviewer="FIXTURE",reason="Narrow exact quote",explicit_confirmation=True,
                  evidence=[dict(chunk_id=original["chunk_id"],quote="Nội dung",pages=[1])])
        self.store.edit_evidence(body)
        self.assertEqual(self.store.reviews[qid]["decision"],"pending")
        self.assertEqual(self.store.reviews[other]["decision"],"approved")
        for key in ("question","answer","query_variants","split"):self.assertEqual(original[key],self.store.gold[qid][key])
        queue={r["id"]:r for r in rows(paths(self.root)["release"]/"review_queue.jsonl")}
        self.assertEqual(queue[qid]["evidence"][0]["quote"],"Nội dung")
        self.assertEqual(self.store.check()["approval"],"awaiting_human_approval")
        pointer=read(self.root/"reports/gold_v2_migration/current_audit.json")
        self.assertEqual(pointer["source_fingerprint"],self.store.manifest["source_fingerprint"])
        self.assertEqual(pointer["technical_error_count"],0)

    def test_required_quote_can_be_added_from_existing_source_label(self):
        qid=next(q for q in self.store.order if self.store.dossiers[q]["additional_source_labels"])
        q=self.store.gold[qid];extra=self.store.dossiers[qid]["additional_source_contexts"][0]
        evidence=[dict(chunk_id=e["chunk_id"],quote=e["quote"],pages=e["pages"]) for e in q["evidence"]]
        evidence.append(dict(chunk_id=extra["chunk_id"],quote=extra["text"],pages=[extra["page_start"]+1]))
        self.store.edit_evidence(dict(question_id=qid,question_fingerprint=self.store.dossiers[qid]["question_fingerprint"],
             reviewer="FIXTURE",reason="Add explicitly required supporting quote",explicit_confirmation=True,evidence=evidence))
        self.assertEqual(self.store.dossiers[qid]["additional_source_labels"],[])
        self.assertEqual(self.store.reviews[qid]["additional_source_label_decisions"],{})
        self.assertEqual(read(paths(self.root)["release"]/"validation_summary.json")["canonical_source_alignment"]["verified"],5)

    def test_v1_and_shared_files_are_unchanged_by_review(self):
        before={p:sha(p) for base in ("data/indexes","data/embeddings","data/chunking_baselines",
                    "data/chunked","data/mineru","data/evaluation/releases/gold_eval_v1.0","data/evaluation/mappings","configs")
                for p in (self.root/base).rglob("*") if p.is_file()}
        self.store.save(self.body(self.store.order[0]))
        self.assertEqual(before,{p:sha(p) for p in before})

    def test_http_requires_token_and_supports_read_only_preview(self):
        token="fixture-secret";server=ThreadingHTTPServer(("127.0.0.1",0),handler_for(self.store,token))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        base=f"http://127.0.0.1:{server.server_port}"
        with urlopen(base+"/api/session") as response:self.assertEqual(json.load(response)["approved"],0)
        with urlopen(base+"/") as response:
            text=response.read().decode();self.assertIn(token,text);self.assertNotIn("approve_all",text)
        body=json.dumps(self.body(self.store.order[0],"save_draft")).encode()
        with self.assertRaises(HTTPError):
            urlopen(Request(base+"/api/review",data=body,headers={"Content-Type":"application/json"}))
        with urlopen(Request(base+"/api/review",data=body,headers={"Content-Type":"application/json","X-Review-Token":token})) as response:
            self.assertEqual(json.load(response)["status"],"pending")


if __name__=="__main__":unittest.main()
