import asyncio
import json
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.config import Settings
from app.main import create_app
from app.model import LocalModel, ModelError
from app.retrieval import retrieve
from app.schemas import ProposalText, PatternInput

JOB = {'title':'Shopify performance audit','text':'Our Shopify store is slow on mobile. Audit images and scripts, improve product page speed, and deliver a performance report. Fixed budget USD 800.', 'platform':'Upwork'}
ANALYSIS = {'core_problem':'Shopify mobile pages load too slowly.', 'client_intent':'Improve mobile shopping and diagnose performance.', 'key_requirements':['Audit images and scripts','Deliver a performance report'], 'budget_signals':['Fixed budget USD 800'], 'category':'Web performance', 'evidence':['Shopify store is slow on mobile']}
PROPOSAL = {'hook':'Slow Shopify product pages can interrupt a mobile shopping session before a customer reaches checkout.', 'solution':'I would audit image sizes and theme scripts first, prioritize the biggest loading bottlenecks, and document each change in a before and after performance report so you can see which improvements matter.', 'cta':'Which mobile product page is causing the most trouble?'}
CUSTOM = {'tone':'direct','niche':'E-commerce','service':'Web development'}
PATTERN = {'name':'Performance-first audit','niche':'E-commerce','service':'Web development','template':'Name {problem}, audit images and scripts, explain {outcome}, then ask {question}.','confirmed_winner':True}

class FakeModel:
    def __init__(self): self.calls=[]; self.failure=None
    async def health(self): return {'available':True,'model':'test-fixture','engine':'fixture'}
    async def generate(self,prompt,context):
        self.calls.append((prompt,context))
        if self.failure: raise ModelError(self.failure)
        return (dict(ANALYSIS) if 'core_problem (string)' in prompt else dict(PROPOSAL)), {'trace_id':'fixture','elapsed_seconds':.01}

@pytest.fixture
def setup(tmp_path):
    settings=Settings(data_dir=tmp_path,access_key='test-workspace-key-32-characters')
    model=FakeModel(); app=create_app(settings,model)
    with TestClient(app) as client:
        client.post('/api/login',json={'key':settings.access_key})
        yield client,app,model,settings

def create_analyze(client):
    j=client.post('/api/jobs',json=JOB).json()['job']
    result=client.post(f"/api/jobs/{j['id']}/analyze",json={})
    assert result.status_code==200,result.text
    return j['id']

def generate(client,job_id):
    r=client.post(f'/api/jobs/{job_id}/generate',json=CUSTOM)
    assert r.status_code==200,r.text
    return r.json()

def test_full_workflow_and_restart(setup):
    c,app,model,settings=setup
    job_id=create_analyze(c); p=generate(c,job_id)
    assert p['settings']==CUSTOM
    assert model.calls[-1][1]['customization']==CUSTOM
    revision=dict(PROPOSAL,cta='Which product page should we review first?')
    edited=c.post(f"/api/proposals/{p['id']}/edit",json=revision).json()
    assert edited['parent_id']==p['id'] and edited['status']=='draft'
    for status in ['sent','responded','won']:
        r=c.patch(f"/api/proposals/{edited['id']}/outcome",json={'status':status})
        assert r.status_code==200
    assert c.post('/api/patterns',json=dict(PATTERN,proposal_id=edited['id'])).status_code==200
    p2=generate(c,job_id)
    assert p2['provenance']['pattern_ids']==[1]
    assert model.calls[-1][1]['patterns'][0]['template']==PATTERN['template']
    stats=c.get('/api/stats').json()
    assert stats['jobs_applied']==1 and stats['sent']==1 and stats['response_rate']==100
    restarted=TestClient(create_app(settings,model));restarted.post('/api/login',json={'key':settings.access_key})
    assert len(restarted.get(f'/api/jobs/{job_id}').json()['proposals'])==3


def test_auth_and_security(setup):
    c,app,_,_=setup
    c.cookies.clear()
    assert c.get('/api/jobs').status_code==401
    assert c.post('/api/login',json={'key':'bad'}).status_code==401
    assert c.post('/api/login',json={'key':'bad'},headers={'Origin':'https://evil.test'}).status_code==403
    assert c.post('/api/login',json={'key':'bad'},headers={'Host':'evil.test'}).status_code==400
    assert c.post('/api/login',content='x'*70000,headers={'Content-Type':'application/json'}).status_code==413
    assert c.post('/api/login',content='key=123').status_code==415
    for _ in range(9): c.post('/api/login',json={'key':'bad'})
    assert c.post('/api/login',json={'key':'bad'}).status_code==429
    assert 'frame-ancestors' in c.get('/').headers['Content-Security-Policy']


