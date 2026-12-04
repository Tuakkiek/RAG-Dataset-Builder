"""Package five CPU-only experiments only after complete inputs and a human-approved freeze."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile
import zipfile

from embedding_io import atomic_json,read,require,safe_path,sha,verify_files,exclusive_lock
from evaluation_inputs import discover_local,jsonl_bytes,load_labels
from evaluation_protocol import CODE_FILES,approved_manifest,payload
from retrieval_evaluation import validate_package

ROOT=Path(__file__).resolve().parents[1]
ASSETS=("requirements-evaluation.txt","notebooks/evaluate_retrieval.ipynb")


def check_destination(root,output):
    require(output!=root and not root.is_relative_to(output),"Dedicated package output required")
    for name in ("data","scripts","configs","notebooks","docs","reports", "artifacts/evaluation_freeze"):
        protected=root/name
        require(not output.is_relative_to(protected) and not protected.is_relative_to(output),
                "Package output overlaps protected artifacts")
    return output


def run(root=ROOT,output_dir=None,freeze_path=None,dry=False):
    root=Path(root).resolve()
    try:
        bundle=discover_local(root)
        freeze_path=Path(freeze_path or root/"artifacts/evaluation_freeze/freeze_manifest.approved.json")
        freeze=approved_manifest(freeze_path,payload(bundle))
    except FileNotFoundError as exc:
        if dry:
            return dict(status="experiment_packaging_pending",packages_created=0,reason=str(exc))
        raise
    output=check_destination(root,Path(output_dir or root/"artifacts/experiments").resolve())
    if dry:
        return dict(status="ready",packages_created=0,members=[m["member"] for m in bundle["methods"]])
    from embedding_io import fingerprint
    if output.exists():
        catalog=read(output/"experiments_manifest.json")
        require(catalog["bundle_sha256"]==fingerprint(bundle) and catalog["freeze_sha256"]==sha(freeze_path),
                "Existing packages belong to another freeze")
        require(len(catalog["packages"])==5,"Incomplete package catalog")
        for entry,method in zip(catalog["packages"],bundle["methods"],strict=True):
            require(entry["experiment_id"]==method["experiment_id"] and entry["member"]==method["member"],
                    "Package assignment differs")
            verify_files(output,{entry["zip_path"]:entry["zip_sha256"]})
            member_root=safe_path(output,entry["directory"])
            require(sha(member_root/"package_manifest.json")==entry["package_manifest_sha256"],
                    "Member package manifest differs from catalog")
            validate_package(member_root)
        return dict(status="reused",packages_created=0,packages_validated=5,output=str(output))
    output.parent.mkdir(parents=True,exist_ok=True)
    # Lock the parent without ever creating a partially published official package root.
    with exclusive_lock(output.parent/".experiment-packaging-lock"):
        require(not output.exists(),"Another packaging process published this output")
        with tempfile.TemporaryDirectory(prefix=".experiments-",dir=output.parent) as temporary:
            stage=Path(temporary)/"packages";stage.mkdir()
            entries=[]
            for method in bundle["methods"]:
                name=method["member"]+"_"+method["experiment_id"]+"_"+method["name"]
                folder=stage/name;folder.mkdir()
                def copy(relative):
                    target=safe_path(folder,relative);target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(safe_path(root,relative),target)
                for script in CODE_FILES:
                    copy("scripts/"+script)
                for asset in ASSETS:
                    copy(asset)
                for file in ("index.faiss","chunk_ids.jsonl","index_manifest.json"):
                    copy(method["index_path"]+"/"+file)
                for spec in bundle["queries"].values():
                    query_manifest=read(safe_path(root,spec["path"])/"manifest.json")
                    for file in ("manifest.json",*query_manifest["files_sha256"]):
                        copy(spec["path"]+"/"+file)
                for spec in method["labels"].values():
                    target=safe_path(folder,spec["path"]);target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes(jsonl_bytes(load_labels(root,spec)))
                    require(sha(target)==spec["sha256"],"Packaged label checksum differs")
                atomic_json(folder/"evaluation_bundle.json",bundle)
                shutil.copyfile(freeze_path,folder/"freeze_manifest.approved.json")
                (folder/"README.md").write_text(
                    f"# {method['member']} — {method['experiment_id']} {method['name']}\n\n"
                    "Use Python 3.11–3.13 and CPU. No model download, GPU, embedding or index build.\n\n"
                    "Git Bash (inside this extracted directory):\n\n"
                    "    python -m venv .venv\n"
                    "    source .venv/Scripts/activate\n"
                    "    python -m pip install -r requirements-evaluation.txt\n"
                    "    python scripts/evaluate_retrieval.py --package . --split all --output-dir ../results_"+name+"\n\n"
                    "Kaggle: upload this directory or ZIP as a private Dataset and run notebooks/evaluate_retrieval.ipynb "
                    "with Accelerator=None. Set PACKAGE_HINT if more than one package is attached.\n\n"
                    "Primary questions and variants are reported separately. Do not tune using Test results. "
                    "Keep labels, frozen code and artifacts unchanged. Results are written outside this package.\n",
                    encoding="utf-8")
                files={p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob("*")) if p.is_file()}
                atomic_json(folder/"package_manifest.json",dict(schema_version="retrieval_member_package_v1",status="complete",
                            experiment_id=method["experiment_id"],name=method["name"],member=method["member"],
                            research_eligible=bundle["research_eligible"],bundle_sha256=fingerprint(bundle),
                            freeze_sha256=sha(freeze_path),files_sha256=files))
                validate_package(folder)
                archive=stage/(name+".zip")
                with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as zipped:
                    for file in sorted(folder.rglob("*")):
                        if file.is_file():
                            zipped.write(file,file.relative_to(folder).as_posix())
                entries.append(dict(member=method["member"],experiment_id=method["experiment_id"],name=method["name"],
                                    directory=name,zip_path=archive.name,zip_sha256=sha(archive),
                                    package_manifest_sha256=sha(folder/"package_manifest.json")))
            require(discover_local(root)==bundle,"Inputs changed during packaging")
            approved_manifest(freeze_path,payload(bundle))
            atomic_json(stage/"experiments_manifest.json",dict(schema_version="retrieval_experiments_v1",status="complete",
                        research_eligible=bundle["research_eligible"],bundle_sha256=fingerprint(bundle),
                        freeze_sha256=sha(freeze_path),packages=entries))
            stage.rename(output)
    return dict(status="complete",packages_created=5,output=str(output))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--freeze",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.root,args.output_dir,args.freeze,args.dry_run),ensure_ascii=True))


if __name__=="__main__":
    main()
