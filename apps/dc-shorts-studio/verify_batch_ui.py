import json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parent;QA=ROOT/'_qa/batch';errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=r'C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True)
    p=browser.new_page(viewport={'width':1536,'height':1100});p.on('pageerror',lambda e:errors.append(str(e)))
    p.goto('http://127.0.0.1:8877');p.locator('#jobs .jobcard').first.wait_for()
    p.screenshot(path=str(QA/'dashboard.png'),full_page=True)
    p.locator('[data-tab=collect]').click();p.locator('#scope').select_option('1')
    p.wait_for_function("document.querySelector('#candidatecount').textContent.includes('20,000')")
    p.locator('#call').click();p.wait_for_function("document.querySelector('#cselectedcount').textContent.includes('20,000')")
    assert p.locator('#crows input[type=checkbox]').count()==100
    p.locator('#cnext').click();p.wait_for_function("document.querySelector('#cpagenum').textContent.startsWith('101')")
    assert p.locator('#crows input[type=checkbox]:checked').count()==100
    p.reload();p.wait_for_function("document.querySelector('#cselectedcount').textContent.includes('20,000')")
    p.locator('#pagefrom').fill('1');p.locator('#pageto').fill('250');p.wait_for_function("document.querySelector('#call').textContent.includes('10,000')")
    p.locator('#cnone').click();p.wait_for_function("document.querySelector('#cselectedcount').textContent.includes('10,000')")
    p.locator('#crows input[type=checkbox]').nth(0).click()
    p.wait_for_function("document.querySelector('#cselectedcount').textContent.includes('10,001')")
    p.locator('#crows input[type=checkbox]').nth(9).click(modifiers=['Shift'])
    p.wait_for_function("document.querySelector('#cselectedcount').textContent.includes('10,010')")
    p.locator('#pages').fill('1000-1500');p.wait_for_function("document.querySelector('#plan').textContent.includes('501')")
    p.screenshot(path=str(QA/'collection.png'),full_page=True)
    p.locator('[data-tab=settings]').click();assert p.locator('#fontvertical').input_value()=='110';assert p.locator('#fonttracking').input_value()=='-10'
    assert p.locator('#comments').input_value()=='2';assert p.locator('input[id*=bgm]').count()==0
    p.screenshot(path=str(QA/'settings.png'),full_page=True)
    p.locator('[data-tab=dashboard]').click();p.locator('[data-jobdetail="1"]').click();p.wait_for_function("document.querySelector('#itemcount').textContent.includes('500')")
    assert p.locator('#jobitems .itemrow').count()==100
    p.locator('#itemnext').click();p.wait_for_function("document.querySelector('#itemcount').textContent.includes('101~200')")
    p.locator('#jobdialog [data-close]').click()
    p.set_viewport_size({'width':390,'height':844});p.screenshot(path=str(QA/'mobile.png'),full_page=True)
    assert p.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
    state=p.request.get('http://127.0.0.1:8877/api/state').json();assert state['settings']['use_bgm'] is False
    assert p.request.post('http://127.0.0.1:8877/api/settings',data='{}').status==403
    assert not errors,errors
    report={'bulk_select_20000':'PASS','selection_after_reload':'PASS','filter_select_10000':'PASS','shift_select':'PASS','page_range_plan':'PASS','settings_preserved':'PASS','job_details_pagination':'PASS','mobile_width':'PASS','javascript_errors':errors}
    (QA/'ui_results.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report));browser.close()
