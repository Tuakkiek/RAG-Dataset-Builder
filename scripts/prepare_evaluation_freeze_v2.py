"""Prepare an independent V2 draft with the unchanged retrieval/statistics contract."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path

from embedding_io import atomic_json,fingerprint,read,require
from evaluation_protocol import FREEZE_SCHEMA,payload
from gold_v2_common import VERSION,checked_output,paths
from gold_v2_inputs import discover


def run(root,output=None,dry=False):
    root=Path(root).resolve()
    try:bundle=discover(root)
    except FileNotFoundError as exc:
        if dry:return dict(status="gold_v2_evaluation_pending",freeze_created=False,reason=str(exc))
        raise
    body=payload(bundle)
    output=Path(output or paths(root)["freeze"]/"freeze_manifest.draft.json").resolve()
    checked_output(root,output.parent,"freeze")
    require(output.name=="freeze_manifest.draft.json","Only a draft freeze filename is permitted")
    require(not (output.parent/"freeze_manifest.approved.json").exists(),"Existing approval is preserved; choose a new V2 freeze directory")
    draft=dict(schema_version=FREEZE_SCHEMA,gold_version=VERSION,status="awaiting_human_approval",
               created_at_utc=datetime.now(timezone.utc).isoformat(),payload=body,payload_sha256=fingerprint(body),approval=None)
    if dry:return dict(status="ready_for_manual_review",freeze_created=False,payload_sha256=draft["payload_sha256"])
    if output.exists():
        old=read(output);require(old["payload"]==body and old["status"]=="awaiting_human_approval","Existing V2 draft differs")
        return dict(status="awaiting_human_approval",output=str(output))
    atomic_json(output,draft)
    return dict(status="awaiting_human_approval",output=str(output))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args();print(json.dumps(run(args.root,args.output,args.dry_run),ensure_ascii=True))
