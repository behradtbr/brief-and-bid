"""Actual Qwen call through the API with an isolated synthetic pattern library."""
import json,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
ROOT=Path(__file__).resolve().parents[1]
case=json.loads((ROOT/'docs/evidence/generation-results.json').read_text())[0]
with tempfile.TemporaryDirectory() as d:
    settings=Settings(data_dir=Path(d),access_key='isolated-live-verification-key-32')
    app=create_app(settings)
    with TestClient(app) as c:
        assert c.post('/api/login',json={'key':settings.access_key}).status_code==200
        job=c.post('/api/jobs',json={'title':'[Verification] Pattern reuse','platform':'Other','text':case['case']['job']}).json()['job']
        app.state.db.write('UPDATE jobs SET analysis=? WHERE id=?',(json.dumps(case['analysis']),job['id']))
        pattern=c.post('/api/patterns',json={'name':'[Verification] Audit-first structure','niche':case['case']['niche'],'service':case['case']['service'],'template':'Hook: describe {problem}. Solution: diagnose mobile images and scripts, then measure {outcome}. CTA: ask {question}.','confirmed_winner':True}).json()
        response=c.post(f"/api/jobs/{job['id']}/generate",json={k:case['case'][k] for k in ['tone','niche','service']})
        response.raise_for_status();proposal=response.json()
        assert proposal['provenance']['pattern_ids']==[pattern['id']]
        report={'mode':'Actual Qwen API generation; temporary synthetic library, actual prior Qwen analysis reused','status':response.status_code,'proposal':proposal,'pattern':pattern,'verification':'Retrieved pattern ID persisted with validated generated proposal; no causal improvement in writing quality asserted.'}
        (ROOT/'docs/evidence/live-pattern-reuse.json').write_text(json.dumps(report,indent=2))
        print('Live pattern retrieval + Qwen generation + persisted provenance passed.')
