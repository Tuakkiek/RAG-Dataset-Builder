from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from embedding_io import atomic_json, fingerprint, line_bytes, read, rows, sha, source_directory, validate_artifact
import prepare_embedding_package as prepare
import import_embedding_artifacts as importer
import embed_all_datasets as all_embed
from test_embedding_support import MockTokenizer, fixture_package


class PackageTests(unittest.TestCase):
    def fixture_root(self, root):
        template=fixture_package(root/"template")
        config=template["embedding_config"]
        central=dict(embedding={k:config[k] for k in ("model","dimension","normalize","storage_dtype","inference_dtype","document_input_field")},
                     gold_version="gold_eval_v1.0")
        atomic_json(root/"configs/embedding_runtime.json",dict(embedding=config,execution=template["execution"]))
        datasets=[]
        for i in range(5):
            name=f"fixed_{i}";source=root/f"data/chunks/{name}.jsonl"
            source.parent.mkdir(parents=True,exist_ok=True)
            source.write_bytes(b"".join(line_bytes(dict(chunk_id=f"{name}_{j}",text=f"Source tiếng Việt {j}",parent_id="PRIVATE_PARENT",
                                                       answer="PRIVATE_ANSWER",evidence="PRIVATE_EVIDENCE")) for j in range(3)))
            datasets.append(dict(experiment_id=f"CH0{i+1}",name=name,chunks_path=source.relative_to(root).as_posix(),
                                 sha256=sha(source),chunk_count=3))
        release=root/"data/evaluation/releases/gold_eval_v1.0"
        for split,count in (("dev",30),("test",120)):
            folder=release/"data/evaluation/splits";folder.mkdir(parents=True,exist_ok=True)
            gold=[dict(id=f"{split}_{j}",question=f"Câu hỏi {j}?",language="vi",answer="PRIVATE_ANSWER",evidence="PRIVATE_EVIDENCE",
                       relevant_chunk_ids=["PRIVATE_RELEVANCE"]) for j in range(count)]
            (folder/f"{split}_{count}.jsonl").write_bytes(b"".join(line_bytes(g) for g in gold))
            (folder/f"{split}_query_variants.jsonl").write_bytes(b"".join(line_bytes(dict(id=g["id"]+"V",question_id=g["id"],
                      question="Biến thể?",language="vi",answer="PRIVATE_ANSWER")) for g in gold))
        atomic_json(release/"release_manifest.json",dict(gold_sha256="gold_fixture",files_sha256={
            p.relative_to(release).as_posix():sha(p) for p in release.rglob("*.jsonl")}))
        atomic_json(root/"data/chunking_baselines/datasets_manifest.json",{"fixture":True})
        atomic_json(root/"data/evaluation/mappings/mappings_manifest.json",{"fixture":True})
        (root/"requirements-embedding.txt").write_text("",encoding="utf8")
        return central,datasets,template

    def test_real_discovery_and_readiness(self):
        config,datasets,mappings=prepare.discover(prepare.ROOT)
        self.assertEqual(len(datasets),5)
        self.assertEqual(sum(d["chunk_count"] for d in datasets),382455)
        self.assertTrue(mappings["ready_for_task03"])

    def test_full_package_fields_no_answers_evidence_or_parent_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
            root=Path(tmp);central,datasets,template=self.fixture_root(root)
            stack.enter_context(patch.object(prepare,"discover",return_value=(central,datasets,{})))
            stack.enter_context(patch.object(prepare,"resolved_config",return_value=(template["embedding_config"],{})))
            output=root/"artifacts/package"
            manifest=prepare.package(root,output)
            self.assertEqual(len(manifest["jobs"]),9)
            self.assertEqual([j["row_count"] for j in manifest["jobs"][5:]],[30,120,30,120])
            for job in manifest["jobs"]:
                for r in rows(output/job["input_path"]):
                    self.assertNotIn("PRIVATE_ANSWER",str(r))
                    self.assertNotIn("PRIVATE_EVIDENCE",str(r))
                    self.assertNotIn("PRIVATE_PARENT",str(r))
                    self.assertNotIn("PRIVATE_RELEVANCE",str(r))
                self.assertEqual(job["input_sha256"],sha(output/job["input_path"]))
            archive=output.with_suffix(".zip")
            with source_directory(archive) as extracted:
                self.assertEqual(prepare.validate_package(extracted),manifest)
            stamp=(output/"package_manifest.json").stat().st_mtime_ns
            self.assertEqual(prepare.package(root,output),manifest)
            self.assertEqual((output/"package_manifest.json").stat().st_mtime_ns,stamp)
            (output/manifest["jobs"][0]["input_path"]).write_text("broken")
            with self.assertRaises(ValueError):prepare.validate_package(output)

    def test_missing_or_changed_dataset_detected(self):
        with patch.object(prepare,"sha",return_value="changed"):
            with self.assertRaises(ValueError):prepare.discover(prepare.ROOT)

    def test_resolve_pin_prompt_pooling_and_dimension(self):
        config=read(prepare.ROOT/"configs/embedding_runtime.json")
        files={name:read(prepare.ROOT/"reports/embedding_comparison"/("model_"+name.replace("/","_")))
               for name in ("config.json","config_sentence_transformers.json","1_Pooling/config.json")}
        resolved,_=prepare.resolved_config(config,lambda model,revision,name:files[name])
        self.assertEqual(len(resolved["model_revision"]),40)
        self.assertEqual(resolved["query_prompt"],files["config_sentence_transformers.json"]["prompts"]["query"])
        self.assertEqual(resolved["document_prompt"],"")
        for field,value in (("dimension",8),("query_prompt","wrong"),("max_sequence_length",999999)):
            modified=read(prepare.ROOT/"configs/embedding_runtime.json")
            modified["embedding"][field]=value
            with self.assertRaises(ValueError):prepare.resolved_config(modified,lambda m,r,n:files[n])

    def test_reusable_embedding_is_copied_and_invalid_model_rejected(self):
        with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack,redirect_stdout(io.StringIO()):
            root=Path(tmp);p=root/"input";m=fixture_package(p)
            state=all_embed.run(p,root/"run",selected=["fixed_0"],include_queries=False,
                               encoder_factory="test_embedding_support:MockEncoder",test_tokenizer=MockTokenizer(),test_devices=["mock:0"])
            folder=root/"run/documents/fixed_0"
            local=root/"data/embeddings/fixed_0";shutil.copytree(folder,local)
            config=state["embedding_config"]
            d=dict(name="fixed_0",sha256=state["jobs"][0]["source_sha256"],chunk_count=state["jobs"][0]["row_count"])
            inventory=prepare.existing_inventory(root,[d],config)
            self.assertEqual(inventory["fixed_0"]["status"],"reusable")
            inventory=prepare.existing_inventory(root,[d],dict(config,model_revision="c"*40))
            self.assertEqual(inventory["fixed_0"]["status"],"incompatible")


