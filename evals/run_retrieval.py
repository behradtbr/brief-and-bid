"""Small labeled structural-pattern retrieval evaluation; no model or client data."""
import json
import tempfile
import time
from pathlib import Path
from app.db import Database
from app.retrieval import retrieve

ROOT=Path(__file__).resolve().parents[1]
patterns=[('Shopify mobile speed','E-commerce','Web development','Address {problem}, audit images and scripts, compare mobile load speed for {outcome}, ask {question}.'),
('Form CRM reliability','B2B sales','Automation','Address {problem}, map HubSpot fields and deduplicate leads, add retry logs for {outcome}, ask {question}.'),
('Bakery identity','Hospitality','Brand design','Preserve wheat logo, adapt packaging and two-color vectors for {outcome}, ask {question}.'),
('Inventory validation','Data engineering','Data pipelines','Address {problem}, validate CSV and SKU uniqueness, export rejected rows for {outcome}, ask {question}.'),
('Unrelated mobile speed','Healthcare','Web development','Audit scripts images mobile speed for {outcome}; ask {question}.'),
('Typography refresh','E-commerce','Web development','Review font pairing and color harmony for {outcome}; ask {question}.')]
cases=[('E-commerce','Web development','Shopify mobile slow scripts images performance',1),('B2B sales','Automation','HubSpot form leads duplicates retry field mapping',2),('Hospitality','Brand design','Bakery wheat packaging logo two-color vector',3),('Data engineering','Data pipelines','Inventory CSV SKU uniqueness rejected rows',4),('Unknown','Web development','mobile scripts speed',None)]
with tempfile.TemporaryDirectory() as d:
    db=Database(Path(d)/'eval.sqlite3')
    for p in patterns:db.write('INSERT INTO patterns(name,niche,service,template) VALUES(?,?,?,?)',p)
    rows=[]
    for niche,service,text,relevant in cases:
        start=time.perf_counter();actual=retrieve(db,niche,service,text);latency=time.perf_counter()-start
        ids=[r['id'] for r in actual];rank=ids.index(relevant)+1 if relevant in ids else None
        rows.append({'query':text,'relevant_id':relevant,'retrieved_ids':ids,'hit_at_1':ids[:1]==[relevant] if relevant else not ids,'recall_at_3':int(relevant in ids) if relevant else None,'reciprocal_rank':1/rank if rank else 0,'latency_ms':round(latency*1000,4)})
    positive=[r for r in rows if r['relevant_id']]
    report={'dataset':'5 synthetic labeled queries, 6 structure templates; no statistical generalization','rows':rows,'hit_rate_at_1':sum(r['hit_at_1'] for r in positive)/len(positive),'recall_at_3':sum(r['recall_at_3'] for r in positive)/len(positive),'MRR':sum(r['reciprocal_rank'] for r in positive)/len(positive),'unknown_metadata_abstains':rows[-1]['hit_at_1']}
    (ROOT/'docs/evidence/retrieval-results.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
