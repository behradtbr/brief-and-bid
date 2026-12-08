"""Live model workload and concurrent API admission benchmark. Explicitly synthetic data."""
import asyncio,json,os,statistics,time
from pathlib import Path
import httpx
from app.config import Settings
from app.model import LocalModel
ROOT=Path(__file__).resolve().parents[1]
async def main():
    model=LocalModel(Settings());rows=[]
    prompts=[('short','Return ONLY JSON with a single string field summary. Summarize this job in one sentence.','Build an accessible bakery website for mobile visitors.'),
      ('medium','Return ONLY JSON with string fields problem, approach, question. Keep total output under 80 words.', 'A sales team needs a HubSpot lead integration with duplicate detection, field mapping and retry logging. '*12),
      ('long','Return ONLY JSON with string fields problem, approach, question. Keep total output under 140 words.', 'A retailer needs a CSV inventory pipeline with SKU uniqueness validation, invalid row exports and clear error reports. '*80)]
    for label,prompt,text in prompts:
        start=time.perf_counter()
        try:
            output,metrics=await model.generate(prompt,{'job':text})
            rows.append({'workload':label,'input_chars':len(text),'status':'completed','metrics':metrics,'output':output})
        except Exception as exc:rows.append({'workload':label,'status':'error','error':str(exc),'elapsed_seconds':time.perf_counter()-start})
        print(label,rows[-1]['status'],flush=True)
    url=os.getenv('ACQ_APP_URL','http://127.0.0.1:8131');data_dir=Path(os.getenv('ACQ_DATA_DIR',str(ROOT/'.data-browser')))
    async with httpx.AsyncClient(base_url=url,timeout=180,trust_env=False) as c:
        (await c.post('/api/login',json={'key':(data_dir/'access-key').read_text().strip()})).raise_for_status()
        job=(await c.post('/api/jobs',json={'title':'[Verification] Admission benchmark','platform':'Other','text':'Need a Python CSV inventory pipeline that validates SKU uniqueness and exports rejected rows with reasons. Budget USD 600.'})).json()['job']
        async def request():
            start=time.perf_counter();r=await c.post(f"/api/jobs/{job['id']}/analyze",json={});return {'status':r.status_code,'elapsed_seconds':round(time.perf_counter()-start,4),'body':r.json()}
        concurrent=await asyncio.gather(request(),request())
        sem=asyncio.Semaphore(4)
        async def read():
            async with sem:
                t=time.perf_counter();r=await c.get('/api/stats');return {'status':r.status_code,'ms':(time.perf_counter()-t)*1000}
        start=time.perf_counter();reads=await asyncio.gather(*(read() for _ in range(200)));duration=time.perf_counter()-start
    times=sorted(x['ms'] for x in reads)
    report={'model_workloads':rows,'live_concurrent_generation':concurrent,'api_read_load':{'requests':len(reads),'concurrency':4,'successes':sum(r['status']==200 for r in reads),'duration_seconds':round(duration,4),'requests_per_second':round(len(reads)/duration,2),'p50_ms':round(statistics.median(times),3),'p95_ms':round(times[189],3),'p99_ms':round(times[197],3)},'limitations':'Shared Transformers NF4 single-request service; no queue/KV metrics provided. Short run, no sustained soak or multi-user production capacity claim.'}
    (ROOT/'docs/evidence/benchmark-results.json').write_text(json.dumps(report,indent=2));print('Benchmark saved',flush=True)
if __name__=='__main__':asyncio.run(main())
