import contextlib
import copy
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import adaptive_evidence_adapter as adapter
import evidence_mapping_engine as engine
import map_all_evidence as pipeline
import map_gold_evidence as legacy
from test_gold_evidence_mapping import fixture, chunks


def location(text="abcdefghij",quote=None):
    doc,child,e=fixture(text,quote)
    return doc,child,dict(doc_id=doc["doc_id"],**legacy.locate_evidence(doc,child,e))


def template():
    doc,child,e=fixture()
    g=dict(id="Q",question="Question",answer="Answer",language="en",category="01_sach",evidence=[e],
           relevant_doc_ids=["D"],relevant_chunk_ids=[child["chunk_id"]],relevant_parent_ids=[child["parent_id"]])
    row=legacy.map_question(g,"dev",{"D":doc},{child["chunk_id"]:child},{"D":chunks([(0,10)])},{},
                            "fixed_512","gold_eval_v1.0")
    return g,row,location()[2]


class AlignmentTests(unittest.TestCase):
    def test_single_fixed(self):
        m=engine.align(location()[2],chunks([(0,10)]))
        self.assertEqual((m["coverage"],m["alignment_type"],m["minimum_chunks_for_full_coverage"]),(1,"single_chunk",1))

    def test_more_than_three_fixed(self):
        m=engine.align(location()[2],chunks([(i,i+2) for i in range(0,10,2)]))
        self.assertEqual(len(m["matched_chunks"]),5)
        self.assertEqual(m["minimum_chunks_for_full_coverage"],5)

    def test_full_overlap_keeps_all(self):
        m=engine.align(location(quote="ef")[2],chunks([(0,7),(3,10)]))
        self.assertEqual((m["coverage"],m["full_chunk_match_count"],m["repeated_covered_characters"]),(1,2,2))
        self.assertEqual(m["alignment_type"],"multi_chunk_redundant")

    def test_partial_overlap_union(self):
        m=engine.align(location(quote="cdefgh")[2],chunks([(0,6),(4,10)]))
        self.assertEqual((m["coverage"],m["minimum_chunks_for_full_coverage"],m["repeated_covered_characters"]),(1,2,2))

    def test_recursive_variable_boundaries(self):
        m=engine.align(location()[2],chunks([(0,4),(2,7),(6,10)]))
        self.assertEqual(m["minimum_chunks_for_full_coverage"],3)
        self.assertEqual([c["covered_characters"] for c in m["matched_chunks"]],[4,5,4])

    def test_partial_and_missing(self):
        for ranges,status,coverage in [([(0,4)],"partial",.4),([],"unmapped",0)]:
            m=engine.align(location()[2],chunks(ranges))
            self.assertEqual((m["status"],m["coverage"]),(status,coverage))
            self.assertIsNone(m["minimum_chunks_for_full_coverage"])

    def test_discontinuous_source_exact_minimum(self):
        loc=dict(doc_id="D",source_spans=legacy.dictionaries([(0,2),(8,10)]))
        m=engine.align(loc,chunks([(0,2),(8,10),(0,10)]))
        self.assertEqual((m["coverage"],m["minimum_chunks_for_full_coverage"],m["source_character_count"]),(1,1,4))

    def test_cross_document_rejected(self):
        with self.assertRaisesRegex(ValueError,"Cross-document"):
            engine.align(location()[2],chunks([(0,10)],doc="OTHER"))

    def test_unicode_table_latex_code(self):
        fence=chr(96)*3
        for text in ("Tiếng Việt e\u0301🙂","| a | b |\n|---|---|",r"\[x=2y\]",fence+"\n  return 1\n"+fence):
            doc,_,loc=location(text)
            self.assertEqual(loc["status"],"verified")
            self.assertEqual(engine.align(loc,chunks([(0,len(text))]))["coverage"],1)

    def test_legacy_adapter_preserves_labels_and_role(self):
        _,row,_=template()
        row["evidence_mappings"][0]["evidence_role"]="alternative"
        result=engine.adapt_legacy(row,"CH01")
        self.assertEqual(result["relevant_chunk_ids"],row["relevant_chunk_ids"])
        self.assertEqual(result["evidence_mappings"][0]["evidence_role"],"alternative")
        self.assertEqual(result["evidence_mappings"][0]["evidence_id"],"Q_E000")
        self.assertNotIn("evidence_id",row["evidence_mappings"][0])

    def test_invalid_labels_answers_roles_and_split_rejected(self):
        _,row,loc=template()
        args=([row],{("Q",0):loc},{"D":chunks([(0,10)])},dict(experiment_id="CH02",name="fixed_256"))
        expected=engine.map_rows(*args)
        for key,value in (("relevant_chunk_ids",["FAKE"]),("answer","tamper"),("split","test")):
            bad=copy.deepcopy(expected);bad[0][key]=value
            with self.assertRaises(ValueError):engine.validate(bad,*args)
        bad=copy.deepcopy(expected);bad[0]["evidence_mappings"][0]["evidence_role"]="direct"
        with self.assertRaises(ValueError):engine.validate(bad,*args)

    def test_common_roles_and_source_across_methods(self):
        _,row,loc=template()
        for id,ranges in (("CH02",[(0,5),(5,10)]),("CH03",[(0,7),(3,10)]),("CH04",[(0,4),(3,9),(8,10)])):
            r=engine.map_rows([row],{("Q",0):loc},{"D":chunks(ranges)},dict(experiment_id=id,name=id))[0]
            self.assertEqual(r["evidence_mappings"][0]["source_spans"],loc["source_spans"])
            self.assertEqual(r["evidence_mappings"][0]["evidence_role"],"unclassified")

    def test_shared_source_detected_without_shared_chunk(self):
        _,row,_=template()
        first=engine.adapt_legacy(row,"CH02")
        second=copy.deepcopy(first);second.update(question_id="T",split="test",relevant_chunk_ids=["different"])
        report=engine.overlap_report([first,second])
        self.assertEqual(report["shared_chunk_ids"],[])
        self.assertEqual(report["shared_doc_ids"],["D"])
        self.assertEqual(report["shared_source_characters"],10)
        second["relevant_chunk_ids"]=first["relevant_chunk_ids"]
        self.assertEqual(len(engine.overlap_report([first,second])["shared_chunk_ids"]),1)

    def test_variants_inherit_and_split_order(self):
        _,row,_=template()
        test=copy.deepcopy(row);test.update(question_id="T",split="test")
        variants=[dict(id="V2",question_id="T",variant_index=1,question="alt T"),
                  dict(id="V1",question_id="Q",variant_index=1,question="alt Q")]
        parts=pipeline.partitions([row,test],variants,[{"id":"Q"}],[{"id":"T"}])
        self.assertEqual(parts["dev_mapping.jsonl"],[row])
        self.assertEqual(parts["test_mapping.jsonl"],[test])
        self.assertEqual([v["variant_id"] for v in parts["query_variants_mapping.jsonl"]],["V2","V1"])
        self.assertEqual(parts["query_variants_mapping.jsonl"][0]["relevant_chunk_ids"],test["relevant_chunk_ids"])


