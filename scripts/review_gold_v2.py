"""Human-operated loopback review UI. Explicit clicks only; never runs research pipelines."""
import argparse
from copy import deepcopy
from datetime import datetime,timezone
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import secrets
import threading
from urllib.parse import parse_qs,urlparse,quote

from embedding_io import atomic_json,fingerprint,read,require,rows,safe_path,sha
from evaluation_inputs import jsonl_bytes
from gold_v2_audit import audit
from gold_v2_common import RAW_FILES,paths,raw_hashes
from gold_v2_review_data import (atomic_bytes,prepare_session,refresh_audit,require_unreleased,
                                synchronize_question,table_artifacts)
from release_gold_v2 import review_decisions

ROOT=Path(__file__).resolve().parents[1]


def now():return datetime.now(timezone.utc).isoformat()


class ReviewStore:
    def __init__(self,root,session):
        self.root=Path(root).resolve();self.folder=Path(session).resolve()
        self.lock=threading.RLock()
        self.manifest=read(self.folder/"session_manifest.json")
        self.data=audit(self.root)
        self.check_current()
        self.order=[r["question_id"] for r in sorted(self.data["review_rows"],key=lambda r:(not r["priority"],r["question_id"]))]
        self.gold={q["id"]:q for q in self.data["gold"]}
        self.dossiers={q["question_id"]:q for q in self.data["review_rows"]}
        records=list(rows(self.folder/"human_reviews.jsonl"))
        self.reviews={r["question_id"]:r for r in records}
        self.review_sha256=sha(self.folder/"human_reviews.jsonl")
        require(len(records)==len(self.reviews)==len(self.order) and set(self.reviews)==set(self.order),"Review records are incomplete/duplicated")
        require(all(self.reviews[q]["question_fingerprint"]==self.dossiers[q]["question_fingerprint"] for q in self.order),
                "Review records have stale question fingerprints")

    def check_current(self):
        require(fingerprint(raw_hashes(self.root))==self.manifest["source_fingerprint"],
                "Gold V2 changed outside this session. Prepare a fresh review session before continuing.")
        if hasattr(self,"review_sha256"):
            require(sha(self.folder/"human_reviews.jsonl")==self.review_sha256,
                    "Review file changed outside the Local tool; restart before continuing")
        errors=[*self.data["issues"],*[p for r in self.data["review_rows"] for p in r["problems"] if p["severity"]=="error"]]
        require(not errors,"Source/schema errors must be resolved before review")

    def _pending_approval(self):
        atomic_json(self.folder/"human_approval.json",dict(schema_version="gold_v2_approval_v1",status="awaiting_human_approval",
            source_fingerprint=self.manifest["source_fingerprint"],approved_by=None,approved_at_utc=None,review_records_sha256=None))

    def _persist(self):
        require(sha(self.folder/"human_reviews.jsonl")==self.review_sha256,
                "Review file changed outside the Local tool; restart before saving")
        atomic_bytes(self.folder/"human_reviews.jsonl",jsonl_bytes([self.reviews[q] for q in self.order]))
        self.review_sha256=sha(self.folder/"human_reviews.jsonl")
        self._pending_approval()

    def _event(self,action,question_id,reviewer,detail=None):
        with (self.folder/"review_events.jsonl").open("a",encoding="utf-8",newline="\n") as stream:
            stream.write(json.dumps(dict(timestamp=now(),action=action,question_id=question_id,
                      reviewer=reviewer,detail=detail),ensure_ascii=False)+"\n")

    def overview(self):
        with self.lock:
            self.check_current()
            items=[dict(question_id=q,priority=self.dossiers[q]["priority"],question=self.gold[q]["question"],
                        language=self.gold[q]["language"],category=self.gold[q]["category"],split=self.gold[q]["split"],
                        decision=self.reviews[q]["decision"],issue_count=len(self.dossiers[q]["problems"])) for q in self.order]
            approved=sum(row["decision"]=="approved" for row in self.reviews.values())
            return dict(items=items,total=len(items),approved=approved,
                        approval=read(self.folder/"human_approval.json")["status"],source_fingerprint=self.manifest["source_fingerprint"])

    def item(self,qid):
        with self.lock:
            self.check_current();require(qid in self.gold,"Unknown Question ID")
            q=self.gold[qid]
            return dict(question=q,dossier=self.dossiers[qid],review=self.reviews[qid],
                        media=[dict(pdf="/source?"+f"question_id={quote(qid)}&evidence={i}&kind=pdf" if e["pdf_path"] else None,
                                    structured="/source?"+f"question_id={quote(qid)}&evidence={i}&kind=structured")
                               for i,e in enumerate(q["evidence"])])

    def save(self,body):
        with self.lock:
            require_unreleased(self.root);self.check_current()
            qid=body["question_id"];require(qid in self.gold,"Unknown Question ID")
            require(body["question_fingerprint"]==self.dossiers[qid]["question_fingerprint"],"Stale question edit")
            action=body["intent"];require(action in ("save_draft","needs_revision","approve_question"),"Explicit review intent is required")
            reviewer=body.get("reviewer","").strip()
            require(reviewer,"Enter the actual reviewer name")
            row=dict(self.reviews[qid])
            for field in ("question_answer_variant_checked","evidence_pages_source_checked","evidence_policy",
                          "candidate_decisions","additional_source_label_decisions","notes"):
                row[field]=body[field]
            require(set(row["candidate_decisions"])==set(self.reviews[qid]["candidate_decisions"]) and
                    set(row["additional_source_label_decisions"])==set(self.reviews[qid]["additional_source_label_decisions"]),
                    "Decisions must cover exactly the displayed source labels")
            row.update(decision="pending" if action=="save_draft" else "needs_revision",
                       approved_by=None,approved_at_utc=None)
            if action=="approve_question":
                require(body.get("explicit_confirmation") is True,"Confirm this question explicitly")
                row.update(decision="approved",approved_by=reviewer,approved_at_utc=now())
                subset=dict(self.data,gold=[self.gold[qid]],review_rows=[self.dossiers[qid]],issues=[])
                review_decisions(subset,[row],dict(schema_version="gold_v2_approval_v1",status="approved",
                   source_fingerprint=self.manifest["source_fingerprint"],approved_by=reviewer,approved_at_utc=row["approved_at_utc"]))
            if action=="needs_revision":require(isinstance(row["notes"],str) and row["notes"].strip(),"Explain the requested correction")
            self.reviews[qid]=row;self._persist()
            self._event(action,qid,reviewer,dict(notes=row["notes"]))
            return dict(status=row["decision"],question_id=qid)

    def edit_evidence(self,body):
        """Only a human-submitted evidence edit; content/split and candidate labels cannot change."""
        with self.lock:
            require_unreleased(self.root);self.check_current()
            require(body.get("explicit_confirmation") is True and body.get("reason","").strip() and body.get("reviewer","").strip(),
                    "Evidence edits require an explicit human confirmation, reviewer and reason")
            qid=body["question_id"];require(qid in self.gold,"Unknown Question ID")
            require(body["question_fingerprint"]==self.dossiers[qid]["question_fingerprint"],"Stale evidence edit")
            original=next(q for q in self.data["original"] if q["id"]==qid)
            edited=deepcopy(original)
            proposed=body["evidence"]
            require(isinstance(proposed,list) and proposed,"At least one Evidence record is required")
            sources={r["chunk_id"]:r for r in [*self.data["children"].values()]}
            evidence=[]
            for entry in proposed:
                cid=entry["chunk_id"]
                require(cid in original["relevant_chunk_ids"],"Only existing source-relevant IDs can be edited; candidates require separate judgement")
                child=sources[cid];pages=entry["pages"]
                require(pages and all(type(p) is int and p>=1 for p in pages) and pages==sorted(set(pages)),"Use ascending 1-based PDF pages")
                require(isinstance(entry["quote"],str) and entry["quote"],"Paste the exact supporting quote")
                known=next((e for e in original["evidence"] if e["chunk_id"]==cid),None)
                pdf=known["pdf_path"] if known else next((e["pdf_path"] for e in original["evidence"] if e["doc_id"]==child["doc_id"]),None)
                result=dict(known or {},doc_id=child["doc_id"],chunk_id=cid,parent_id=child["parent_id"],
                            source_path=child["source_path"],pdf_path=pdf,pages=pages,page_start=min(pages),page_end=max(pages),
                            quote=entry["quote"])
                if "quote_exact_normalized_in_gold_ids" in result:
                    result["quote_exact_normalized_in_gold_ids"]=[c for c in original["relevant_chunk_ids"]
                        if entry["quote"] in sources[c]["text"]]
                evidence.append(result)
            edited["evidence"]=evidence
            require(all(edited[k]==original[k] for k in ("question","answer","query_variants","split","origin","legacy_id",
                                                       "relevant_chunk_ids","candidate_equivalent_chunk_ids")),
                    "This editor may only change Evidence annotations")
            release=paths(self.root)["release"]
            backup={p:p.read_bytes() for p in release.iterdir() if p.is_file()}
            try:
                synchronize_question(self.root,edited)
                summary,data=refresh_audit(self.root)
            except Exception:
                for path,content in backup.items():atomic_bytes(path,content)
                raise
            self.data=data;self.gold={q["id"]:q for q in data["gold"]};self.dossiers={r["question_id"]:r for r in data["review_rows"]}
            for key,row in self.reviews.items():
                if row["question_fingerprint"]!=self.dossiers[key]["question_fingerprint"]:
                    row.update(question_fingerprint=self.dossiers[key]["question_fingerprint"],decision="pending",
                               approved_by=None,approved_at_utc=None,question_answer_variant_checked=False,
                               evidence_pages_source_checked=False,evidence_policy=None,
                               candidate_decisions={c:None for c in self.dossiers[key]["candidate_equivalent_chunk_ids"]},
                               additional_source_label_decisions={c:None for c in self.dossiers[key]["additional_source_labels"]},notes="")
            self.manifest.update(source_fingerprint=data["source_fingerprint"],audit_dir=data["audit_dir"])
            atomic_json(self.folder/"session_manifest.json",self.manifest)
            self._persist();table_artifacts(self.folder,data)
            self._event("edit_evidence",qid,body["reviewer"],dict(reason=body["reason"],before=original["evidence"],after=evidence))
            return dict(status="updated_pending_review",question_id=qid)

    def finalize(self,body):
        with self.lock:
            require_unreleased(self.root);self.check_current()
            require(body.get("explicit_confirmation") is True,"Final Gold approval requires a separate explicit human confirmation")
            reviewer=body.get("reviewer","").strip();require(reviewer,"Enter the final approver name")
            approval=dict(schema_version="gold_v2_approval_v1",status="approved",approved_by=reviewer,
                          approved_at_utc=now(),source_fingerprint=self.manifest["source_fingerprint"],
                          review_records_sha256=sha(self.folder/"human_reviews.jsonl"))
            review_decisions(self.data,[self.reviews[q] for q in self.order],approval)
            atomic_json(self.folder/"human_approval.json",approval)
            self._event("human_final_approval",None,reviewer)
            return dict(status="approved_by_human",release_published=False)

    def check(self):
        overview=self.overview()
        if overview["approval"]=="approved":
            approval=read(self.folder/"human_approval.json")
            require(approval["review_records_sha256"]==sha(self.folder/"human_reviews.jsonl"),"Final approval is stale")
            review_decisions(self.data,[self.reviews[q] for q in self.order],approval)
        return dict(status="ready_for_release" if overview["approval"]=="approved" else "awaiting_human_review",
                    approved=overview["approved"],total=overview["total"],approval=overview["approval"])


