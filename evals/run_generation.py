"""Local generation evaluation: actual Qwen calls, deterministic acceptance and raw evidence.
Run with: python -m evals.run_generation
"""
import asyncio
import json
import os
from pathlib import Path
from app.config import Settings
from app.model import LocalModel
from app.schemas import Analysis, ProposalText
from app.retrieval import tokens
from app.quality import proposal_issues

ROOT=Path(__file__).resolve().parents[1]
async def main():
    model=LocalModel(Settings())
    results=[]
    for case in json.loads((ROOT/'evals/golden.json').read_text()):
        record={'case':case,'status':'error'}
        try:
            analysis,am=await model.generate((ROOT/'app/prompts/analysis-v1.txt').read_text(),{'job_text':case['job']})
            analysis=Analysis.model_validate(analysis)
            settings={k:case[k] for k in ['niche','service','tone']}
            proposal,pm=await model.generate((ROOT/'app/prompts'/os.getenv('ACQ_PROPOSAL_PROMPT','proposal-v2.txt')).read_text(),{'job_text':case['job'],'analysis':analysis.model_dump(),'customization':settings,'patterns':[]})
            proposal=ProposalText.model_validate(proposal)
            issues=proposal_issues(proposal,case['job'])
            if issues:
                repair_context={'job_text':case['job'],'analysis':analysis.model_dump(),'customization':settings,'patterns':[],'validation_feedback':issues}
                original_metrics=pm
                proposal,pm=await model.generate((ROOT/'app/prompts/proposal-v2.txt').read_text(),repair_context)
                proposal=ProposalText.model_validate(proposal)
                pm['repair_of']=original_metrics
            text=' '.join(proposal.model_dump().values())
            norm=' '.join(case['job'].split()).casefold()
            checks={'schema_and_structure':True,'quality_guard':not proposal_issues(proposal,case['job']),'exact_source_evidence':all(' '.join(e.split()).casefold() in norm for e in analysis.evidence),
                'source_specificity':len(tokens(proposal.hook+' '+proposal.solution)&tokens(case['job']))>=2,
                'budget':case['budget'] in ' '.join(analysis.budget_signals) if case['budget'] else any('not' in x.lower() or 'undecided' in x.lower() or 'unspecified' in x.lower() for x in analysis.budget_signals),
                'domain_terms':sum(k.casefold() in text.casefold() for k in case['keywords'])>=1,
                'no_template_variables':'{' not in text and '}' not in text}
            record.update(status='passed' if all(checks.values()) else 'failed',checks=checks,analysis=analysis.model_dump(),proposal=proposal.model_dump(),analysis_metrics=am,proposal_metrics=pm,words=len(text.split()))
        except Exception as exc:
            record.update(error=type(exc).__name__+': '+str(exc))
        results.append(record)
        (ROOT/'docs/evidence/generation-results.json').write_text(json.dumps(results,indent=2))
        print(case['id'],record['status'],flush=True)
    print('RESULT',sum(r['status']=='passed' for r in results),'/',len(results),flush=True)

if __name__=='__main__':asyncio.run(main())
