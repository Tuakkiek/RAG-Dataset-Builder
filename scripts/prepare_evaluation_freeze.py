"""Prepare a draft only. A research lead must review and approve it manually."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path

from embedding_io import atomic_json,fingerprint,read,require
from evaluation_inputs import discover_local
from evaluation_protocol import FREEZE_SCHEMA,payload

ROOT=Path(__file__).resolve().parents[1]


def run(root=ROOT,output=None,dry=False):
    root=Path(root).resolve()
    try:
        bundle=discover_local(root)
    except FileNotFoundError as exc:
        if dry:
            return dict(status="full_evaluation_pending",freeze_created=False,reason=str(exc))
        raise
    body=payload(bundle)
    draft=dict(schema_version=FREEZE_SCHEMA,status="awaiting_human_approval",
               created_at_utc=datetime.now(timezone.utc).isoformat(),payload=body,payload_sha256=fingerprint(body),approval=None)
    if dry:
        return dict(status="ready_for_manual_review",freeze_created=False,payload_sha256=draft["payload_sha256"])
    output=Path(output or root/"artifacts/evaluation_freeze/freeze_manifest.draft.json").resolve()
    require(output.name=="freeze_manifest.draft.json","Draft filename must be freeze_manifest.draft.json")
    for protected in ("data","configs","scripts","notebooks","docs"):
        require(not output.is_relative_to(root/protected),"Freeze output overlaps protected inputs")
    require(not (output.parent/"freeze_manifest.approved.json").exists(),
            "An approved freeze exists; use a new freeze directory for a protocol change")
    if output.exists():
        existing=read(output)
        require(existing["status"]=="awaiting_human_approval" and existing["payload"]==body,
                "Existing draft differs; use a new freeze directory")
        return dict(status="awaiting_human_approval",output=str(output),payload_sha256=existing["payload_sha256"])
    atomic_json(output,draft)
    return dict(status="awaiting_human_approval",output=str(output),payload_sha256=draft["payload_sha256"])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--dry-run",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.root,args.output,args.dry_run),ensure_ascii=True))


if __name__=="__main__":
    main()
