"""One owner-scoped CH05/context/LLM pipeline for JSON and SSE."""
import asyncio
from contextlib import aclosing
import json
import logging
import time

from . import history, research, config
from .ch05_runtime import runtime
from .citations import CitationFilter
from .embedding_provider import RetrievalError
from .llm_provider import LLMError, LLMOutput
from .retrieval_service import CH05RetrievalService
from .routers.auth import api_error

logger=logging.getLogger("pilot.chat")


def record(request,result,status,code=None):
    # IDs, timings and usage only. Never log question, answer, binary, key or token.
    fields=dict(request_id=request.state.request_id)
    if result:fields.update(result["retrievalMeta"])
    fields.update(status=status,error_code=code)
    logger.info(json.dumps(fields,ensure_ascii=True))


async def release(request,status,result,code):
    lease=getattr(request.state,'research_lease',None)
    if not lease:return
    try:await asyncio.shield(asyncio.to_thread(research.finish,lease,status,result,code))
    except Exception:
        # A database outage retains the reservation. Expired leases are reconciled on next admission.
        logger.error('RESEARCH_FINALIZE_PENDING request_id=%s',request.state.request_id)


async def begin(payload,user,request):
    from .production import serving
    serving(runtime)
    CH05RetrievalService.validate_request(payload.message,payload.topK,payload.knowledgeScope)
    if not runtime.ready:
        raise RetrievalError(runtime.error_code or "RETRIEVAL_UNAVAILABLE","Dịch vụ CH05 chưa sẵn sàng.")
    # Existing owner check precedes retrieval, context, image reads and AI.
    cid,prior=await asyncio.to_thread(history.prepare,user["id"],payload.conversationId,payload.message,request)
    request.state.chat_started=time.perf_counter()
    request.state.research_lease=await asyncio.to_thread(research.reserve,user["id"],cid,request.state.request_id,research.identity(runtime))
    return cid,prior


async def prepare(payload,cid,prior,request):
    retrieval=await runtime.retrieve(payload.message,payload.topK,payload.knowledgeScope)
    start=time.perf_counter()
    context=await asyncio.to_thread(runtime.llm.prepare,payload.message,retrieval.results,prior,payload.persona)
    context_ms=(time.perf_counter()-start)*1000
    images=[]
    for image in retrieval.images:
        hit=next(h for h in retrieval.results if any(i['image_id']==image['image_id'] for i in h.images))
        images.append(dict(id=image['image_id'],imageId=image['image_id'],documentId=image['doc_id'],
            documentTitle=image['document_title'],pageNumber=image['page_number'],caption=image['caption'],kind=image['kind'],
            url=f"/api/v1/images/{image['image_id']}/content",chunkId=hit.chunk_id,similarityScore=hit.score))
    result=dict(requestId=request.state.request_id,conversationId=cid,citations=context.citations,
        relatedImages=images,suggestedFollowUps=[],retrievalMeta=dict(mode="CH05",method="dense_cosine",
        datasetVersion=retrieval.dataset_version,embeddingProvider=runtime.provider.name if runtime.provider else "mock",
        scoreType=retrieval.score_type,topK=retrieval.top_k,knowledgeScope=retrieval.scope,
        timings=dict(retrieval.timings,context_ms=context_ms),executionTimeMs=retrieval.timings['total_ms'],
        textVectorCount=runtime.service.bundle.index.ntotal if runtime.service else 0,
        answerProvider=runtime.llm.name,llmModel=runtime.llm.model,mockAnswer=runtime.llm.name=="mock",
        compatibility=runtime.compatibility,context=context.diagnostics,usage={},status="generating",chromaTextCount=0))
    serving=research.identity(runtime)
    result['retrievalMeta'].update(embeddingModel=serving['embedding_model'],embeddingDimension=serving['embedding_dimension'],
        embeddingUsage=retrieval.embedding_usage,embeddingAttempts=retrieval.embedding_attempts,
        embeddingUpstream=getattr(runtime.provider,'upstream',None),faissArtifactVersion=serving['faiss_artifact_version'],
        faissSha256=serving['faiss_sha256'],isMock=serving['is_mock'],
        rankedChunks=[dict(chunkId=h.chunk_id,rank=h.rank,score=h.score) for h in retrieval.results])
    return retrieval.results,context,result


