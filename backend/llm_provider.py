"""Single-model Gemini Standard Developer API adapter and explicit offline mock."""
import asyncio
from contextlib import aclosing
from dataclasses import dataclass, field
import time
import re
from urllib.parse import urlparse

import httpx
try:
    import httpx2
    NETWORK_ERRORS=(httpx.TransportError,httpx2.TransportError,TimeoutError,ConnectionError)
except ImportError:
    NETWORK_ERRORS=(httpx.TransportError,TimeoutError,ConnectionError)

from .context_builder import ContextBuilder
from .embedding_provider import CloudflareEmbeddingProvider, RetrievalError

MODEL="gemini-3.5-flash-lite"


class LLMError(RetrievalError):
    pass


@dataclass
class LLMOutput:
    text: str
    usage: dict = field(default_factory=dict)
    finish_reason: str = "STOP"
    latency_ms: float = 0
    model: str = "mock"
    attempts: int = 1


class MockLLMProvider:
    name="mock"
    model="mock"

    def __init__(self,builder=None):
        self.builder=builder

    def prepare(self,query,retrieved_items,conversation_history,persona):
        if self.builder is None:self.builder=ContextBuilder()
        return self.builder.build(query,retrieved_items,conversation_history,persona)

    async def answer(self,context):
        start=time.perf_counter()
        label="[MOCK — chưa gọi Gemini hoặc AI sinh câu trả lời]"
        if not context.evidence:
            text=label+" Không có đủ bằng chứng trong context."
        else:
            text=label+'\n'+ '\n'.join(f"[{e['source_id']}] {e['text'][:180]}" for e in context.evidence)
        if context.diagnostics['vision_missing']:
            text+='\nThiếu bằng chứng hình ảnh; chưa thể phân tích hình.'
        return LLMOutput(text,latency_ms=(time.perf_counter()-start)*1000,attempts=0)

    async def stream(self,context):
        output=await self.answer(context)
        for i in range(0,len(output.text),80):
            yield output.text[i:i+80]
            await asyncio.sleep(0)
        yield output

    async def close(self):
        pass


def enum_value(value):
    return getattr(value,'value',value)


def parse_response(response):
    feedback=getattr(response,'prompt_feedback',None)
    blocked=enum_value(getattr(feedback,'block_reason',None))
    if blocked not in (None,'BLOCK_REASON_UNSPECIFIED'):
        raise LLMError('LLM_BLOCKED','Gemini đã chặn yêu cầu này.',422)
    candidates=getattr(response,'candidates',None) or []
    if len(candidates)>1:
        raise LLMError('LLM_RESPONSE_INVALID','Phản hồi Gemini không đúng định dạng.',502)
    text=''; finish=None
    if candidates:
        candidate=candidates[0]
        finish=enum_value(getattr(candidate,'finish_reason',None))
        if finish=='FINISH_REASON_UNSPECIFIED':finish=None
        if finish and finish!='STOP':
            code='LLM_INCOMPLETE' if finish=='MAX_TOKENS' else 'LLM_BLOCKED'
            raise LLMError(code,'Gemini chưa hoàn tất hoặc đã chặn câu trả lời.',502 if code=='LLM_INCOMPLETE' else 422)
        content=getattr(candidate,'content',None)
        for part in getattr(content,'parts',None) or []:
            if getattr(part,'function_call',None):
                raise LLMError('LLM_RESPONSE_INVALID','Không hỗ trợ tool call trong pipeline này.',502)
            if getattr(part,'text',None) and not getattr(part,'thought',False):
                text+=part.text
    usage={}
    metadata=getattr(response,'usage_metadata',None)
    for key in ['prompt_token_count','candidates_token_count','total_token_count','thoughts_token_count','cached_content_token_count']:
        value=getattr(metadata,key,None)
        if type(value) is int and value>=0:usage[key]=value
    return text,finish,usage


