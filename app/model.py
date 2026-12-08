import asyncio
import json
import time
import uuid
import httpx

class ModelError(Exception):
    pass

class LocalModel:
    def __init__(self, settings):
        self.settings = settings

    def headers(self):
        return {'Authorization': 'Bearer ' + self.settings.model_api_key} if self.settings.model_api_key else {}

    async def health(self):
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as c:
                r = await c.get(self.settings.model_base_url.rstrip('/') + '/models', headers=self.headers())
                r.raise_for_status()
                data = r.json()
                ids = [m['id'] for m in data.get('data', [])]
                return {'available': self.settings.model_id in ids, 'model': self.settings.model_id, 'engine': data.get('engine', 'OpenAI-compatible'), 'reported_models': ids}
        except (httpx.HTTPError, ValueError, KeyError):
            return {'available': False, 'model': self.settings.model_id, 'engine': 'unavailable'}

    async def generate(self, system, context):
        payload = {'model': self.settings.model_id, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': json.dumps(context, ensure_ascii=False)}], 'temperature': .25, 'max_tokens': 1100, 'stream': True}
        trace_id = str(uuid.uuid4())
        for attempt in range(2):
            try:
                # Total wall-clock bound also covers an endpoint that drips indefinitely.
                async with asyncio.timeout(self.settings.model_timeout):
                    return await self._stream(payload, trace_id, attempt)
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 502, 503) and attempt == 0:
                    await asyncio.sleep(.5)
                    continue
                raise ModelError('Local generation is busy or unavailable. Retry shortly.') from e
            except (httpx.HTTPError, TimeoutError) as e:
                raise ModelError('Local generation timed out or could not connect. Check the model service and retry.') from e
        raise ModelError('Local generation unavailable.')

    async def _stream(self, payload, trace_id, attempt):
        start = time.perf_counter()
        event_times, chunks, usage, performance = [], [], {}, {}
        finish, done = None, False
        async with httpx.AsyncClient(timeout=self.settings.model_timeout, trust_env=False) as c:
            async with c.stream('POST', self.settings.model_base_url.rstrip('/') + '/chat/completions', json=payload, headers=self.headers()) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith('data:'):
                        continue
                    value = line[5:].strip()
                    if value == '[DONE]':
                        done = True
                        break
                    try:
                        data = json.loads(value)
                    except ValueError as e:
                        raise ModelError('Model returned a malformed stream.') from e
                    if 'error' in data:
                        raise ModelError('Model reported a generation failure.')
                    if data.get('model') and data['model'] != self.settings.model_id:
                        raise ModelError('Model identity mismatch.')
                    for choice in data.get('choices', []):
                        content = choice.get('delta', {}).get('content')
                        if content:
                            if not isinstance(content, str):
                                raise ModelError('Model returned non-text content.')
                            chunks.append(content)
                            event_times.append(time.perf_counter() - start)
                            if sum(map(len, chunks)) > 24000:
                                raise ModelError('Model output exceeded size limit.')
                        finish = choice.get('finish_reason') or finish
                    usage = data.get('usage') or usage
                    performance = data.get('local_performance') or performance
        if not done or finish not in ('stop',):
            raise ModelError('Model output was interrupted or truncated. Retry with a shorter job brief.')
        text = ''.join(chunks).strip()
        if text.startswith('```'):
            text = text.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
        try:
            result = json.loads(text)
            if not isinstance(result, dict):
                raise ValueError('Expected object')
        except ValueError as e:
            raise ModelError('Model returned invalid JSON. No draft was saved; retry generation.') from e
        duration = time.perf_counter() - start
        return result, {'trace_id': trace_id, 'model': self.settings.model_id, 'attempts': attempt + 1,
            'elapsed_seconds': round(duration, 4), 'stream_ttft_seconds': round(event_times[0], 4) if event_times else None,
            'stream_event_intervals_seconds': [round(b-a, 4) for a,b in zip(event_times,event_times[1:])],
            'usage': usage, 'server_performance': performance}