def handler_for(store,token):
    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self,status,content,content_type="application/json; charset=utf-8"):
            self.send_response(status);self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(content)))
            self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.end_headers();self.wfile.write(content)
        def json(self,status,value):self.send_bytes(status,json.dumps(value,ensure_ascii=False).encode())
        def do_GET(self):
            try:
                url=urlparse(self.path);args=parse_qs(url.query)
                if url.path=="/":
                    page=Path(__file__).with_name("gold_v2_review_ui.html").read_text(encoding="utf-8")
                    self.send_bytes(200,page.replace("REVIEW_CSRF_TOKEN",token).encode(),"text/html; charset=utf-8")
                elif url.path=="/api/session":self.json(200,store.overview())
                elif url.path=="/api/question":self.json(200,store.item(args["id"][0]))
                elif url.path=="/source":
                    item=store.item(args["question_id"][0]);e=item["question"]["evidence"][int(args["evidence"][0])]
                    kind=args["kind"][0];require(kind in ("pdf","structured"),"Unknown source type")
                    file=safe_path(store.root,e["pdf_path"]) if kind=="pdf" else safe_path(store.root/"data/mineru",e["source_path"])
                    self.send_bytes(200,file.read_bytes(),"application/pdf" if kind=="pdf" else "application/json; charset=utf-8")
                elif url.path=="/table":
                    self.send_bytes(200,(store.folder/"review_table.html").read_bytes(),"text/html; charset=utf-8")
                else:self.json(404,dict(error="Not found"))
            except (ValueError,KeyError,IndexError,FileNotFoundError) as exc:self.json(409,dict(error=str(exc)))
        def do_POST(self):
            try:
                require(self.headers.get("X-Review-Token")==token,"Invalid review token")
                origin=self.headers.get("Origin")
                require(origin is None or origin in (f"http://127.0.0.1:{self.server.server_port}",f"http://localhost:{self.server.server_port}"),
                        "Cross-origin review requests are forbidden")
                size=int(self.headers.get("Content-Length","0"));require(0<size<=1024*1024,"Invalid request size")
                body=json.loads(self.rfile.read(size))
                if self.path=="/api/review":result=store.save(body)
                elif self.path=="/api/annotation":result=store.edit_evidence(body)
                elif self.path=="/api/finalize":result=store.finalize(body)
                else:raise ValueError("Unknown review action")
                self.json(200,result)
            except (ValueError,KeyError,TypeError,FileNotFoundError) as exc:self.json(400,dict(error=str(exc)))
        def log_message(self,*args):pass
    return Handler


def serve(root,session,port=8765):
    store=ReviewStore(root,session);token=secrets.token_urlsafe(32)
    with ThreadingHTTPServer(("127.0.0.1",port),handler_for(store,token)) as server:
        print(f"Gold V2 review: http://127.0.0.1:{server.server_port} — Ctrl+C to stop",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("prepare","serve","check"))
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--session",type=Path)
    parser.add_argument("--audit-dir",type=Path)
    parser.add_argument("--port",type=int,default=8765)
    args=parser.parse_args();session=args.session or args.root/"artifacts/gold_v2_review"
    if args.action=="prepare":result=prepare_session(args.root,session,args.audit_dir)
    elif args.action=="check":result=ReviewStore(args.root,session).check()
    else:serve(args.root,session,args.port);return
    print(json.dumps(result,ensure_ascii=True))


if __name__=="__main__":main()
