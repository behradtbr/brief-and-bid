"""Single-user local NF4 fallback for the designated cached Qwen; vLLM-compatible API.

Run in an environment with torch/transformers/accelerate/bitsandbytes installed.
No downloads: MODEL_PATH must point to an existing local snapshot.
"""
import asyncio
import json
import os
from pathlib import Path
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

MODEL_ID = 'Qwen/Qwen3.6-27B'
state = {}
lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    import torch
    from transformers import AutoModelForImageTextToText, AutoTokenizer, BitsAndBytesConfig
    path = os.environ.get('MODEL_PATH', '')
    if not path or not Path(path, 'config.json').is_file():
        raise RuntimeError('Set MODEL_PATH to the existing Qwen/Qwen3.6-27B local snapshot.')
    print('Loading designated Qwen as NF4 from local artifacts', flush=True)
    start = time.perf_counter()
    state['tokenizer'] = AutoTokenizer.from_pretrained(path, local_files_only=True)
    state['model'] = AutoModelForImageTextToText.from_pretrained(
        path, local_files_only=True, device_map={'': 0}, dtype=torch.bfloat16,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16),
        attn_implementation='sdpa')
    state['load_seconds'] = round(time.perf_counter()-start, 3)
    print('Model ready', state['load_seconds'], flush=True)
    yield


app = FastAPI(lifespan=lifespan)


class Completion(BaseModel):
    model: str
    messages: list[dict[str, str]]
    stream: bool = True
    max_tokens: int = Field(default=1800, ge=1, le=5500)
    temperature: float = Field(default=.4, ge=0, le=1)


@app.get('/v1/models')
def models():
    return {'data': [{'id': MODEL_ID}], 'engine': 'transformers-nf4-local',
            'load_seconds': state.get('load_seconds')}


@app.post('/v1/chat/completions')
async def completion(body: Completion, request: Request):
    from transformers import TextIteratorStreamer, StoppingCriteria, StoppingCriteriaList
    if body.model != MODEL_ID:
        raise HTTPException(404, 'Only the designated Qwen model is loaded.')
    if not body.stream:
        raise HTTPException(400, 'Use stream=true.')
    if not lock.acquire(blocking=False):
        raise HTTPException(429, 'The local model is busy.')
    try:
        tokenizer, model = state['tokenizer'], state['model']
        prompt = tokenizer.apply_chat_template(body.messages, tokenize=False,
                    add_generation_prompt=True, enable_thinking=False)
        inputs = tokenizer(prompt, return_tensors='pt').to(model.device)
        if inputs.input_ids.shape[-1] + body.max_tokens > 8192:
            raise HTTPException(413, 'Prompt plus output exceeds local 8192-token limit.')
    except BaseException:
        lock.release()
        raise
    stop = threading.Event()
    start = time.perf_counter()

    class Stop(StoppingCriteria):
        def __call__(self, *args, **kwargs):
            token_times.append(time.perf_counter())
            return stop.is_set() or time.perf_counter() - start > 300

    streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=310)
    failure, token_times, metrics = [], [], {}

    def generate():
        try:
            import torch
            with torch.inference_mode():
                torch.cuda.reset_peak_memory_stats()
                outputs = model.generate(**inputs, streamer=streamer, max_new_tokens=body.max_tokens,
                    do_sample=body.temperature > 0, temperature=max(.01, body.temperature),
                    stopping_criteria=StoppingCriteriaList([Stop()]))
                count = int(outputs.shape[-1]-inputs.input_ids.shape[-1])
                metrics.update(prompt_tokens=int(inputs.input_ids.shape[-1]), completion_tokens=count,
                    token_ttft_seconds=round(token_times[0]-start,4) if token_times else None,
                    tpot_seconds=round((token_times[-1]-token_times[0])/(len(token_times)-1),4) if len(token_times)>1 else None,
                    generation_seconds=round(time.perf_counter()-start,4),
                    peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                    finish_reason='length' if count >= body.max_tokens else 'stop')
        except Exception as exc:
            failure.append(type(exc).__name__)
            streamer.end()
        finally:
            lock.release()

    thread = threading.Thread(target=generate, daemon=True)
    thread.start()
    completion_id = str(uuid.uuid4())

    async def events():
        try:
            sentinel = object()
            def get_next():
                return next(streamer, sentinel)
            while True:
                chunk = await asyncio.to_thread(get_next)
                if chunk is sentinel:
                    break
                packet = {'id': completion_id, 'model': MODEL_ID,
                          'choices': [{'delta': {'content': chunk}}]}
                yield 'data: ' + json.dumps(packet) + '\n\n'
            await asyncio.to_thread(thread.join, 2)
            if metrics:
                yield 'data: ' + json.dumps({'choices':[{'delta':{},'finish_reason':metrics['finish_reason']}], 'usage':{'prompt_tokens':metrics['prompt_tokens'],'completion_tokens':metrics['completion_tokens']},'local_performance':metrics}) + '\n\n'
            if failure:
                yield 'data: ' + json.dumps({'error': failure[0]}) + '\n\n'
            yield 'data: [DONE]\n\n'
        finally:
            stop.set()
    return StreamingResponse(events(), media_type='text/event-stream')


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('MODEL_PORT', '8120')))
