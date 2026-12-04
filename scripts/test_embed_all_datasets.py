import ast
from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import embed_all_datasets as all_embed
import embed_dataset
from embedding_io import atomic_json, fingerprint, read, rows, sha
from test_embedding_support import MockEncoder, MockTokenizer, fixture_package

FACTORY="test_embedding_support:MockEncoder"


def run_mock(package, output, **kwargs):
    return all_embed.run(package,output,encoder_factory=FACTORY,test_tokenizer=MockTokenizer(),
                         test_devices=["mock:0","mock:1"],**kwargs)


class MultiWorkerTests(unittest.TestCase):
    def test_two_spawned_workers_complete_and_reuse_without_encoder(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);package=root/"input";fixture_package(package,11)
            output=root/"output"
            state=run_mock(package,output,shard_size=7)
            self.assertEqual(state["status"],"complete")
            self.assertFalse(state["ready_for_task04"])
            telemetry=read(output/"gpu_worker_stats.json")
            self.assertEqual(len(telemetry["workers"]),2)
            self.assertEqual({e["worker"] for e in telemetry["events"]},{0,1})
            self.assertTrue(any(e["oom_count"]>0 for e in telemetry["events"]))
            self.assertEqual(len(state["artifacts"]),9)
            for a in state["artifacts"]:
                self.assertEqual(a["manifest"]["dimension"],8)
            before={p:(sha(p),p.stat().st_mtime_ns) for p in output.glob("*/**/manifest.json")}
            with patch.object(all_embed,"schedule",side_effect=AssertionError("Encoder reloaded")):
                reused=run_mock(package,output,shard_size=7)
            self.assertTrue(all(a["status"]=="reused" for a in reused["artifacts"]))
            self.assertEqual(before,{p:(sha(p),p.stat().st_mtime_ns) for p in output.glob("*/**/manifest.json")})
            checked=run_mock(package,output,validate_only=True)
            self.assertEqual(checked["status"],"passed")

    def test_soft_limit_partial_and_cross_session_resume_on_new_mount(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);package=root/"input";fixture_package(package,11)
            old=root/"old"
            partial=run_mock(package,old,max_runtime_minutes=0,shutdown_buffer_minutes=0)
            self.assertEqual(partial["status"],"partial")
            self.assertTrue((old/"resume_manifest.json").exists())
            self.assertEqual(partial["artifacts"],[])
            # Commit one shard to model interruption after a successful batch.
            job=partial["jobs"][0];shard=partial["plans"][job["name"]][0];c=partial["embedding_config"]
            embed_dataset.process_shard(job,shard,old,c,partial["execution"],MockEncoder(c,"mock"))
            changed_mount=root/"new_input";shutil.copytree(package,changed_mount)
            resumed=run_mock(changed_mount,root/"new_run",resume_from=old)
            self.assertEqual(resumed["status"],"complete")
            telemetry=read(root/"new_run/gpu_worker_stats.json")
            self.assertLess(sum(e["newly_encoded_rows"] for e in telemetry["events"]),sum(j["row_count"] for j in resumed["jobs"]))
            self.assertEqual(run_mock(changed_mount,root/"new_run",validate_only=True)["status"],"passed")

    def test_resume_rejects_changed_input_and_shard_layout(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);p=root/"input";fixture_package(p)
            out=root/"out"
            run_mock(p,out,max_runtime_minutes=0,shutdown_buffer_minutes=0)
            with self.assertRaisesRegex(ValueError,"Resume data"):
                run_mock(p,out,shard_size=3)
            manifest=read(p/"package_manifest.json")
            manifest["embedding_config"]["model_revision"]="b"*40
            manifest["config_fingerprint"]=fingerprint(manifest["embedding_config"])
            atomic_json(p/"package_manifest.json",manifest)
            with self.assertRaisesRegex(ValueError,"Resume data"):
                run_mock(p,out)

    def test_validate_only_never_loads_model_and_detects_missing_artifact(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);p=root/"input";fixture_package(p)
            run_mock(p,root/"out")
            with patch.object(all_embed,"tokenizer_for",side_effect=AssertionError),patch.object(all_embed,"detect_devices",side_effect=AssertionError):
                self.assertEqual(run_mock(p,root/"out",validate_only=True)["status"],"passed")
            state=read(root/"out/run_manifest.json")
            state["artifacts"].pop()
            atomic_json(root/"out/run_manifest.json",state)
            with self.assertRaisesRegex(ValueError,"missing artifacts"):
                run_mock(p,root/"out",validate_only=True)

    def test_dry_run_has_no_outputs_or_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"input";fixture_package(p)
            with patch.object(all_embed,"tokenizer_for",side_effect=AssertionError):
                result=all_embed.run(p,root/"out",dry=True)
            self.assertEqual(len(result["jobs"]),9)
            self.assertFalse((root/"out").exists())

    def test_worker_failure_saves_failed_resume_manifest(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);p=root/"input";manifest=fixture_package(p)
            first=manifest["jobs"][0];source=p/first["input_path"]
            data=list(rows(source));data[0]["text"]="RAISE_FAILURE"
            from embedding_io import id_digest,line_bytes
            source.write_bytes(b"".join(line_bytes(r) for r in data))
            first["input_sha256"]=sha(source);first["row_ids_sha256"]=id_digest(data,"chunk_id")
            manifest["files_sha256"][first["input_path"]]=sha(source)
            atomic_json(p/"package_manifest.json",manifest)
            state=run_mock(p,root/"out")
            self.assertEqual(state["status"],"failed")
            self.assertTrue(state["failures"])
            self.assertEqual(read(root/"out/resume_manifest.json")["status"],"failed")

    def test_consistency_tolerance_rejects_bad_replica(self):
        c={"dimension":8}
        reference=MockEncoder(c,"mock").encode(["a","b"])
        self.assertGreater(all_embed.compare_probes(reference,reference)["min_cosine"],.9999)
        bad=reference.copy();bad[0]=np.roll(bad[0],1)
        with self.assertRaisesRegex(ValueError,"consistency"):
            all_embed.compare_probes(reference,bad)

    def test_gpu_request_does_not_fallback(self):
        with patch.object(all_embed.subprocess,"check_output",return_value='{"available":true,"count":1}'):
            with self.assertRaisesRegex(ValueError,"Requested 2"):
                all_embed.detect_devices(2,"cuda")
            self.assertEqual(all_embed.detect_devices(1,"cuda"),["cuda:0"])
        self.assertEqual(all_embed.detect_devices(2,"cpu"),["cpu"])

    def test_notebook_structure_and_top_to_bottom_fixture(self):
        notebook=read(Path(__file__).resolve().parents[1]/"notebooks/embed_all_datasets.ipynb")
        self.assertEqual(notebook["nbformat"],4)
        cells=[c for c in notebook["cells"] if c["cell_type"]=="code"]
        for cell in cells:
            ast.parse("".join(cell["source"]))
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);input_root=root/"inputs";p=input_root/"package";fixture_package(p)
            work=root/"working";work.mkdir()
            commands=[]
            real_run=all_embed.run
            def subprocess_run(command,**kwargs):
                commands.append(list(map(str,command)))
                if any(str(a).endswith("embed_all_datasets.py") for a in command):
                    args=list(map(str,command))
                    output=Path(args[args.index("--output")+1]) if "--output" in args else root/"unused"
                    if "--validate-only" in args:
                        result=run_mock(p,output,validate_only=True)
                    else:
                        result=run_mock(p,output,pilot="--pilot" in args,limit=500)
                    return __import__("subprocess").CompletedProcess(command,0)
                return __import__("subprocess").CompletedProcess(command,0)
            namespace={}
            with patch("subprocess.run",side_effect=subprocess_run),patch("shutil.which",return_value=None):
                for cell in cells:
                    source="".join(cell["source"])
                    source=source.replace('Path("/kaggle/input")',repr(str(input_root)))
                    source=source.replace('INPUT_ROOT = '+repr(str(input_root)),'INPUT_ROOT = Path('+repr(str(input_root))+')')
                    source=source.replace('Path("/kaggle/working/rag_embedding")','Path('+repr(str(work/"run"))+')')
                    source=source.replace('Path("/kaggle/working/embedding_venv")','Path('+repr(str(work/"venv"))+')')
                    source=source.replace('Path("/kaggle/working/rag_embedding_output.zip")','Path('+repr(str(work/"output.zip"))+')')
                    source=source.replace('shutil.disk_usage("/kaggle/working")','shutil.disk_usage('+repr(str(work))+')')
                    exec(compile(source,"notebook_cell","exec"),namespace)
            self.assertTrue((work/"output.zip").exists())
            self.assertEqual(namespace["STATE"]["status"],"complete")
            self.assertTrue(any("--pilot" in c for c in commands))
            self.assertTrue(any("--validate-only" in c for c in commands))


if __name__=="__main__":
    unittest.main()
