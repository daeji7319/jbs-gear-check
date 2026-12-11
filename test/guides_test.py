#!/usr/bin/env python3
"""방송부 장비 체크 — 하단 바 고정 + 상단 제목 제거 + 📖 사용법 탭 검증 (Playwright 390x844).

확인 항목
  1) 스크롤 맨 위·중간·맨 아래에서 .tabs 의 bottom 이 항상 뷰포트 바닥(844)에 붙어 있는지
  2) 문서 자체는 스크롤되지 않고 main 만 스크롤되는지 (앱 셸)
  3) 헤더에 "방송부 장비 체크" 제목(.logo)이 없는지
  4) 탭 라벨이 사용법이고 인수인계가 없는지
  5) 부원 모드: 읽기 전용(추가/수정/삭제 버튼 없음), 펼치기 동작
  6) 관리자 모드: 사용법 추가 → 새 컨텍스트(다른 기기처럼)에서 클라우드로 유지 → 수정 → 삭제
  7) 콘솔 에러 0

사용: python3 test/guides_test.py [--url <배포주소>] [--room <방코드>]
"""
import argparse, functools, http.server, json, os, random, socketserver, sys, threading, time

os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.libs/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SHOTS = '/workspace/browser/jbs-gear-check'  # 앱 폴더 밖 (미니앱 업로드에 섞이지 않게)
os.makedirs(SHOTS, exist_ok=True)
VH = 844
fails, oks = [], []


def check(cond, msg):
    (oks if cond else fails).append(msg)


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def new_page(browser, url, admin=False):
    ctx = browser.new_context(viewport={'width': 390, 'height': VH}, device_scale_factor=2,
                              locale='ko-KR', color_scheme='light')
    if admin:
        ctx.add_init_script("try{localStorage.setItem('jbs:admin','1')}catch(e){}")
    page = ctx.new_page()
    errs = []
    page.on('console', lambda m, e=errs: e.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda e, e2=errs: e2.append('pageerror: ' + str(e)))
    page.goto(url, wait_until='networkidle')
    page.wait_for_timeout(900)
    return ctx, page, errs


