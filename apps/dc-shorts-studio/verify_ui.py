import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'_qa'
OUT.mkdir(exist_ok=True)
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=r'C:/Program Files/Google/Chrome/Application/chrome.exe',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1100})
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8877')
    page.wait_for_function("document.querySelectorAll('[data-post]').length===14")
    page.screenshot(path=str(OUT/'studio-desktop.png'),full_page=True)
    page.locator('#search').fill('탱커 유저')
    assert page.locator('[data-post]').count()==1
    page.locator('[data-post]').check()
    page.locator('#renderbtn').click()
    page.wait_for_function("document.querySelector('#history').textContent.includes('완성')",timeout=60000)
    page.locator('[data-detail]').click()
    page.locator('#preview').wait_for(state='visible')
    page.wait_for_function("document.querySelector('#preview').readyState>=2")
    assert page.locator('#preview').evaluate('(v)=>v.videoWidth')==1080
    page.locator('#rating').select_option('4')
    page.locator('#saverating').click()
    page.wait_for_function("document.querySelector('#toast').textContent.includes('평가를 저장')")
    page.locator('#detaildialog [data-close]').click()
    page.locator('[data-page=settings]').click()
    page.locator('#voicesbtn').click()
    page.wait_for_function("document.querySelector('#voicelist').options.length>1",timeout=40000)
    voice_count=page.locator('#voicelist option').count()-1
    page.screenshot(path=str(OUT/'studio-settings.png'),full_page=True)
    # Read-only snapshot must never include an API key.
    state=page.request.get('http://127.0.0.1:8877/api/state').json()
    assert 'api_key' not in json.dumps(state['settings'])
    assert page.request.post('http://127.0.0.1:8877/api/settings',data='{}').status==403
    p=state['posts'];finished=next(x for x in p if x['status']=='done')
    video=page.request.get('http://127.0.0.1:8877/video?id='+finished['id'],headers={'Range':'bytes=0-99'})
    assert video.status==206 and len(video.body())==100
    page.locator('[data-page=collect]').click()
    page.locator('#listbtn').click()
    page.wait_for_function("document.querySelectorAll('[data-candidate]').length>0",timeout=60000)
    candidates=page.locator('[data-candidate]').count()
    page.screenshot(path=str(OUT/'studio-collect.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    page.locator('[data-page=work]').click()
    page.screenshot(path=str(OUT/'studio-mobile.png'),full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
    assert not errors,errors
    browser.close()
    report={'menu':'PASS','search_select_render_preview':'PASS','rating_save':'PASS',
            'voice_list_count':voice_count,'live_candidate_count':candidates,
            'byte_range_preview':'PASS','csrf_guard':'PASS','mobile_width':'PASS','javascript_errors':errors}
    (OUT/'ui_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
