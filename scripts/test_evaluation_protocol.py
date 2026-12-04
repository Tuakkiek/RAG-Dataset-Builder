from copy import deepcopy
from datetime import datetime,timezone,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from embedding_io import atomic_json,fingerprint
from evaluation_protocol import FREEZE_SCHEMA,PROTOCOL,approved_manifest,payload


class FreezeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"fixture-freeze.json"
        self.body=payload(dict(fixture_only=True))
        self.manifest=dict(schema_version=FREEZE_SCHEMA,status="approved",payload=self.body,
                           payload_sha256=fingerprint(self.body),
                           approval=dict(approved_by="Fixture reviewer",approved_at_utc=datetime.now(timezone.utc).isoformat(),
                                         payload_sha256=fingerprint(self.body)))

    def check(self):
        atomic_json(self.path,self.manifest)
        return approved_manifest(self.path,self.body)

    def test_valid_human_edit_is_read_only(self):
        atomic_json(self.path,self.manifest)
        before=self.path.read_bytes()
        self.assertEqual(approved_manifest(self.path,self.body),self.manifest)
        self.assertEqual(self.path.read_bytes(),before)

    def test_draft_not_approved(self):
        self.manifest["status"]="awaiting_human_approval"
        with self.assertRaisesRegex(ValueError,"approved manually"):
            self.check()

    def test_missing_approval(self):
        self.manifest["approval"]=None
        with self.assertRaisesRegex(ValueError,"Human approver"):
            self.check()

    def test_empty_approver(self):
        self.manifest["approval"]["approved_by"]=" "
        with self.assertRaises(ValueError):
            self.check()

    def test_unbound_approval(self):
        self.manifest["approval"]["payload_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"bind"):
            self.check()

    def test_mutated_payload(self):
        self.manifest["payload"]["bundle"]["fixture_only"]=False
        with self.assertRaisesRegex(ValueError,"checksum"):
            self.check()

    def test_future_approval(self):
        self.manifest["approval"]["approved_at_utc"]=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError,"future"):
            self.check()

    def test_non_utc_approval(self):
        self.manifest["approval"]["approved_at_utc"]="2026-01-01T12:00:00+07:00"
        with self.assertRaisesRegex(ValueError,"UTC"):
            self.check()

    def test_naive_approval(self):
        self.manifest["approval"]["approved_at_utc"]="2026-01-01T12:00:00"
        with self.assertRaisesRegex(ValueError,"UTC"):
            self.check()

    def test_code_change_invalidates_freeze(self):
        with patch("evaluation_protocol.code_hashes",return_value={}):
            with self.assertRaisesRegex(ValueError,"changed since freeze"):
                self.check()

    def test_protocol_change_invalidates_freeze(self):
        self.manifest["payload"]["protocol"]=dict(PROTOCOL,search_k=20)
        self.manifest["payload_sha256"]=fingerprint(self.manifest["payload"])
        self.manifest["approval"]["payload_sha256"]=self.manifest["payload_sha256"]
        with self.assertRaisesRegex(ValueError,"changed since freeze"):
            self.check()

    def test_input_change_invalidates_freeze(self):
        atomic_json(self.path,self.manifest)
        with self.assertRaisesRegex(ValueError,"inputs changed"):
            approved_manifest(self.path,payload(dict(fixture_only="changed")))


if __name__=="__main__":
    unittest.main()