class AdaptiveTests(unittest.TestCase):
    def test_child_without_offsets(self):
        doc,child,_=location()
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(error)
        self.assertEqual(record["source_spans"],legacy.dictionaries([(0,10)]))
        self.assertNotIn("char_start",child)

    def test_image_only_page_excluded_from_text_proof(self):
        doc,child,_=location()
        doc["blocks"].append(dict(page_idx=1,source_index=0,type="image",char_start=10,char_end=10))
        child["source_blocks"].append(dict(page_idx=1,source_index=0,type="image"))
        child["page_end"]=1
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(error)
        self.assertEqual(record["page_indices"],[0])

    def test_source_block_alignment(self):
        doc,child,_=location("alpha\n\nOMITTED\n\nomega")
        doc["blocks"]=[dict(page_idx=0,source_index=i,type="text",char_start=a,char_end=b)
                       for i,(a,b) in enumerate([(0,5),(7,14),(16,21)])]
        child["text"]="alpha\n\nomega"
        child["source_blocks"]=[dict(page_idx=0,source_index=i,type="text") for i in (0,2)]
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(error)
        self.assertEqual(record["alignment_proof"]["match_method"],"source_block_alignment")
        self.assertEqual(record["source_spans"],legacy.dictionaries([(0,5),(16,21)]))

    def test_ambiguous_repetition_unresolved(self):
        doc,child,_=location("abc xyz abc")
        child["text"]="abc"
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(record)
        self.assertEqual(error["reason"],"ambiguous_source_occurrence")

    def test_repetition_disambiguated_by_source_ref(self):
        doc,child,_=location("abc xyz abc")
        doc["blocks"]=[dict(page_idx=0,source_index=i,type="text",char_start=a,char_end=b)
                       for i,(a,b) in enumerate([(0,3),(4,7),(8,11)])]
        child["text"]="abc";child["source_blocks"]=[dict(page_idx=0,source_index=2,type="text")]
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(error)
        self.assertEqual(record["source_spans"],legacy.dictionaries([(8,11)]))

    def test_added_labels_are_retained_and_reported(self):
        _,row,loc=template()
        c=dict(chunk_id=row["original_relevant_chunk_ids"][0],doc_id="D",page_indices=[0],source_spans=loc["source_spans"])
        rows=engine.map_rows([row],{("Q",0):loc},{"D":[c,dict(c,chunk_id="extra")]},dict(experiment_id="CH05",name="adaptive"))
        self.assertEqual(adapter.compare_labels(rows)[0]["added"],["extra"])
        self.assertEqual(rows[0]["evidence_mappings"][0]["full_chunk_match_count"],2)

    def test_code_indentation_cannot_normalize(self):
        fence=chr(96)*3
        doc,child,_=location(fence+"\n    x=1\n"+fence)
        doc["blocks"][0]["type"]=child["source_blocks"][0]["type"]="code"
        child["text"]=fence+"\n x=1\n"+fence
        record,error=adapter.align_child(doc,child)
        self.assertIsNone(record)
        self.assertIsNotNone(error)