class ImportTests(unittest.TestCase):
    def test_safe_zip_rejects_escape_absolute_drive_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("../escape","/absolute","C:/absolute",r"..\escape"):
                z=root/"evil.zip"
                with zipfile.ZipFile(z,"w") as f:f.writestr(name,"x")
                with self.subTest(name=name),self.assertRaises(ValueError):
                    with source_directory(z):pass
            z=root/"symlink.zip"
            with zipfile.ZipFile(z,"w") as f:
                info=zipfile.ZipInfo("link");info.external_attr=(0o120777<<16)
                f.writestr(info,"outside")
            with self.assertRaises(ValueError):
                with source_directory(z):pass

    def test_mock_import_rejected_by_default(self):
        with self.assertRaisesRegex(ValueError,"Mock"):
            importer.validate_config({"test_only_mock":True},Path("."))

    def test_import_complete_fixture_idempotence_offline_validation_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack,redirect_stdout(io.StringIO()):
            root=Path(tmp);p=root/"input";fixture_package(p)
            state=all_embed.run(p,root/"run",encoder_factory="test_embedding_support:MockEncoder",
                               test_tokenizer=MockTokenizer(),test_devices=["mock:0","mock:1"])
            expected={j["name"]:j for j in state["jobs"]}
            stack.enter_context(patch.object(importer,"validate_config",return_value=None))
            stack.enter_context(patch.object(importer,"expected_inputs",return_value=expected))
            destination=root/"local/embeddings"
            (destination/"qwen3_text").mkdir(parents=True)
            (destination/"qwen3_text/legacy.npy").write_bytes(b"preserve")
            first=importer.import_run(root/"run",root,destination)
            self.assertEqual(first["imported_artifacts"],9)
            self.assertTrue(read(destination/"embeddings_manifest.json")["ready_for_task04"])
            artifact=destination/"fixed_0/embeddings.npy";stamp=artifact.stat().st_mtime_ns
            importer.import_run(root/"run",root,destination)
            self.assertEqual(artifact.stat().st_mtime_ns,stamp)
            snapshot={f:sha(f) for f in destination.rglob("*") if f.is_file()}
            self.assertEqual(importer.import_run(root/"run",root,destination,True)["status"],"passed")
            self.assertEqual(snapshot,{f:sha(f) for f in destination.rglob("*") if f.is_file()})
            self.assertEqual((destination/"qwen3_text/legacy.npy").read_bytes(),b"preserve")
            artifact.write_bytes(b"corrupted")
            with self.assertRaises(ValueError):importer.import_run(root/"run",root,destination)


if __name__=="__main__":
    unittest.main()