def finalize(output,result,filter):
    if isinstance(output,str):output=LLMOutput(output)  # Existing unit-test facade.
    if output.finish_reason!='STOP' or not output.text.strip():
        raise LLMError('LLM_INCOMPLETE','Chưa nhận được câu trả lời hoàn chỉnh.',502)
    result['retrievalMeta'].update(usage=output.usage,finishReason=output.finish_reason,
        invalidCitationCount=len(filter.invalid),usedCitationIds=sorted(filter.used),status='complete')
    result['retrievalMeta']['timings']['llm_ms']=output.latency_ms
    result['retrievalMeta']['llmAttempts']=output.attempts
    for citation in result['citations']:citation['referenced']=citation['id'] in filter.used


async def persist(payload,user,request,cid,answer,result):
    result['retrievalMeta']['requestTotalMs']=(time.perf_counter()-request.state.chat_started)*1000
    def on_saved(conn,ids):
        research.finish_on_connection(conn,request.state.research_lease,'complete',result,message_ids=ids)
    result.update(await asyncio.to_thread(history.save_exchange,user['id'],cid,payload.message,answer,result,
        payload.knowledgeScope,payload.persona,request,on_saved))
    result['retrievalMeta']['requestTotalMs']=(time.perf_counter()-request.state.chat_started)*1000
    try:await asyncio.to_thread(research.completion_timing,request.state.research_lease,result)
    except Exception:logger.error('RESEARCH_TIMING_PENDING request_id=%s',request.state.request_id)
    record(request,result,'complete')


async def _complete(payload,user,request):
    result=None
    terminal='failed';code='CHAT_COMPLETION_FAILED'
    try:
        cid,prior=await begin(payload,user,request)
        items,context,result=await prepare(payload,cid,prior,request)
        async with asyncio.timeout(config.CHAT_REQUEST_TIMEOUT_SECONDS):
            output=await runtime.synthesize_answer(query=payload.message,retrieved_items=items,
                conversation_history=prior,persona=payload.persona,context=context)
        if isinstance(output,str):output=LLMOutput(output)
        filter=CitationFilter(c['id'] for c in context.citations)
        answer=filter.feed(output.text,final=True)
        finalize(output,result,filter)
        await persist(payload,user,request,cid,answer,result)
        terminal='complete';code=None
        return dict(result,answer=answer)
    except asyncio.CancelledError:
        timer=getattr(request.state,'chat_timer',None)
        terminal='failed' if timer and timer.expired() else 'cancelled'
        code='CHAT_TIMEOUT' if terminal=='failed' else None
        raise
    except RetrievalError as error:
        code=error.code
        record(request,result,'failed',error.code)
        raise api_error(error.status,error.code,error.message,request) from None
    except Exception as error:
        # Keep existing HTTP auth/ownership errors unchanged.
        from fastapi import HTTPException
        if isinstance(error,HTTPException):raise
        record(request,result,'failed','CHAT_COMPLETION_FAILED')
        raise api_error(503,'CHAT_COMPLETION_FAILED','Không thể hoàn tất hoặc lưu câu trả lời.',request) from None
    finally:
        await release(request,terminal,result,code)


async def complete(payload,user,request):
    try:
        timer=asyncio.timeout(config.CHAT_REQUEST_TIMEOUT_SECONDS);request.state.chat_timer=timer
        async with timer:
            return await _complete(payload,user,request)
    except TimeoutError:
        raise api_error(504,'CHAT_TIMEOUT','Câu hỏi xử lý quá lâu. Vui lòng thử lại sau.',request) from None