class CoverageTests(unittest.TestCase):
    def row(self):
        _,row,loc=template()
        return engine.map_rows([row],{("Q",0):loc},{"D":chunks([(0,6),(4,10),(0,10),(0,10)])},
                               dict(experiment_id="CH03",name="sliding"))[0]

    def test_zero_partial_full_redundant(self):
        row=self.row();ids=row["relevant_chunk_ids"]
        for found,expected in (([],0),(ids[:1],.6),(ids[:2],1),(ids[2:3],1),(ids[3:],1),(ids+ids,1)):
            self.assertEqual(engine.question_coverage(row,found),expected)

    def test_overlapping_evidence_union(self):
        row=self.row()
        row["evidence_mappings"].append(copy.deepcopy(row["evidence_mappings"][0]))
        self.assertEqual(engine.question_coverage(row,row["relevant_chunk_ids"][:1]),.6)

    def test_documents_are_separate(self):
        row=self.row();second=copy.deepcopy(row["evidence_mappings"][0]);second["doc_id"]="OTHER"
        for m in second["matched_chunks"]:m["chunk_id"]="OTHER_"+m["chunk_id"]
        row["evidence_mappings"].append(second)
        self.assertEqual(engine.question_coverage(row,row["relevant_chunk_ids"]),.5)


