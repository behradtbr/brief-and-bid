import re

STOP = {'the', 'and', 'for', 'with', 'this', 'that', 'from', 'your', 'need', 'have', 'will', 'into', 'want', 'our', 'are', 'can', 'you'}
def tokens(text):
    return {x for x in re.findall(r'[a-z0-9]+', text.casefold()) if len(x) > 2 and x not in STOP}

def retrieve(db, niche, service, text, limit=3):
    rows = db.all('SELECT * FROM patterns WHERE lower(niche)=lower(?) AND lower(service)=lower(?)', (niche, service))
    query = tokens(text)
    for row in rows:
        terms = tokens(row['name'] + ' ' + row['template'])
        row['relevance'] = round(len(query & terms) / max(1, len(query | terms)), 5)
    return sorted(rows, key=lambda r: (-r['relevance'], -r['id']))[:limit]