def tabs_bottom(page):
    return page.evaluate("() => { const b = document.querySelector('.tabs').getBoundingClientRect();"
                         " return {bottom: Math.round(b.bottom), left: Math.round(b.left), right: Math.round(b.right), h: Math.round(b.height)}; }")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--room', default='jbs-selftest-g' + str(random.randint(1000, 9999)))
    ap.add_argument('--port', type=int, default=8771)
    a = ap.parse_args()
    httpd = None if a.url else serve(a.port)
    base = a.url.rstrip('/') + '/' if a.url else 'http://127.0.0.1:%d/index.html' % a.port
    sep = '&' if '?' in base else '?'
    url = base + sep + 'room=' + a.room
    print('URL:', url)

    with sync_playwright() as p:
        b = p.chromium.launch()

        # ---------- 1) 하단 바 고정 / 제목 / 탭 라벨 ----------
        ctx, page, errs = new_page(b, url)
        info = page.evaluate("""() => ({
            logo: !!document.querySelector('.logo'),
            hdrText: document.querySelector('.hdr').innerText,
            tabLabels: [...document.querySelectorAll('.tab span')].map(e => e.textContent),
            docScrollable: document.documentElement.scrollHeight > window.innerHeight + 1,
            bodyOverflow: getComputedStyle(document.body).overflow,
            appPos: getComputedStyle(document.querySelector('.app')).position,
            mainScrollable: (() => { const m = document.querySelector('main'); return m.scrollHeight > m.clientHeight + 4; })(),
            mainIsScroller: (() => { const m = document.querySelector('main'); const o = getComputedStyle(m).overflowY; return o === 'auto' || o === 'scroll'; })()
        })""")
        print('기본 상태:', json.dumps(info, ensure_ascii=False))
        check(not info['logo'], '상단 제목(.logo) 없음')
        check('방송부 장비 체크' not in info['hdrText'], '헤더에 제목 글자 없음')
        check('사용법' in info['tabLabels'], '하단 탭에 「사용법」 있음: %s' % info['tabLabels'])
        check('인수인계' not in info['tabLabels'], '「인수인계」 탭 사라짐')
        check(info['appPos'] == 'fixed', '.app 이 fixed 앱 셸')
        check(info['mainIsScroller'] and info['mainScrollable'], 'main 이 스크롤되는 유일한 영역')
        check(info['docScrollable'] is False, '문서 자체는 스크롤되지 않음')

        res = []
        page.evaluate("() => { document.querySelector('main').scrollTop = 0; }")
        page.wait_for_timeout(120)
        res.append(('top', tabs_bottom(page)))
        for frac in (0.35, 0.7, 1.0):
            page.evaluate("(f) => { const m = document.querySelector('main'); m.scrollTop = (m.scrollHeight - m.clientHeight) * f; }", frac)
            page.wait_for_timeout(160)
            st = page.evaluate("() => ({st: Math.round(document.querySelector('main').scrollTop), max: Math.round(document.querySelector('main').scrollHeight - document.querySelector('main').clientHeight)})")
            res.append(('%s%%(st=%s/%s)' % (int(frac * 100), st['st'], st['max']), tabs_bottom(page)))
            page.screenshot(path=os.path.join(SHOTS, 'tabs-scroll-%d.png' % int(frac * 100)))
        # 살짝 위로(관성 스크롤 흉내)
        page.evaluate("() => { const m = document.querySelector('main'); m.scrollTop = m.scrollTop * 0.6; }")
        page.wait_for_timeout(160)
        res.append(('back-up', tabs_bottom(page)))
        for tag, r in res:
            print('  tabs[%s] bottom=%s left=%s right=%s h=%s' % (tag, r['bottom'], r['left'], r['right'], r['h']))
            check(r['bottom'] == VH, '스크롤 %s: 하단 바 bottom=%s (바닥 %s)' % (tag, r['bottom'], VH))
            check(r['left'] == 0 and r['right'] == 390, '스크롤 %s: 하단 바 좌우 폭 꽉 참 (%s~%s)' % (tag, r['left'], r['right']))

        # ---------- 2) 부원 모드: 사용법 읽기 전용 ----------
        page.click('[data-act="tab"][data-id="handoff"]')
        page.wait_for_timeout(400)
        mem = page.evaluate("""() => ({
            titles: [...document.querySelectorAll('.gtitle')].map(e => e.textContent),
            adminBtns: [...document.querySelectorAll('[data-act="newGuide"],[data-act="editGuide"],[data-act="delGuide"],[data-act="seedGuides"]')].length,
            tabsBottom: Math.round(document.querySelector('.tabs').getBoundingClientRect().bottom)
        })""")
        print('부원 모드:', json.dumps(mem, ensure_ascii=False))
        check(len(mem['titles']) >= 2, '부원 모드에서도 사용법 목록 보임 (%d개)' % len(mem['titles']))
        check(mem['adminBtns'] == 0, '부원 모드에는 추가·수정·삭제 버튼 없음')
        check(mem['tabsBottom'] == VH, '사용법 탭에서도 하단 바 바닥 고정')
        page.click('.ghead')
        page.wait_for_timeout(300)
        opened = page.evaluate("() => { const c = document.querySelector('.gcard'); return {open: c.classList.contains('open'), body: !!c.querySelector('.gbody') && c.querySelector('.gbody').innerText.length > 10, chev: c.querySelector('.chev').textContent}; }")
        check(opened['open'] and opened['body'], '카드 펼치면 본문 보임 (chev=%s)' % opened['chev'])
        page.screenshot(path=os.path.join(SHOTS, 'guide-open.png'))
        # 검색
        page.fill('#gq', '무선마이크')
        page.wait_for_timeout(350)
        sr = page.evaluate("() => ({n: [...document.querySelectorAll('[data-gcard]')].filter(e => !e.classList.contains('hide')).length, cnt: document.getElementById('gcountN').textContent})")
        check(sr['n'] == 1 and sr['cnt'] == '1', '검색 “무선마이크” → 1개 (%s, 표시 %s)' % (sr['n'], sr['cnt']))
        page.fill('#gq', '없는말xyz')
        page.wait_for_timeout(350)
        nr = page.evaluate("() => ({shown: getComputedStyle(document.getElementById('gNoRes')).display, cnt: document.getElementById('gcountN').textContent})")
        check(nr['shown'] == 'block' and nr['cnt'] == '0', '검색 결과 없음 안내 표시')
        check(not errs, '부원 모드 콘솔 에러 0 (실제 %s)' % errs)
        ctx.close()

        # ---------- 3) 관리자 모드: 추가 → 다른 기기(새 컨텍스트)에서 클라우드 확인 ----------
        ctx, page, errs = new_page(b, url, admin=True)
        check(page.evaluate("() => document.querySelectorAll('[data-act=\"newGuide\"]').length") == 0, '관리자: 체크 탭에서는 사용법 버튼 없음')
        page.click('[data-act="tab"][data-id="handoff"]')
        page.wait_for_timeout(400)
        check(page.evaluate("() => !!document.querySelector('[data-act=\"newGuide\"]')"), '관리자: + 사용법 추가 버튼 있음')
        page.click('[data-act="newGuide"]')
        page.wait_for_timeout(300)
        page.fill('form[data-form="guide"] input[name="title"]', '테스트 가이드 — 스피커 켜기')
        page.select_option('form[data-form="guide"] select[name="itemId"]', index=1)
        page.fill('form[data-form="guide"] textarea[name="body"]', '1. 앰프 전원을 켭니다.\n2. 볼륨은 0에서 서서히 올립니다.\n3. 끝나면 앰프부터 끕니다.')
        page.click('form[data-form="guide"] button[type="submit"]')
        page.wait_for_timeout(1200)
        added = page.evaluate("""() => ({
            titles: [...document.querySelectorAll('.gtitle')].map(e => e.textContent),
            open: !!document.querySelector('.gcard.open'),
            bodyText: (document.querySelector('.gcard.open .gbody') || {}).innerText || '',
            cloud: window.__jbs.cloud()
        })""")
        print('추가 결과:', json.dumps(added, ensure_ascii=False)[:400])
        check(any('테스트 가이드' in t for t in added['titles']), '관리자: 새 사용법이 목록에 추가됨')
        check('2. 볼륨은 0에서' in added['bodyText'], '줄바꿈이 유지된 본문 표시')
        # 클라우드 저장 대기
        for _ in range(20):
            st = page.evaluate("() => window.__jbs.cloud()")
            if st.get('status') == 'saved' and not page.evaluate("() => window.__jbs.dirty().flag"):
                break
            page.wait_for_timeout(600)
        page.evaluate("() => window.__jbs.flush()")
        page.wait_for_timeout(1500)
        cloudA = page.evaluate("() => window.__jbs.cloud()")
        print('클라우드:', json.dumps(cloudA, ensure_ascii=False))
        check(cloudA.get('status') == 'saved', '관리자 저장 후 클라우드 상태 saved (%s)' % cloudA.get('status'))
        ctx.close()

        # 다른 기기처럼: 새 컨텍스트(로컬 저장 없음)로 같은 방 접속 → 클라우드에서 받아야 함
        ctx, page2, errs2 = new_page(b, url)
        page2.click('[data-act="tab"][data-id="handoff"]')
        page2.wait_for_timeout(1500)
        other = page2.evaluate("() => [...document.querySelectorAll('.gtitle')].map(e => e.textContent)")
        print('다른 기기 목록:', json.dumps(other, ensure_ascii=False))
        check(any('테스트 가이드' in t for t in other), '다른 기기(새 컨텍스트)에서 클라우드로 사용법 유지됨')
        check(page2.evaluate("() => document.querySelectorAll('[data-act=\"editGuide\"]').length") == 0, '그 기기가 부원 모드면 수정 버튼 없음')
        check(not errs2, '다른 기기 콘솔 에러 0 (실제 %s)' % errs2)
        ctx.close()

        # ---------- 4) 수정 / 삭제 ----------
        ctx, page, errs = new_page(b, url, admin=True)
        page.click('[data-act="tab"][data-id="handoff"]')
        page.wait_for_timeout(1200)
        card_sel = 'xpath=//article[contains(@class,"gcard")][.//h3[contains(.,"테스트 가이드")]]'
        page.click(card_sel + '//button[@data-act="gToggle"]')
        page.wait_for_timeout(250)
        page.click(card_sel + '//button[@data-act="editGuide"]')
        page.wait_for_timeout(300)
        page.fill('form[data-form="guide"] input[name="title"]', '테스트 가이드 — 스피커 켜기 (수정됨)')
        page.fill('form[data-form="guide"] textarea[name="body"]', '1. 앰프 전원 ON.\n2. 볼륨 서서히.\n3. 마지막에 앰프 OFF. (수정)')
        page.click('form[data-form="guide"] button[type="submit"]')
        page.wait_for_timeout(1000)
        edited = page.evaluate("() => [...document.querySelectorAll('.gtitle')].map(e => e.textContent)")
        check(any('(수정됨)' in t for t in edited), '관리자: 사용법 수정 반영')
        page.screenshot(path=os.path.join(SHOTS, 'guide-edited.png'))
        page.click(card_sel + '//button[@data-act="delGuide"]')
        page.wait_for_timeout(300)
        page.click('#cfmOk')
        page.wait_for_timeout(1000)
        after = page.evaluate("() => [...document.querySelectorAll('.gtitle')].map(e => e.textContent)")
        check(not any('테스트 가이드' in t for t in after), '관리자: 사용법 삭제 반영')
        check(not errs, '관리자 모드 콘솔 에러 0 (실제 %s)' % errs)
        # 삭제도 클라우드로 퍼지는지 (새 컨텍스트)
        page.evaluate("() => window.__jbs.flush()")
        page.wait_for_timeout(1200)
        ctx.close()
        ctx, page3, errs3 = new_page(b, url)
        page3.click('[data-act="tab"][data-id="handoff"]')
        page3.wait_for_timeout(1500)
        after2 = page3.evaluate("() => [...document.querySelectorAll('.gtitle')].map(e => e.textContent)")
        check(not any('테스트 가이드' in t for t in after2), '다른 기기에서도 삭제 반영됨')
        check(not errs3, '삭제 확인 콘솔 에러 0')
        ctx.close()

        b.close()

    if httpd:
        httpd.shutdown()
    print('\n--- 통과 %d / 실패 %d' % (len(oks), len(fails)))
    for o in oks:
        print('  OK  ', o)
    for f in fails:
        print('  FAIL', f)
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
