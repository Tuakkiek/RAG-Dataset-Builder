"""No network or research artifacts: in-memory retrieval for auth/history tests."""
from unittest.mock import patch
from contextlib import ExitStack, contextmanager
from backend.ch05_runtime import runtime as rag_engine
from backend.retrieval_service import RetrievalHit, RetrievalResult
from backend.llm_provider import LLMOutput

ITEM = dict(chunkId="fixture-C1", documentTitle="Tài liệu thử", pageNumber=1,
            similarityScore=1.0, content="Bằng chứng thử nghiệm", parentContent="Bằng chứng thử nghiệm",
            documentId="fixture", sourcePath="", sectionPath=[], imageRefs=[], inChroma=False,
            rank=1, tokenCount=3, parentId="fixture-P1", pageStart=1, pageEnd=1, hasTable=False, hasEquation=False)

async def synthesize(*args, **kwargs):
    return "Câu trả lời thử nghiệm [1]"

async def stream(*args, **kwargs):
    yield "Câu trả lời "
    yield "thử nghiệm [1]"
    yield LLMOutput("Câu trả lời thử nghiệm [1]")

async def noop():
    pass

async def retrieve(*args, **kwargs):
    hit = RetrievalHit(1, 0, "fixture-C1", "fixture", "Tài liệu thử", "Bằng chứng thử nghiệm",
                       1., 3, 0, 0, [], [])
    return RetrievalResult([hit], [], {"total_ms":0,"embedding_ms":0,"faiss_ms":0,"sqlite_ms":0},
                           10, "ALL", "fixture-v1")

@contextmanager
def fixture_rag():
    with ExitStack() as stack:
        stack.enter_context(patch.multiple(rag_engine, ready=True, service=None, provider=None,
                            compatibility="mock_only", error_code=None))
        for name, value in {
            "initialize":noop, "close":noop, "retrieve":retrieve,
            "synthesize_answer":synthesize, "stream_synthesize_answer":stream,
        }.items():
            stack.enter_context(patch.object(rag_engine, name, value))
        yield
