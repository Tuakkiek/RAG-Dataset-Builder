import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build_all_chunks as pipeline
import build_baseline_chunks as legacy
from chunking_strategies import SourceMap, TokenStream, count, records

CONFIG = pipeline.read(pipeline.CONFIG)
FIXED, SLIDING, RECURSIVE = CONFIG["experiments"][1:4]
ROW = dict(doc_id="DOC_test", document_title="Nguồn", source_path="vi/source/structured_content.json")


def fixture(text, extra=()):
    return dict(pages=[dict(page_idx=0, blocks=[dict(type="text",content=text)]),*extra])


def build(document, spec, row=ROW):
    text, spans, _ = legacy.preprocess(document)
    stream, source = TokenStream(text), SourceMap(spans,len(text))
    chunks = list(records(row,stream,source,spec))
    pipeline.validate_doc(chunks,row,stream,source,spec,set())
    return stream,source,chunks


def reconstruct(chunks):
    frontier = 0
    result = []
    for c in chunks:
        result.append(c["text"][frontier-c["char_start"]:])
        frontier = c["char_end"]
    return "".join(result)


class StrategyTests(unittest.TestCase):
    def test_fixed_short(self):
        _,_,chunks = build(fixture("Một tài liệu."),FIXED)
        self.assertEqual([c["text"] for c in chunks],["Một tài liệu."])

    def test_fixed_matches_published_algorithm_and_ids(self):
        stream,_,chunks = build(fixture(("Tiếng Việt 🙂 e\u0301 漢字\n"*350)+" tail"),FIXED)
        expected,_ = legacy.fixed_windows(stream.text,256)
        self.assertEqual([{k:c[k] for k in expected[0]} for c in chunks],expected)
        self.assertEqual(chunks[0]["chunk_id"],"DOC_test_FIXED256_C000001")
        self.assertLess(chunks[-1]["token_count"],256)
        self.assertEqual("".join(c["text"] for c in chunks),stream.text)

    def test_vietnamese_emoji_and_special_token(self):
        for spec in (FIXED,SLIDING,RECURSIVE):
            stream,_,chunks = build(fixture(("chữ Việt🙂📚<|endoftext|>🇻🇳 a\u0301 "*200)),spec)
            self.assertEqual(reconstruct(chunks).encode(),stream.text.encode())
            self.assertNotIn("\ufffd",reconstruct(chunks))

    def test_unsafe_bpe_boundary(self):
        spec = dict(SLIDING,chunk_size=13,overlap=4)
        stream,_,chunks = build(fixture("📚"*310),spec)
        self.assertTrue(any(c["unicode_end_adjusted"] for c in chunks))
        self.assertTrue(any(c["unicode_start_adjusted"] for c in chunks[1:]))
        self.assertTrue(any(c["actual_overlap_tokens"] != spec["overlap"] for c in chunks[1:]))
        self.assertEqual(reconstruct(chunks),stream.text)

    def test_sliding_ideal_and_tail(self):
        for length, expected in [(512,[0]),(960,[0,448]),(961,[0,448,896])]:
            stream,_,chunks = build(fixture("x"+" x"*(length-1)),SLIDING)
            self.assertEqual(stream.size,length)
            self.assertEqual([c["token_start"] for c in chunks],expected)
            self.assertTrue(all(c["actual_overlap_tokens"]==64 and c["actual_stride_tokens"]==448 for c in chunks[1:]))
            self.assertEqual(reconstruct(chunks),stream.text)

    def test_offsets_repeated_text_many_pages(self):
        pages=[dict(page_idx=1,blocks=[dict(type="text",content="abc def "*140)]),
               dict(page_idx=2,blocks=[dict(type="text",content="abc def "*140),dict(type="image",image_source="images/end.jpg")])]
        for spec in (FIXED,SLIDING,RECURSIVE):
            stream,source,chunks=build(fixture("abc def "*420,pages),spec)
            for c in chunks:
                refs = c["source_blocks"]
                self.assertEqual(c["page_indices"],sorted({r["page_idx"] for r in refs}))
                for r in refs:
                    a,b = r["chunk_char_start"],r["chunk_char_end"]
                    self.assertEqual(c["text"][a:b],stream.text[r["char_start"]:r["char_end"]])
            self.assertEqual(chunks[-1]["images"][-1]["path"],"images/end.jpg")
            self.assertGreater(sum(any(r["page_idx"]==0 for r in c["source_blocks"]) for c in chunks),1)
            self.assertEqual(len(source.spans),4)

    def test_recursive_separator_priority(self):
        cases = [("paragraph",("x "*22).strip()+"\n\n"+("y z. "*80)),
                 ("line","x "*21+"\n"+"y z. "*80),
                 ("sentence","Từ ngữ. "*70),("word","từ abc "*110),
                 ("token","🙂"*200)]
        for kind,text in cases:
            with self.subTest(kind=kind):
                stream,_,chunks = build(fixture(text),dict(RECURSIVE,chunk_size=40,overlap=6))
                self.assertEqual(chunks[0]["boundary_kind"],kind)
                self.assertEqual(reconstruct(chunks),stream.text)

    def test_recursive_repeated_paragraphs_and_punctuation(self):
        text=("Một câu! A sentence? Same paragraph.\n\n"*120).strip()
        stream,_,chunks=build(fixture(text),dict(RECURSIVE,chunk_size=44,overlap=7))
        self.assertEqual(reconstruct(chunks),text)
        self.assertEqual(chunks[-1]["char_end"],len(text))
        self.assertTrue(all(c["token_count"]==count(c["text"]) for c in chunks))

    def test_recursive_protects_table_equation_and_code(self):
        document=fixture("prefix "*40,[dict(page_idx=2,blocks=[
            dict(type="table",content="| A | B |\n|---|---|\n| x | y |"),
            dict(type="equation",content=r"v = \frac{x}{t}"),
            dict(type="code",content="def f():\n    return 1"),
            dict(type="text",content="ending "*50)])])
        spec = dict(RECURSIVE,chunk_size=42,overlap=9)
        stream,source,chunks=build(document,spec)
        stats=pipeline.Measurements()
        stats.document(ROW,stream,chunks,spec,"VI")
        self.assertEqual(stats.split_blocks,[])
        for s in source.spans[1:-1]:
            self.assertTrue(any(c["char_start"]<=s["char_start"] and c["char_end"]>=s["char_end"] for c in chunks))

    def test_recursive_reports_oversized_structured_block(self):
        for kind in ("table","code","equation"):
            spec=dict(RECURSIVE,chunk_size=38,overlap=7)
            stream,_,chunks=build(fixture("Before",[dict(page_idx=1,blocks=[
                dict(type=kind,content="a + b = c\n"*90)])]),spec)
            stats=pipeline.Measurements()
            stats.document(ROW,stream,chunks,spec,"VI")
            event,=stats.split_blocks
            self.assertEqual(event["type"],kind)
            self.assertGreater(len(event["cuts"]),1)
            self.assertEqual(reconstruct(chunks),stream.text)

    def test_block_in_overlap_belongs_to_both(self):
        document=fixture("a "+"a "*46,[dict(page_idx=1,blocks=[dict(type="image",image_source="images/p.jpg"),
                                                               dict(type="text",content="b "*80)])])
        _,_,chunks=build(document,dict(SLIDING,chunk_size=52,overlap=12))
        self.assertEqual([i for i,c in enumerate(chunks) if c["images"]],[0,1])

    def test_deterministic_bytes_and_distinct_method_ids(self):
        ids=set()
        for spec in (FIXED,SLIDING,RECURSIVE):
            doc=fixture("漢字 A a B. "*300)
            c=build(doc,spec)[2]
            self.assertEqual(json.dumps(c).encode(),json.dumps(build(doc,spec)[2]).encode())
            new={x["chunk_id"] for x in c}
            self.assertFalse(ids & new)
            ids.update(new)

    def test_duplicate_id_foreign_doc_and_bad_offsets_rejected(self):
        stream,source,chunks=build(fixture("hello world "*800),FIXED)
        for field,value in (("chunk_id",chunks[0]["chunk_id"]),("doc_id","OTHER"),("char_start",0),
                            ("page_indices",[999]),("text","wrong"),("token_end",12)):
            with self.subTest(field=field),self.assertRaises(ValueError):
                corrupt=copy.deepcopy(chunks)
                corrupt[1][field]=value
                pipeline.validate_doc(corrupt,ROW,stream,source,FIXED,set())

    def test_separate_documents(self):
        for spec in (FIXED,SLIDING,RECURSIVE):
            for i,symbol in enumerate(("abc","xyz")):
                stream,_,chunks=build(fixture((symbol+" ")*600),spec,dict(ROW,doc_id=str(i)))
                self.assertEqual(chunks[0]["token_start"],0)
                self.assertEqual(chunks[-1]["char_end"],len(stream.text))
                self.assertTrue(all(c["doc_id"]==str(i) for c in chunks))

    def test_metadata_matches_mapping_and_text_embedding_contract(self):
        for spec in (FIXED,SLIDING,RECURSIVE):
            stream,source,chunks=build(fixture("identical line.\n"*300),spec)
            doc=legacy.document_record(ROW["doc_id"],ROW["document_title"],ROW["source_path"],stream.text,source.spans,"test")
            self.assertEqual(doc["text_sha256"],hashlib.sha256(stream.text.encode()).hexdigest())
            for c in chunks:
                self.assertEqual(c["text"],doc["text"][c["char_start"]:c["char_end"]])
                self.assertIsInstance(c[CONFIG["embedding"]["document_input_field"]],str)
                self.assertEqual(c["source_path"],doc["source_path"])
                self.assertEqual(c["page_start"],min(c["page_indices"]))
                self.assertEqual(c["page_end"],max(c["page_indices"]))
                self.assertNotIn("parent_id",c)

    def test_invalid_overlap_and_too_small_for_unicode(self):
        for spec in (dict(SLIDING,overlap=512),dict(FIXED,chunk_size=1)):
            with self.assertRaises(ValueError):
                build(fixture("📚"*3),spec)

    def test_metadata_against_independent_full_span_scan(self):
        pages=[dict(page_idx=i,blocks=[
            dict(type="image",image_source=f"images/{i}.png"),
            dict(type="table",content="| A | B |\n|---|---|\n| x | y |"),
            dict(type="text",content="Lặp lại. Repeat. "*28)]) for i in range(1,5)]
        for spec in (FIXED,SLIDING,RECURSIVE):
            stream,source,chunks=build(fixture("Tài liệu.",pages),spec)
            for c in chunks:
                a,b=c["char_start"],c["char_end"]
                expected=[]
                for span in source.spans:
                    x,y=span["char_start"],span["char_end"]
                    if (x<y and x<b and y>a) or (x==y and (a<=x<b or x==b==len(stream.text))):
                        expected.append((span["page_idx"],span["source_index"],max(a,x),min(b,y)))
                actual=[(r["page_idx"],r["source_index"],r["char_start"],r["char_end"]) for r in c["source_blocks"]]
                self.assertEqual(actual,expected)

    def test_sliding_union_and_statistics_use_source_stream(self):
        stream,_,chunks=build(fixture("Một câu. 🙂 "*570),SLIDING)
        stats=pipeline.Measurements()
        stats.document(ROW,stream,chunks,SLIDING,"VI")
        result=stats.summary(SLIDING,123,1024)
        self.assertEqual(sum(c["source_token_count"] for c in chunks)-result["repeated_source_tokens"],stream.size)
        self.assertEqual(result["total_chunk_tokens"],sum(count(c["text"]) for c in chunks))
        self.assertEqual(result["estimated_embedding_bytes"],4096*len(chunks))

    def test_stale_stride_and_progress_are_rejected(self):
        stream,source,chunks=build(fixture("hello world "*800),SLIDING)
        for field,value in (("actual_overlap_tokens",0),("actual_stride_tokens",0),
                            ("token_start",chunks[0]["token_end"]+1),("token_end",chunks[0]["token_end"])):
            broken=copy.deepcopy(chunks)
            broken[1][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                pipeline.validate_doc(broken,ROW,stream,source,SLIDING,set())


class LifecycleTests(unittest.TestCase):
    def test_published_fixed_and_adaptive_hashes_are_anchored(self):
        snapshot=pipeline.read(pipeline.REPORT/"protected_hashes_before.json")
        for key in ("data/chunking_baselines/fixed_512/chunks.jsonl",
                    "data/chunked/chunks.jsonl","data/chunked/parents.jsonl"):
            corrupted=dict(snapshot)
            corrupted[key]="modified"
            with self.subTest(path=key),self.assertRaisesRegex(ValueError,"Frozen input checksum"):
                pipeline.frozen_inputs(CONFIG,corrupted)

    def test_parent_child_duplicate_relationship_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"parents.jsonl"
            with path.open("w",encoding="utf8") as f:
                for pid in ("p1","p2"):
                    legacy.emit(f,dict(parent_id=pid,doc_id="D",child_count=1,child_ids=["same"]))
            with self.assertRaisesRegex(ValueError,"Duplicate parent membership"):
                pipeline.parent_membership(path)

    def test_protected_outputs_cannot_be_build_targets(self):
        for i in (0,4):
            config=copy.deepcopy(CONFIG)
            config["experiments"][i]["reuse_existing"]=False
            with self.assertRaisesRegex(ValueError,"Protected"):
                pipeline.specifications(config,None)
        for path in ("data/chunked","data/chunking_baselines/fixed_512","data/mineru","../escape"):
            config=copy.deepcopy(CONFIG)
            config["experiments"][1]["output_dir"]=path
            with self.assertRaises(ValueError):
                pipeline.specifications(config,None)

    def test_corrupt_checksum_and_changed_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            (out/"chunks.jsonl").write_text("bad")
            pipeline.dump(out/"dataset_manifest.json",dict(experiment_id="CH02",configuration_sha256="original",
                validation_status="passed",files_sha256={"chunks.jsonl":"incorrect"}))
            with self.assertRaisesRegex(ValueError,"checksum"):
                pipeline.publication(out,FIXED,"original",False)
            with self.assertRaisesRegex(ValueError,"Configuration changed"):
                pipeline.publication(out,FIXED,"different",False)

    def test_dry_run_read_only(self):
        with patch.object(pipeline,"build_lock",side_effect=AssertionError),patch.object(pipeline,"dump",side_effect=AssertionError):
            with contextlib.redirect_stdout(io.StringIO()) as capture:
                pipeline.execute(pipeline.CONFIG,dry=True)
            self.assertIn("CH05",capture.getvalue())

    def test_validate_only_requires_dataset(self):
        with tempfile.TemporaryDirectory() as tmp,self.assertRaisesRegex(ValueError,"Dataset missing"):
            pipeline.publication(Path(tmp),FIXED,"test",True)

    def test_resume_rebuilds_in_staging_and_preserves_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(pipeline,"BASE",Path(tmp)):
            root=Path(tmp)
            out=root/"fixed_256"
            out.mkdir()
            (out/"chunks.jsonl").write_text("interrupted")
            self.assertEqual(pipeline.publication(out,FIXED,"test",False),"build")
            stage=root/".fresh"
            stage.mkdir()
            (stage/"chunks.jsonl").write_text("validated")
            pipeline.publish(stage,out)
            backup,=root.glob(".fixed_256-incomplete-*")
            self.assertEqual((backup/"chunks.jsonl").read_text(),"interrupted")
            self.assertEqual((out/"chunks.jsonl").read_text(),"validated")

    def test_full_fixture_build_validate_reuse_and_recovery(self):
        # Isolate IO and historical corpus attestations. Use the real orchestration,
        # preprocessing, serialization, hashing, publication, and validation.
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            root=Path(tmp)
            base=root/"data/chunking_baselines"
            base.mkdir(parents=True)
            for key,value in (("ROOT",root),("BASE",base),("REPORT",root/"reports/chunking_comparison")):
                stack.enter_context(patch.object(pipeline,key,value))
            cfg=copy.deepcopy(CONFIG)
            cfg["experiments"]=cfg["experiments"][1:4]
            cfg["source"]["expected_document_count"]=1
            src=root/"data/mineru"/ROW["source_path"]
            pipeline.dump(src,fixture("Lặp text.\n\n"*200))
            registry=root/"data/chunked/chunk_stats.json"
            pipeline.dump(registry,dict(documents=[ROW]))
            src_text,_,_=legacy.preprocess(pipeline.read(src))
            historical=dict(documents=[dict(doc_id=ROW["doc_id"],text_sha256=hashlib.sha256(src_text.encode()).hexdigest(),
                                              source_sha256=pipeline.sha(src),source_tokens=count(src_text))])
            pins={str(p.relative_to(root).as_posix()):pipeline.sha(p) for p in (src,registry)}
            pins.update({p:"fixture" for p in ("src/chunk_dataset.py","scripts/build_baseline_chunks.py","data/chunked/chunks.jsonl","data/chunked/parents.jsonl")})
            stack.enter_context(patch.object(pipeline,"ADAPTIVE",registry.parent))
            stack.enter_context(patch.object(pipeline,"protected_files",return_value=pins))
            stack.enter_context(patch.object(pipeline,"frozen_inputs",return_value=(historical,dict(text_blocks=1,text_blocks_exact_in_at_least_one_existing_child=1))))
            stack.enter_context(patch.object(pipeline,"languages",return_value={}))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            config_path=root/"configs/test.json"
            pipeline.dump(config_path,cfg)
            with patch.object(pipeline.Dataset,"process",side_effect=ValueError("interrupted")), self.assertRaises(ValueError):
                pipeline.execute(config_path)
            self.assertFalse((base/"datasets_manifest.json").exists())
            self.assertTrue(list(base.glob(".*-building-*")))
            built=pipeline.execute(config_path)
            self.assertTrue(all(d["build_status"]=="built" for d in built["datasets"]))
            manifest=pipeline.read(base/"datasets_manifest.json")
            for m in manifest["datasets"]:
                for key in ("configuration_sha256","sha256","runtime","token_statistics","source_inventory_sha256",
                            "offset_capabilities","config","document_count","chunk_count","chunk_schema"):
                    self.assertIn(key,m)
                st=pipeline.read(root/m["stats_path"])
                self.assertEqual(st["output_sha256"]["documents.jsonl"],pipeline.sha(root/m["documents_path"]))
                self.assertIn("normalizer_sha256",st["runtime"])
                self.assertEqual(st["chunks"]["count"],m["chunk_count"])
            def snapshot():
                return {p:(p.stat().st_mtime_ns,pipeline.sha(p)) for p in root.rglob("*") if p.is_file()}
            before=snapshot()
            verified=pipeline.execute(config_path,validate=True)
            self.assertEqual(snapshot(),before)
            self.assertTrue(all(x["validation_status"]=="passed" for x in verified["datasets"]))
            again=pipeline.execute(config_path,selected=["CH02"])
            self.assertEqual(again["datasets"][0]["build_status"],"reused")
            self.assertEqual(manifest,pipeline.read(base/"datasets_manifest.json"))
            target=root/manifest["datasets"][0]["chunks_path"]
            first_hash=pipeline.sha(target)
            damaged=target.read_bytes().replace(b"FIXED256",b"FIXED999",1)
            target.write_bytes(damaged)
            self.assertNotEqual(first_hash,pipeline.sha(target))
            with self.assertRaisesRegex(ValueError,"checksum"):
                pipeline.execute(config_path,validate=True)


if __name__ == "__main__":
    unittest.main()
