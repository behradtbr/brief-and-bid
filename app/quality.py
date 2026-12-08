"""Conservative deterministic safeguards; these do not prove semantic faithfulness."""
import re
from .retrieval import tokens

def proposal_issues(proposal, job_text):
    text=' '.join(proposal.model_dump().values())
    issues=[]
    if len(tokens(proposal.hook+' '+proposal.solution)&tokens(job_text)) < 2:
        issues.append('Include at least two concrete terms from the actual job in hook and solution.')
    if re.search(r'\b(eliminates? human error|captures? every opportunity|proving improved|guarantees? (results|improvements|revenue))\b',text,re.I):
        issues.append('Replace absolute outcome promises with a proposed approach and measurable review.')
    assertion=r'\b(contain|contains|have|has)\b[^.]{0,30}\bduplicates?\b'
    if re.search(assertion,text,re.I) and not re.search(assertion,job_text,re.I):
        issues.append('Do not assert existing duplicates. The source only requests validation or detection; describe checking for duplicates.')
    return issues