def test_bad_states_missing_and_dedup(setup):
    c,_,_,_=setup
    j=c.post('/api/jobs',json=JOB).json()['job']['id']
    assert c.post(f'/api/jobs/{j}/generate',json=CUSTOM).status_code==409
    duplicate=c.post('/api/jobs',json=dict(JOB,text=JOB['text'].upper())).json()
    assert duplicate['duplicate'] and duplicate['job']['id']==j
    assert c.get('/api/jobs/999').status_code==404
    assert c.post('/api/jobs',json=dict(JOB,text='tiny')).status_code==422
    assert c.post('/api/jobs',json=dict(JOB,text='x'*12001)).status_code==422
    assert c.get('/api/stats').json()['response_rate'] is None
    create_analyze(c);p=generate(c,j)
    assert c.patch(f"/api/proposals/{p['id']}/outcome",json={'status':'won'}).status_code==409
    assert c.post('/api/patterns',json=dict(PATTERN,proposal_id=p['id'])).status_code==409


def test_failure_never_saves_draft(setup):
    c,app,model,_=setup
    j=create_analyze(c);model.failure='Model unavailable'
    assert c.post(f'/api/jobs/{j}/generate',json=CUSTOM).status_code==502
    assert c.get('/api/proposals').json()==[]


def test_hallucinated_evidence_rejected(setup):
    c,_,model,_=setup
    async def invalid(*args):return dict(ANALYSIS,evidence=['not in this source']),{}
    model.generate=invalid
    j=c.post('/api/jobs',json=JOB).json()['job']['id']
    assert c.post(f'/api/jobs/{j}/analyze',json={}).status_code==502
    assert c.get(f'/api/jobs/{j}').json()['analysis'] is None


def test_invalid_generated_proposal_rejected(setup):
    c,_,model,_=setup;j=create_analyze(c)
    async def invalid(*args):return dict(PROPOSAL,cta='No question'),{}
    model.generate=invalid
    assert c.post(f'/api/jobs/{j}/generate',json=CUSTOM).status_code==502
    assert not c.get('/api/proposals').json()


@pytest.mark.parametrize('change',[{'cta':'No question.'},{'cta':'What next? When?'},{'hook':'I am excited to help with your project.'},{'hook':'I have delivered Shopify work for 200 clients over ten years.'},{'solution':'tiny'},{'hook':'Hello\nthis is a line break about Shopify performance.'}])
def test_quality_rules(change):
    with pytest.raises(ValidationError):ProposalText(**dict(PROPOSAL,**change))


def test_retrieval_and_templates(setup):
    c,app,_,_=setup
    a=c.post('/api/patterns',json=PATTERN).json()
    c.post('/api/patterns',json=dict(PATTERN,name='Mobile design',template='Name {problem}, inspect wireframes and colors, ask {question}.'))
    c.post('/api/patterns',json=dict(PATTERN,niche='Healthcare'))
    rows=retrieve(app.state.db,'e-commerce','web development',JOB['text'])
    assert rows[0]['id']==a['id'] and len(rows)==2
    assert retrieve(app.state.db,'Finance','Web development',JOB['text'])==[]
    assert c.post('/api/patterns',json=dict(PATTERN,template='Run {__import__} and execute code here.')).status_code==422
    assert c.post('/api/patterns',json=dict(PATTERN,confirmed_winner=False)).status_code==422
    assert c.delete('/api/patterns/'+str(a['id']),headers={'Origin':'https://evil.test'}).status_code==403
    assert c.delete('/api/patterns/'+str(a['id'])).status_code==200
    assert c.delete('/api/patterns/'+str(a['id'])).status_code==404


def test_xss_stored_as_text_and_sql_parameterized(setup):
    c,_,_,_=setup
    evil=dict(JOB,title="<script>alert('x')</script>");r=c.post('/api/jobs',json=evil)
    assert r.status_code==200
    assert c.get('/api/jobs').json()[0]['title']==evil['title']
    assert '<script' not in c.get('/').text.replace('<script src="/static/app.js" defer></script>','')
    assert len(c.get('/api/jobs').json())==1


