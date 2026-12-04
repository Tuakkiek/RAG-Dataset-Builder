import tempfile
from pathlib import Path
import unittest

from embed_dataset import format_input, preflight
from embedding_io import rows
from test_embedding_support import MockTokenizer, fixture_package


class QueryEmbeddingTests(unittest.TestCase):
    def test_prompt_applied_once_and_document_unchanged(self):
        config={"query_prompt":"Instruct: retrieve\nQuery:"}
        question="Câu hỏi tiếng Việt?"
        self.assertEqual(format_input(question,"query",config),config["query_prompt"]+question)
        self.assertEqual(format_input(question,"document",config),question)

    def test_query_preflight_includes_instruction_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);m=fixture_package(p)
            j=dict(m["jobs"][5],input_path=str(p/m["jobs"][5]["input_path"]))
            c=m["embedding_config"]
            original=list(rows(j["input_path"]))
            stats=preflight(j,MockTokenizer(),c)
            self.assertEqual(stats["max"],len(original[0]["text"])+len(c["query_prompt"])+2)
            self.assertEqual(list(rows(j["input_path"])),original)

    def test_dev_test_variants_keep_raw_fields_and_original_question_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);m=fixture_package(p)
            for j in m["jobs"][5:]:
                records=list(rows(p/j["input_path"]))
                self.assertEqual(len(records),j["row_count"])
                self.assertEqual([r[j["id_field"]] for r in records],[f"{j['name']}_{n}" for n in range(j["row_count"])])
                self.assertTrue(all("answer" not in r and "evidence" not in r for r in records))
                if j["id_field"]=="variant_id":
                    self.assertEqual([r["original_question_id"] for r in records],
                                     [f"{j['name'].split('_')[0]}_{n}" for n in range(j["row_count"])])


if __name__=="__main__":
    unittest.main()
