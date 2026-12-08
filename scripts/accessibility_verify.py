"""Axe and focused keyboard checks against the authenticated local browser workspace.
Set ACQ_AXE_PATH to an installed axe-core/axe.min.js; no runtime CDN dependencies.
"""
import json,os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
url=os.getenv('ACQ_APP_URL','http://127.0.0.1:8131')
key=(Path(os.getenv('ACQ_DATA_DIR',str(ROOT/'.data-browser')))/'access-key').read_text().strip()
axe=Path(os.environ['ACQ_AXE_PATH']).read_text()
checks=[];scans=[]
with sync_playwright() as p:
    b=p.chromium.launch(headless=True,executable_path=os.getenv('ACQ_BROWSER_EXECUTABLE') or None)
    page=b.new_page(viewport={'width':1440,'height':1000})
    page.goto(url)
    page.get_by_label('Workspace access key').fill(key)
    page.keyboard.press('Enter')
    expect(page.locator('#workspace')).to_be_visible()
    page.locator('.recent-job').first.click()
    expect(page.locator('#draft-form')).to_be_visible()
    for view in ['compose','pipeline','patterns']:
        page.locator(f'[data-view={view}]').click()
        if view=='pipeline':expect(page.locator('.log-row').first).to_be_visible()
        if view=='patterns':expect(page.locator('.pattern-card').first).to_be_visible()
        page.evaluate(axe)
        report=page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})")
        page.screenshot(path=str(ROOT/'docs/evidence'/('desktop-composer-live.png' if view=='compose' else 'desktop-'+view+'.png')),full_page=True)
        scans.append({'view':view,'violations':report['violations'],'passes':len(report['passes']),'incomplete':len(report['incomplete']),'incomplete_checks':[{'id':v['id'],'help':v['help']} for v in report['incomplete']]})
    page.get_by_role('button',name='Add a winning pattern').click()
    expect(page.locator('#pattern-name')).to_be_focused()
    page.keyboard.press('Shift+Tab')
    assert page.locator('#pattern-dialog').evaluate('(d)=>d.contains(document.activeElement)')
    page.keyboard.press('Escape')
    expect(page.locator('#pattern-dialog')).not_to_be_visible()
    expect(page.locator('#add-pattern')).to_be_focused()
    checks.append('Native dialog initial focus, focus containment, Escape and focus return')
    page.set_viewport_size({'width':390,'height':844})
    page.locator('[data-view=compose]').click()
    page.evaluate(axe)
    report=page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})")
    page.screenshot(path=str(ROOT/'docs/evidence/mobile-composer.png'),full_page=True)
    scans.append({'view':'mobile-compose','violations':report['violations'],'passes':len(report['passes']),'incomplete':len(report['incomplete']),'incomplete_checks':[{'id':v['id'],'help':v['help']} for v in report['incomplete']]})
    b.close()
result={'automated_only':True,'keyboard_checks':checks,'scans':scans,'violations':sum(len(r['violations']) for r in scans)}
(ROOT/'docs/evidence/accessibility-results.json').write_text(json.dumps(result,indent=2));print(json.dumps({'violations':result['violations'],'scans':[{k:v for k,v in s.items() if k!='violations'} for s in scans],'keyboard':checks},indent=2))
