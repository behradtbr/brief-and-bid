import asyncio
from collections import defaultdict, deque
import hashlib
import hmac
import json
import logging
import os
import re
from pathlib import Path
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings
from .db import Database, fingerprint
from .model import LocalModel, ModelError
from .retrieval import retrieve
from .quality import proposal_issues
from .schemas import Analysis, Customization, JobInput, Login, Outcome, PatternInput, ProposalText

STATIC = Path(__file__).parent / 'static'
PROMPTS = Path(__file__).parent / 'prompts'
logger = logging.getLogger('acquisition')

def create_app(settings=None, model=None):
    settings = settings or Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(settings.data_dir, 0o700)
    key_path = settings.data_dir / 'access-key'
    if not settings.access_key:
        try:
            # Exclusive creation prevents competing starts from issuing different keys.
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as f:
                f.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
        os.chmod(key_path, 0o600)
        settings.access_key = key_path.read_text().strip()
    if len(settings.access_key) < 16:
        raise RuntimeError('ACQ_ACCESS_KEY must contain at least 16 characters.')
    db = Database(settings.data_dir / 'acquisition.sqlite3')
    adapter = model or LocalModel(settings)
    gate = asyncio.Lock()
    login_attempts = defaultdict(deque)

    app = FastAPI(title='Brief & Bid', docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]', 'testserver'])
    app.state.db = db
    app.state.model = adapter
    app.state.settings = settings

    def signed_session():
        raw = f'{int(time.time())}.{secrets.token_hex(16)}'
        return raw + '.' + hmac.new(settings.access_key.encode(), raw.encode(), hashlib.sha256).hexdigest()

    def authenticated(request):
        cookie = request.cookies.get('acq_session', '')
        try:
            stamp, nonce, signature = cookie.split('.')
            age = time.time() - int(stamp)
            expected = hmac.new(settings.access_key.encode(), f'{stamp}.{nonce}'.encode(), hashlib.sha256).hexdigest()
            return 0 <= age < 43200 and hmac.compare_digest(signature, expected)
        except (ValueError, TypeError):
            return False

    @app.middleware('http')
    async def security(request, call_next):
        if not re.fullmatch(r'(localhost|127\.0\.0\.1|\[::1\]|testserver)(:[0-9]{1,5})?', request.headers.get('host', '')):
            return JSONResponse({'detail': 'Invalid host.'}, status_code=400)
        # Read a bounded stream, including chunked requests without Content-Length.
        if request.method in ('POST', 'PUT', 'PATCH'):
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 65536:
                    return JSONResponse({'detail': 'Request exceeds 64 KiB limit.'}, status_code=413)
                chunks.append(chunk)
            request._body = b''.join(chunks)
            origin = request.headers.get('origin')
            if origin and origin != str(request.base_url).rstrip('/'):
                return JSONResponse({'detail': 'Cross-origin request rejected.'}, status_code=403)
            if request.headers.get('content-type', '').split(';')[0] != 'application/json':
                return JSONResponse({'detail': 'Use application/json.'}, status_code=415)
        if request.scope['path'].startswith('/api/') and request.scope['path'] not in ('/api/login', '/api/session') and not authenticated(request):
            return JSONResponse({'detail': 'Unlock your workspace to continue.'}, status_code=401)
        response = await call_next(request)
        response.headers.update({'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            'Cache-Control': 'no-store', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()'})
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        errors = [{'field': '.'.join(map(str, e['loc'][1:])), 'message': e['msg']} for e in exc.errors()]
        return JSONResponse({'detail': 'Check the highlighted inputs.', 'errors': errors}, status_code=422)

    @app.exception_handler(ModelError)
    async def invalid_model(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=502)

    def job_or_404(job_id):
        row = db.one('SELECT * FROM jobs WHERE id=?', (job_id,))
        if not row:
            raise HTTPException(404, 'Job not found.')
        return row

    def proposal_or_404(proposal_id):
        row = db.one('SELECT * FROM proposals WHERE id=?', (proposal_id,))
        if not row:
            raise HTTPException(404, 'Proposal not found.')
        return row

    async def infer(prompt, context, schema, request):
        if gate.locked():
            raise HTTPException(429, 'Another generation is running. Wait for it to finish.')
        async with gate:
            task = asyncio.create_task(adapter.generate((PROMPTS / prompt).read_text(), context))
            try:
                while not task.done():
                    await asyncio.wait({task}, timeout=.2)
                    if await request.is_disconnected():
                        raise HTTPException(499, 'Generation cancelled.')
                data, metrics = await task
                metrics['prompt_file'] = prompt
                try:
                    result = schema.model_validate(data)
                except ValidationError as exc:
                    # Do not persist or echo potentially sensitive model output.
                    details = '; '.join(e['msg'] for e in exc.errors())
                    raise ModelError('Model output failed quality checks: ' + details + ' Retry generation.') from exc
                logger.info('generation trace=%s duration=%s', metrics.get('trace_id'), metrics.get('elapsed_seconds'))
                return result, metrics
            finally:
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

    @app.post('/api/login')
    def login(body: Login, request: Request):
        ip = request.client.host if request.client else 'local'
        attempts = login_attempts[ip]
        now = time.monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, 'Too many attempts. Wait one minute.')
        attempts.append(now)
        if not secrets.compare_digest(body.key.encode(), settings.access_key.encode()):
            raise HTTPException(401, 'Incorrect workspace key.')
        response = JSONResponse({'ok': True})
        response.set_cookie('acq_session', signed_session(), httponly=True, secure=settings.secure_cookie, samesite='strict', max_age=43200)
        return response

    @app.get('/api/session')
    def session(request: Request):
        return {'authenticated': authenticated(request)}

    @app.post('/api/logout')
    def logout():
        response = JSONResponse({'ok': True})
        response.delete_cookie('acq_session')
        return response

    @app.get('/api/health')
    async def health():
        return await adapter.health()

    @app.get('/api/jobs')
    def jobs():
        return db.all('SELECT id,title,platform,created_at FROM jobs ORDER BY id DESC LIMIT 200')

    @app.post('/api/jobs')
    def add_job(body: JobInput):
        digest = fingerprint(body.text)
        try:
            job_id = db.write('INSERT INTO jobs(title,text,platform,fingerprint) VALUES(?,?,?,?)', (body.title,body.text,body.platform,digest))
        except sqlite3.IntegrityError:
            return {'job': db.one('SELECT * FROM jobs WHERE fingerprint=?', (digest,)), 'duplicate': True}
        return {'job': job_or_404(job_id), 'duplicate': False}

    @app.get('/api/jobs/{job_id}')
    def get_job(job_id: int):
        job = job_or_404(job_id)
        job['proposals'] = db.all('SELECT * FROM proposals WHERE job_id=? ORDER BY id DESC', (job_id,))
        return job

    @app.post('/api/jobs/{job_id}/analyze')
    async def analyze(job_id: int, request: Request):
        job = job_or_404(job_id)
        analysis, metrics = await infer('analysis-v1.txt', {'title':job['title'], 'job_text':job['text']}, Analysis, request)
        normalized = ' '.join(job['text'].split()).casefold()
        if any(' '.join(q.split()).casefold() not in normalized for q in analysis.evidence):
            raise ModelError('Analysis contained evidence absent from the job. No analysis saved; retry.')
        db.write('UPDATE jobs SET analysis=? WHERE id=?', (json.dumps(analysis.model_dump()), job_id))
        return {'analysis': analysis.model_dump(), 'metrics': metrics}

    @app.post('/api/jobs/{job_id}/generate')
    async def generate(job_id: int, body: Customization, request: Request):
        job = job_or_404(job_id)
        if not job['analysis']:
            raise HTTPException(409, 'Analyze this job before generating a proposal.')
        patterns = retrieve(db, body.niche, body.service, job['text'])
        context = {'job_text':job['text'], 'analysis':job['analysis'], 'customization':body.model_dump(),
            'patterns':[{'id':p['id'],'name':p['name'],'template':p['template']} for p in patterns]}
        proposal, metrics = await infer('proposal-v2.txt', context, ProposalText, request)
        issues = proposal_issues(proposal, job['text'])
        if issues:
            context['validation_feedback'] = issues
            original_metrics = metrics
            proposal, metrics = await infer('proposal-v2.txt', context, ProposalText, request)
            metrics['repair_of'] = original_metrics
            if proposal_issues(proposal, job['text']):
                raise ModelError('Proposal still contains unsupported claims or lacks job specifics after one repair. No draft saved; retry.')
        provenance = {'model': settings.model_id, 'prompt': 'proposal-v2', 'pattern_ids': [p['id'] for p in patterns], 'metrics': metrics}
        proposal_id = db.write('INSERT INTO proposals(job_id,hook,solution,cta,settings,provenance) VALUES(?,?,?,?,?,?)',
            (job_id,proposal.hook,proposal.solution,proposal.cta,json.dumps(body.model_dump()),json.dumps(provenance)))
        return proposal_or_404(proposal_id)

    @app.post('/api/proposals/{proposal_id}/edit')
    def edit(proposal_id: int, body: ProposalText):
        parent = proposal_or_404(proposal_id)
        new_id = db.write('INSERT INTO proposals(job_id,hook,solution,cta,settings,provenance,parent_id) VALUES(?,?,?,?,?,?,?)',
            (parent['job_id'],body.hook,body.solution,body.cta,json.dumps(parent['settings']),json.dumps({'edited_from':proposal_id,'model':None}),proposal_id))
        return proposal_or_404(new_id)

    @app.patch('/api/proposals/{proposal_id}/outcome')
    def outcome(proposal_id: int, body: Outcome):
        current = proposal_or_404(proposal_id)
        if body.status == current['status']:
            return current
        next_status = {'draft': 'sent', 'sent': 'responded', 'responded': 'won'}
        if next_status.get(current['status']) != body.status:
            raise HTTPException(409, 'Record outcomes in order: draft → sent → responded → won.')
        with db.connect() as c:
            changed = c.execute('UPDATE proposals SET status=? WHERE id=? AND status=?', (body.status,proposal_id,current['status'])).rowcount
        if not changed:
            raise HTTPException(409, 'Outcome changed in another request. Reload the proposal.')
        return proposal_or_404(proposal_id)

    @app.get('/api/proposals')
    def proposals():
        return db.all('SELECT p.*,j.title,j.platform FROM proposals p JOIN jobs j ON j.id=p.job_id ORDER BY p.id DESC LIMIT 200')

    @app.get('/api/stats')
    def stats():
        row = db.one("SELECT sum(status='draft') AS drafts, count(*) AS total_proposals, sum(status!='draft') AS sent, sum(status IN ('responded','won')) AS responded, sum(status='won') AS won, count(DISTINCT CASE WHEN status!='draft' THEN job_id END) AS jobs_applied FROM proposals")
        row = {k: v or 0 for k,v in row.items()}
        row['jobs'] = db.one('SELECT count(*) AS n FROM jobs')['n']
        row['response_rate'] = round(100*row['responded']/row['sent'],1) if row['sent'] else None
        return row

    @app.get('/api/patterns')
    def patterns():
        return db.all('SELECT * FROM patterns ORDER BY id DESC')

    @app.post('/api/patterns')
    def save_pattern(body: PatternInput):
        if body.proposal_id:
            proposal = proposal_or_404(body.proposal_id)
            if proposal['status'] != 'won':
                raise HTTPException(409, 'Only won proposals can be linked as winning pattern evidence.')
        pattern_id = db.write('INSERT INTO patterns(name,niche,service,template,proposal_id) VALUES(?,?,?,?,?)',
            (body.name,body.niche,body.service,body.template,body.proposal_id))
        return db.one('SELECT * FROM patterns WHERE id=?', (pattern_id,))

    @app.delete('/api/patterns/{pattern_id}')
    def delete_pattern(pattern_id: int, request: Request):
        origin = request.headers.get('origin')
        if origin and origin != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Cross-origin request rejected.')
        if not db.one('SELECT id FROM patterns WHERE id=?', (pattern_id,)):
            raise HTTPException(404, 'Pattern not found.')
        db.write('DELETE FROM patterns WHERE id=?', (pattern_id,))
        return {'ok': True}

    @app.get('/')
    def index():
        return FileResponse(STATIC / 'index.html')

    app.mount('/static', StaticFiles(directory=STATIC), name='static')
    return app