@pytest.mark.asyncio
async def test_concurrency_admission(tmp_path):
    model=FakeModel();started=asyncio.Event();release=asyncio.Event()
    async def slow(*args):
        started.set();await release.wait();return ANALYSIS,{}
    model.generate=slow
    settings=Settings(data_dir=tmp_path,access_key='test-workspace-key-32-characters')
    app=create_app(settings,model)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as c:
        await c.post('/api/login',json={'key':settings.access_key});j=(await c.post('/api/jobs',json=JOB)).json()['job']['id']
        task=asyncio.create_task(c.post(f'/api/jobs/{j}/analyze',json={}))
        await started.wait()
        r=await c.post(f'/api/jobs/{j}/analyze',json={});assert r.status_code==429
        release.set();assert (await task).status_code==200


@pytest.mark.asyncio
async def test_stream_parser(monkeypatch,tmp_path):
    settings=Settings(data_dir=tmp_path);model=LocalModel(settings)
    packets=[{'model':settings.model_id,'choices':[{'delta':{'content':json.dumps(PROPOSAL)}}]}, {'choices':[{'delta':{},'finish_reason':'stop'}],'usage':{'completion_tokens':90}}]
    wire=''.join('data: '+json.dumps(p)+'\n\n' for p in packets)+'data: [DONE]\n\n'
    original=httpx.AsyncClient
    def client(**kwargs):return original(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=wire)),**kwargs)
    monkeypatch.setattr(httpx,'AsyncClient',client)
    value,metrics=await model.generate('prompt',{'job':'fixture'})
    assert value==PROPOSAL and metrics['usage']['completion_tokens']==90 and metrics['stream_ttft_seconds'] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize('wire',['data: {bad}\n\n','data: {"error":"failed"}\n\n','data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n','data: {"model":"wrong","choices":[]}\n\n'])
async def test_bad_streams(monkeypatch,tmp_path,wire):
    original=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=wire)),**kw))
    with pytest.raises(ModelError):await LocalModel(Settings(data_dir=tmp_path)).generate('p',{})


def test_unicode_login_and_validation_errors(setup):
    c,_,_,_=setup
    assert c.post('/api/login',json={'key':'ناشناخته'}).status_code==401
    r=c.post('/api/jobs',json=dict(JOB,title='x'))
    assert r.status_code==422 and r.json()['errors'][0]['field']=='title'
    assert JOB['text'] not in r.text


@pytest.mark.asyncio
async def test_transient_retry_is_bounded(monkeypatch,tmp_path):
    original=httpx.AsyncClient;calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(503)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(ModelError):await LocalModel(Settings(data_dir=tmp_path)).generate('p',{})
    assert len(calls)==2


@pytest.mark.asyncio
async def test_total_timeout(monkeypatch,tmp_path):
    original=httpx.AsyncClient
    async def handler(request):
        await asyncio.sleep(1)
        return httpx.Response(200,text='data: [DONE]\n\n')
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(ModelError,match='timed out'):
        await LocalModel(Settings(data_dir=tmp_path,model_timeout=.03)).generate('p',{})


def test_unsupported_claims_get_one_repair(setup):
    c,_,model,_=setup;j=create_analyze(c);calls=[]
    async def repair(prompt,context):
        calls.append(context.copy())
        return (dict(PROPOSAL,hook='Your Shopify files contain duplicate scripts that cause slow mobile loading.') if len(calls)==1 else PROPOSAL),{}
    model.generate=repair
    p=generate(c,j)
    assert len(calls)==2 and calls[1]['validation_feedback']
    assert 'repair_of' in p['provenance']['metrics']


def test_persistent_unsupported_claim_never_saved(setup):
    c,_,model,_=setup;j=create_analyze(c)
    async def invalid(*args):return dict(PROPOSAL,hook='Your Shopify files contain duplicate scripts that cause slow mobile loading.'),{}
    model.generate=invalid
    assert c.post(f'/api/jobs/{j}/generate',json=CUSTOM).status_code==502
    assert c.get('/api/proposals').json()==[]


@pytest.mark.parametrize('host',['localhost/api/session?','localhost#x','localhost@evil.test','evil.test'])
def test_host_confusion_rejected(setup,host):
    c,_,_,_=setup
    c.cookies.clear()
    assert c.get('/api/jobs',headers={'Host':host}).status_code==400