class GeminiLLMProvider(MockLLMProvider):
    name="gemini"
    model=MODEL

    def __init__(self,api_key,model=MODEL,timeout=60,max_output_tokens=1024,max_retries=1,
                 free_tier_confirmed=False,builder=None,client=None,sleep=asyncio.sleep,
                 base_url="https://generativelanguage.googleapis.com",api_version="v1beta",
                 endpoint_verified=False,paid_use_approved=False):
        super().__init__(builder)
        if not api_key:
            raise LLMError('LLM_NOT_CONFIGURED','Chưa cấu hình Gemini API Key.')
        endpoint=urlparse(base_url)
        if not isinstance(model,str) or not re.fullmatch(r"(?:models/)?gemini-[A-Za-z0-9._-]{1,100}",model) or not 0<timeout<=120 or not 128<=max_output_tokens<=2048 or type(max_retries) is not int or not 0<=max_retries<=2:
            raise LLMError('LLM_CONFIG_INVALID','Cấu hình Gemini không hợp lệ.')
        if endpoint.scheme!="https" or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment or api_version not in {"v1","v1beta"}:
            raise LLMError('LLM_CONFIG_INVALID','Endpoint Gemini không hợp lệ.')
        if base_url.rstrip('/')!="https://generativelanguage.googleapis.com" and not endpoint_verified:
            raise LLMError('LLM_ENDPOINT_UNVERIFIED','Endpoint Gemini tùy chỉnh chưa được xác minh.')
        if not free_tier_confirmed and not paid_use_approved:
            raise LLMError('LLM_FREE_TIER_UNCONFIRMED','Chưa xác nhận project Gemini đang dùng Free Tier.')
        self.model=model
        self.timeout,self.max_output_tokens,self.max_retries=timeout,max_output_tokens,max_retries
        self.sleep=sleep
        self._owned=client is None
        if client is None:
            from google import genai
            from google.genai import types
            # Explicit Developer API, never ambient Vertex/Enterprise or GOOGLE_API_KEY.
            owner=genai.Client(api_key=api_key,enterprise=False,vertexai=False,
                http_options=types.HttpOptions(base_url=base_url,api_version=api_version,timeout=int(timeout*1000),
                    retry_options=types.HttpRetryOptions(attempts=1),
                    async_client_args={'trust_env':False,'follow_redirects':False}))
            self.client=owner.aio
            self._owner=owner
        else:
            self.client=client

    def arguments(self,context):
        from google.genai import types
        parts=[types.Part.from_text(text=context.prompt())]
        for image in context.vision:
            # Ordered image labels already appear in the budgeted JSON prompt.
            parts.append(types.Part.from_bytes(data=image.data,mime_type=image.mime_type))
        # Sampling parameters are deprecated on this model; omit temperature/top_p/top_k.
        return dict(model=self.model,contents=[types.Content(role='user',parts=parts)],
            config=types.GenerateContentConfig(system_instruction=context.system_instruction,
                max_output_tokens=self.max_output_tokens,tools=[],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))

    def classify(self,error):
        code=getattr(error,'code',None)
        if code in (401,403):return LLMError('LLM_AUTH_FAILED','Gemini từ chối quyền truy cập.'),False
        if code==429:return LLMError('LLM_QUOTA_EXCEEDED','Gemini đã giới hạn hoặc hết quota Free Tier.',429),True
        if code in (500,502,503,504) or isinstance(error,NETWORK_ERRORS):
            return LLMError('LLM_UNAVAILABLE','Gemini tạm thời không kết nối được.'),True
        return LLMError('LLM_REQUEST_FAILED','Không thể hoàn tất yêu cầu Gemini.',502),False

    async def retry(self,error,attempt):
        safe,retryable=self.classify(error)
        response=getattr(error,'response',None)
        headers=getattr(response,'headers',{}) or {}
        delay=CloudflareEmbeddingProvider.retry_after(headers.get('Retry-After'))
        body=getattr(error,'response_json',{})
        details=body.get('error',body).get('details',[]) if isinstance(body,dict) and isinstance(body.get('error',body),dict) else []
        for detail in details if isinstance(details,list) else []:
            if not isinstance(detail,dict):continue
            kind=str(detail.get('@type',''))
            if kind.endswith('QuotaFailure'):retryable=False
            if kind.endswith('RetryInfo') and delay is None:
                value=detail.get('retryDelay','')
                if isinstance(value,str) and value.endswith('s'):
                    delay=CloudflareEmbeddingProvider.retry_after(value[:-1])
        if attempt>=self.max_retries or not retryable or (delay is not None and delay>30):
            raise safe from None
        await self.sleep(delay if delay is not None else 2**attempt)

    async def answer(self,context):
        start=time.perf_counter()
        for attempt in range(self.max_retries+1):
            try:
                async with asyncio.timeout(self.timeout):
                    response=await self.client.models.generate_content(**self.arguments(context))
                text,finish,usage=parse_response(response)
                if finish!='STOP' or not text.strip():
                    raise LLMError('LLM_EMPTY_RESPONSE','Gemini không trả câu trả lời hoàn chỉnh.',502)
                return LLMOutput(text,usage,finish,(time.perf_counter()-start)*1000,self.model,attempt+1)
            except LLMError:
                raise
            except Exception as error:
                await self.retry(error,attempt)

    async def stream(self,context):
        start=time.perf_counter()
        for attempt in range(self.max_retries+1):
            emitted=False; text=''; finish=None; usage={}
            try:
                async with asyncio.timeout(self.timeout):
                    stream=await self.client.models.generate_content_stream(**self.arguments(context))
                    async with aclosing(stream):
                        async for response in stream:
                            delta,reason,reported_usage=parse_response(response)
                            if reason:finish=reason
                            if reported_usage:usage=reported_usage  # cumulative, never sum chunks
                            if delta:
                                emitted=True; text+=delta
                                yield delta
                if finish!='STOP' or not text.strip():
                    raise LLMError('LLM_STREAM_INCOMPLETE','Luồng Gemini chưa hoàn tất; chưa lưu câu trả lời.',502)
                yield LLMOutput(text,usage,finish,(time.perf_counter()-start)*1000,self.model,attempt+1)
                return
            except LLMError:
                raise
            except Exception as error:
                if emitted:
                    safe,_=self.classify(error)
                    raise LLMError('LLM_STREAM_INTERRUPTED',safe.message+' Luồng đã ngắt; chưa lưu câu trả lời.',safe.status) from None
                await self.retry(error,attempt)

    async def close(self):
        if self._owned:
            await self.client.aclose()
            self._owner.close()
