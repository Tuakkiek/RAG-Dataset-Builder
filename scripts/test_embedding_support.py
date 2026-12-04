"""Deterministic test doubles. This module is excluded from the upload package."""
import hashlib
from pathlib import Path
import shutil

import numpy as np


class OutOfMemoryError(RuntimeError):
    pass


class MockTokenizer:
    def __call__(self, texts, **kwargs):
        assert kwargs.get("truncation") is False
        return {"input_ids":[[0]+[ord(c) for c in text]+[1] for text in texts]}


class MockEncoder:
    def __init__(self, config, device):
        self.config=config
        self.device=device

    def encode(self, texts):
        if len(texts)>self.config.get("test_oom_at",100000):
            raise OutOfMemoryError("Mock CUDA allocator")
        if any("RAISE_FAILURE" in text for text in texts):
            raise RuntimeError("Mock encoder failure")
        result=[]
        for text in texts:
            seed=int.from_bytes(hashlib.sha256(text.encode()).digest()[:8],"little")
            vector=np.random.default_rng(seed).normal(size=self.config["dimension"]).astype(np.float32)
            vector/=np.linalg.norm(vector)
            result.append(vector)
        return np.stack(result)

    def recover_oom(self):
        pass

    def telemetry(self):
        return dict(device=self.device,gpu_name="test-only mock",peak_allocated_bytes=None,peak_reserved_bytes=None)


def fixture_package(root, document_rows=9):
    from embedding_io import atomic_json, fingerprint, id_digest, line_bytes, rows, sha
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    config=dict(model="mock",model_revision="a"*40,tokenizer_revision="a"*40,dimension=8,normalize=True,
                storage_dtype="float32",inference_dtype="float16",document_input_field="text",document_prompt="",
                query_prompt_name="query",query_prompt="Instruction\nQuery:",pooling="last_token",padding_side="left",
                attention_backend="sdpa",max_sequence_length=32768,allow_truncation=False,seed=42,test_oom_at=4)
    execution=dict(initial_batch_size=8,minimum_batch_size=1,shard_size=4,num_gpus=2,auto_reduce_batch_size=True,
                   max_runtime_minutes=600,shutdown_buffer_minutes=30)
    jobs=[]
    for i,(name,kind,count) in enumerate([(f"fixed_{n}","document",document_rows) for n in range(5)]+
                                        [("dev","query",3),("test","query",4),("dev_variants","query",3),("test_variants","query",4)]):
        field="chunk_id" if kind=="document" else "variant_id" if name.endswith("variants") else "question_id"
        file=root/"inputs"/(name+".jsonl")
        file.parent.mkdir(exist_ok=True)
        with file.open("wb") as f:
            for n in range(count):
                value={field:f"{name}_{n}", "text":f"Tiếng Việt 🙂 sample {n}."}
                if kind=="query":
                    value.update(language="vi",split=name.split("_")[0])
                    if field=="variant_id":
                        value["original_question_id"]=f"{name.split('_')[0]}_{n}"
                f.write(line_bytes(value))
        jobs.append(dict(name=name,experiment_id=f"CH0{i+1}" if kind=="document" else None,kind=kind,id_field=field,
                         row_count=count,input_path=file.relative_to(root).as_posix(),input_sha256=sha(file),
                         source_sha256=sha(file),row_ids_sha256=id_digest(rows(file),field)))
    for name in ("embedding_io.py","embed_dataset.py","embed_all_datasets.py","embed_queries.py",
                 "prepare_embedding_package.py","import_embedding_artifacts.py"):
        target=root/"scripts"/name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(Path(__file__).with_name(name),target)
    (root/"requirements-embedding.txt").write_text("",encoding="utf8")
    manifest=dict(schema_version="embedding_package_v1",embedding_config=config,config_fingerprint=fingerprint(config),
                  execution=execution,jobs=jobs,files_sha256={p.relative_to(root).as_posix():sha(p) for p in root.rglob("*") if p.is_file()})
    atomic_json(root/"package_manifest.json",manifest)
    return manifest