async def stream(payload,user,request):
    try:
        cid,prior=await begin(payload,user,request)
    except RetrievalError as error:
        record(request,None,'failed',error.code)
        raise api_error(error.status,error.code,error.message,request) from None

    async def events():
        result=None
        terminal='cancelled';code=None
        try:
            yield 'status',{'text':'Đang truy xuất bằng chứng CH05...'}
            items,context,result=await prepare(payload,cid,prior,request)
            if await request.is_disconnected():
                record(request,result,'cancelled'); return
            yield 'meta',result
            yield 'status',{'text':'Đang trả lời (MOCK)...' if runtime.llm.name=='mock' else 'Gemini đang trả lời...'}
            filter=CitationFilter(c['id'] for c in context.citations)
            answer=''; raw=''; output=None
            async with asyncio.timeout(config.CHAT_REQUEST_TIMEOUT_SECONDS), aclosing(runtime.stream_synthesize_answer(query=payload.message,retrieved_items=items,
                conversation_history=prior,persona=payload.persona,context=context)) as chunks:
                async for chunk in chunks:
                    if await request.is_disconnected():
                        record(request,result,'cancelled'); return
                    if isinstance(chunk,LLMOutput):
                        if output is not None:raise LLMError('LLM_STREAM_INVALID','Luồng trả lời không hợp lệ.',502)
                        output=chunk
                    else:
                        if output is not None or not isinstance(chunk,str):
                            raise LLMError('LLM_STREAM_INVALID','Luồng trả lời không hợp lệ.',502)
                        raw+=chunk
                        if len(raw)>100000:raise LLMError('LLM_OUTPUT_LIMIT','Câu trả lời vượt giới hạn.',502)
                        safe=filter.feed(chunk)
                        answer+=safe
                        if safe:yield 'delta',{'text':safe}
            if output is None or output.text!=raw:
                raise LLMError('LLM_STREAM_INCOMPLETE','Luồng trả lời chưa hoàn tất; chưa lưu lịch sử.',502)
            tail=filter.feed('',final=True); answer+=tail
            if tail:yield 'delta',{'text':tail}
            finalize(output,result,filter)
            if await request.is_disconnected():
                record(request,result,'cancelled'); return
            await persist(payload,user,request,cid,answer,result)
            terminal='complete'
            yield 'meta',result  # Final usage/citation status; same contract as initial meta.
            yield 'done',dict(conversationId=cid,userMessageId=result['userMessageId'],assistantMessageId=result['assistantMessageId'])
        except asyncio.CancelledError:
            timer=getattr(request.state,'chat_timer',None)
            if timer and timer.expired():
                terminal='failed';code='CHAT_TIMEOUT'
            record(request,result,'cancelled')
            raise
        except RetrievalError as error:
            terminal='failed';code=error.code
            record(request,result,'failed',error.code)
            yield 'error',{'code':error.code,'status':error.status,'message':error.message}
        except Exception:
            terminal='failed';code='CHAT_COMPLETION_FAILED'
            record(request,result,'failed','CHAT_COMPLETION_FAILED')
            yield 'error',{'code':'CHAT_COMPLETION_FAILED','status':503,'message':'Không thể hoàn tất hoặc lưu câu trả lời. Vui lòng tải lại lịch sử và thử lại.'}
        finally:
            await release(request,terminal,result,code)
    async def timed_events():
        try:
            remaining=max(.001,config.CHAT_REQUEST_TIMEOUT_SECONDS-(time.perf_counter()-request.state.chat_started))
            timer=asyncio.timeout(remaining);request.state.chat_timer=timer
            async with timer,aclosing(events()) as source:
                async for event in source:yield event
        except TimeoutError:
            yield 'error',{'code':'CHAT_TIMEOUT','status':504,'message':'Câu hỏi xử lý quá lâu. Vui lòng thử lại sau.'}
    return timed_events()