class LifecycleTests(unittest.TestCase):
    def test_corrupt_and_missing_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);f=root/"x";f.write_text("text")
            pipeline.verify_hashes(root,{"x":pipeline.sha(f)})
            with self.assertRaises(ValueError):pipeline.verify_hashes(root,{"x":"wrong"})
            with self.assertRaises(FileNotFoundError):pipeline.verify_hashes(root,{"missing":"wrong"})

    def test_protected_mapping_output(self):
        with self.assertRaisesRegex(ValueError,"Protected"):
            pipeline.publish_artifacts(pipeline.FROZEN,{},"mapping_manifest.json",{})

    def test_publication_reuse_validate_corruption_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(pipeline,"BASE",Path(tmp)):
            base=Path(tmp);out=base/"fixture"
            artifacts={"gold_mapping.jsonl":[{"id":"Q"}],"mapping_stats.json":{"count":1}}
            _,status=pipeline.publish_artifacts(out,artifacts,"mapping_manifest.json",{"rule":"v1"})
            self.assertEqual(status,"built")
            before={p:p.stat().st_mtime_ns for p in out.iterdir()}
            _,status=pipeline.publish_artifacts(out,artifacts,"mapping_manifest.json",{"rule":"v1"},True)
            self.assertEqual(status,"reused")
            self.assertEqual(before,{p:p.stat().st_mtime_ns for p in out.iterdir()})
            with self.assertRaises(ValueError):pipeline.publish_artifacts(out,artifacts,"mapping_manifest.json",{"rule":"v2"})
            (out/"gold_mapping.jsonl").write_text("tamper")
            with self.assertRaisesRegex(ValueError,"Checksum"):
                pipeline.publish_artifacts(out,artifacts,"mapping_manifest.json",{"rule":"v1"})
            missing=base/"missing"
            with self.assertRaisesRegex(ValueError,"Mapping missing"):
                pipeline.publish_artifacts(missing,artifacts,"mapping_manifest.json",{},True)
            missing.mkdir();(missing/"gold_mapping.jsonl").write_text("interrupted")
            pipeline.publish_artifacts(missing,artifacts,"mapping_manifest.json",{})
            backup,=base.glob(".missing-incomplete-*")
            self.assertEqual((backup/"gold_mapping.jsonl").read_text(),"interrupted")

    def test_real_catalog_and_dry_run_read_only(self):
        config,datasets,selected=pipeline.discover(pipeline.CONFIG,pipeline.CATALOG,["CH02"])
        self.assertEqual([d["name"] for d in selected],["fixed_256"])
        self.assertEqual(len(datasets),5)
        with patch.object(pipeline,"protected",side_effect=AssertionError),patch.object(pipeline,"publish_artifacts",side_effect=AssertionError):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pipeline.run(pipeline.CONFIG,pipeline.CATALOG,["CH02"],dry=True)["status"],"dry-run")

    def test_config_checksum_and_gold_tampering_rejected(self):
        with patch.object(pipeline,"sha",return_value="wrong"):
            with self.assertRaises(ValueError):pipeline.discover(pipeline.CONFIG,pipeline.CATALOG,None)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"gold").write_text("modified")
            with self.assertRaises(ValueError):pipeline.verify_hashes(root,{"gold":"frozen"})

    def test_failure_resume_manifest_and_read_only_validation(self):
        gold,row,loc=template()
        templates=[];questions=[];variants=[];locations={}
        for i in range(150):
            qid=f"Q{i:03d}"
            q=copy.deepcopy(gold);q["id"]=qid;questions.append(q)
            r=copy.deepcopy(row);r.update(question_id=qid,split="dev" if i<30 else "test");templates.append(r)
            locations[(qid,0)]=dict(loc,question_id=qid,evidence_role="unclassified")
            variants.append(dict(id=qid+"V",question_id=qid,variant_index=1,question="Variant"))
        datasets=[dict(experiment_id=id,name=name,method="fixed_size",chunks_path="data/chunks.jsonl",sha256="fixture",
                       chunk_count=1,validation_status="passed") for id,name in (("CH02","fixed_256"),("CH03","sliding_512_64"))]
        with tempfile.TemporaryDirectory() as tmp,contextlib.ExitStack() as stack:
            root=Path(tmp);base=root/"data/evaluation/mappings";base.mkdir(parents=True)
            report=root/"reports";report.mkdir()
            for key,value in (("ROOT",root),("BASE",base),("REPORT",report)):
                stack.enter_context(patch.object(pipeline,key,value))
            stack.enter_context(patch.object(pipeline.chunking,"ROOT",root))
            pipeline.dump(root/"registry.json",{"documents":[{"doc_id":"D"}]})
            config={"source":{"registry":"registry.json"},"embedding":{"document_input_field":"text"},"experiment_group":"fixture"}
            stack.enter_context(patch.object(pipeline,"discover",return_value=(config,datasets,datasets)))
            stack.enter_context(patch.object(pipeline,"protected",return_value={}))
            stack.enter_context(patch.object(pipeline,"provenance",return_value={"scripts_sha256":{},"rule":"fixture"}))
            stack.enter_context(patch.object(pipeline,"load_inputs",return_value=(
                {"version":"gold_eval_v1.0","gold_sha256":"frozen"},questions,variants,questions[:30],questions[30:],{},
                templates,locations,{})))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            def interrupted(dataset,*args):
                if dataset["experiment_id"]=="CH03":raise ValueError("Fixture interruption")
                return {"D":chunks([(0,10)])}
            with patch.object(pipeline,"read_chunks",side_effect=interrupted),self.assertRaises(ValueError):
                pipeline.run(root/"config.json",root/"catalog.json")
            complete=base/"fixed_256/gold_mapping.jsonl"
            original=(pipeline.sha(complete),complete.stat().st_mtime_ns)
            self.assertFalse(pipeline.read(base/"mappings_manifest.json")["ready_for_task03"])
            with patch.object(pipeline,"read_chunks",return_value={"D":chunks([(0,10)])}):
                ready=pipeline.run(root/"config.json",root/"catalog.json")
                self.assertTrue(ready["ready_for_task03"])
                self.assertEqual(original,(pipeline.sha(complete),complete.stat().st_mtime_ns))
                for entry in pipeline.read(base/"mappings_manifest.json")["mappings"]:
                    for key in ("artifact_sha256","paths","dataset_sha256","gold_sha256","shared_source_spans_sha256",
                                "evidence_coverage_definition_version","mapping_engine","validation_status"):
                        self.assertIn(key,entry)
                def snapshot():
                    return {p:(p.stat().st_mtime_ns,pipeline.sha(p)) for p in root.rglob("*") if p.is_file()}
                before=snapshot()
                result=pipeline.run(root/"config.json",root/"catalog.json",validate_only=True)
                self.assertEqual(result["status"],"passed")
                self.assertEqual(before,snapshot())


if __name__=="__main__":
    unittest.main()
