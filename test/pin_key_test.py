#!/usr/bin/env python3
"""방송부 장비 체크 — 관리자 PIN 해제 후 숫자·백스페이스·엔터 입력 막힘 회귀 테스트 (Playwright 390x844).

확인 항목
  1) PIN 시트를 취소/해제한 뒤 모달 안에 #pinDots 가 남지 않는지
  2) 🔒 관리자 → 7319 입력 → 잠금 해제 후 사용법 추가 폼에서
     숫자 0~9, Backspace, Enter(줄바꿈)가 정상 동작하는지
  3) 텍스트가 아닌 입력(검색창 #gq)에서도 숫자·백스페이스가 먹히는지
  4) 장비 추가 폼의 수량(nuber) 입력에서도 숫자·백스페이스·Enter 동작
  5) PIN 시트가 떠 있을 때는 물리 키보드 숫자가 PIN 버퍼로 들어가는지(원래 기능 유지)
  6) 콘솔 에러 0

사용: python3 test/pin_key_test.py [--url <배포주소>] [--room <방코드>] [--root <폴더>]
"""
import argparse, functools, http.server, json, os, random, socketserver, sys, threading

os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.libs/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SHOTS = '/workspace/browser/jbs-gear-check'
os.makedirs(SHOTS, exist_ok=True)
VH = 844
fails, oks = [], []


def check(cond, msg):
    (oks if cond else fails).append(msg)


def serve(port, root=ROOT):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def new_page(browser, url):
    ctx = browser.new_context(viewport={'width': 390, 'height': VH}, device_scale_factor=2,
                              locale='ko-KR', color_scheme='light')
    page = ctx.new_page()
    errs = []
    page.on('console', lambda m, e=errs: e.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda e, e2=errs: e2.append('pageerror: ' + str(e)))
    page.goto(url, wait_until='networkidle')
    page.wait_for_timeout(900)
    return ctx, page, errs


def unlock(page):
    """🔒 관리자 → 키패드 7319 → 확인"""
    page.click('#abadge')
    page.wait_for_timeout(300)
    for d in '7319':
        page.click('[data-act="pinKey"][data-v="%s"]' % d)
        page.wait_for_timeout(60)
    page.click('[data-act="pinKey"][data-v="ok"]')
    page.wait_for_timeout(500)


def pin_stickers(page):
    return page.evaluate("() => ({dots: !!document.getElementById('pinDots'),"
                         " modalOn: document.getElementById('modal').classList.contains('on'),"
                         " html: document.getElementById('modal').innerHTML.length,"
                         " admin: window.__jbs.admin().on})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--room', default='jbs-pin%d' % random.randint(10000, 99999))
    ap.add_argument('--port', type=int, default=8772)
    ap.add_argument('--root', default=ROOT, help='로컬 서빙 폴더 (기본: 앱 폴더)')
    a = ap.parse_args()
    httpd = None if a.url else serve(a.port, a.root)
    base = a.url.rstrip('/') + '/' if a.url else 'http://127.0.0.1:%d/index.html' % a.port
    sep = '&' if '?' in base else '?'
    url = base + sep + 'room=' + a.room
    print('URL:', url)

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx, page, errs = new_page(b, url)

        # ---------- 0) PIN 시트: 취소하면 pinDots 가 남지 않아야 ----------
        page.click('#abadge')
        page.wait_for_timeout(300)
        check(page.evaluate("() => !!document.getElementById('pinDots')"), 'PIN 시트에 #pinDots 있음')
        page.click('button[data-act="closeModal"]')
        page.wait_for_timeout(300)
        st = pin_stickers(page)
        print('취소 후:', json.dumps(st, ensure_ascii=False))
        check(not st['dots'], 'PIN 시트 취소 후 #pinDots 제거됨 (수정 전에는 남아 있었음)')
        check(not st['modalOn'] and st['html'] == 0, 'PIN 시트 취소 후 모달 내용 비워짐')

        # ---------- 1) PIN 시트가 떠 있을 때 물리 키보드 숫자는 PIN 버퍼로 ----------
        page.click('#abadge')
        page.wait_for_timeout(300)
        page.keyboard.type('7319')
        page.wait_for_timeout(200)
        buf = page.evaluate("() => ({n: document.querySelectorAll('#pinDots i.on').length, act: document.activeElement.tagName})")
        print('키보드 PIN:', json.dumps(buf, ensure_ascii=False))
        check(buf['n'] == 4, 'PIN 시트에서 물리 키보드 7319 → 점 4개 (원래 기능 유지, 실제 %d)' % buf['n'])
        page.keyboard.press('Backspace')
        page.wait_for_timeout(150)
        check(page.evaluate("() => document.querySelectorAll('#pinDots i.on').length") == 3, 'PIN 시트에서 Backspace 로 한 자리 지워짐')
        page.click('button[data-act="closeModal"]')
        page.wait_for_timeout(300)

        # ---------- 2) 잠금 해제 후 사용법 추가 폼 ----------
        unlock(page)
        st = pin_stickers(page)
        print('해제 후:', json.dumps(st, ensure_ascii=False))
        check(st['admin'], 'PIN 7319 로 관리자 모드 열림')
        check(not st['dots'], '잠금 해제 후 #pinDots 제거됨')
        check(not st['modalOn'], '잠금 해제 후 모달 닫힘')

        page.click('[data-act="tab"][data-id="handoff"]')
        page.wait_for_timeout(800)
        print('사용법 탭 상태:', json.dumps(page.evaluate("() => ({tab: (document.querySelector('.tab.on')||{}).getAttribute ? document.querySelector('.tab.on').getAttribute('data-id') : '?', acts: [...new Set([...document.querySelectorAll('[data-act]')].map(e => e.getAttribute('data-act')))], gEdit: !!document.querySelector('form[data-form=\"guide\"]')})"), ensure_ascii=False))
        page.click('[data-act="newGuide"]', timeout=8000)
        page.wait_for_timeout(400)
        check(page.evaluate("() => !!document.querySelector('form[data-form=\"guide\"]')"), '사용법 추가 폼 열림')

        # 검색창(폼 밖 텍스트 입력)에서 숫자·백스페이스
        page.click('#gq')
        page.keyboard.press('Control+a')
        page.keyboard.type('10')
        page.wait_for_timeout(200)
        v = page.input_value('#gq')
        check(v == '10', '검색창에 숫자 1·0 입력됨 (실제 %r)' % v)
        page.keyboard.press('Backspace')
        page.wait_for_timeout(200)
        v = page.input_value('#gq')
        check(v == '1', '검색창에서 Backspace 로 한 글자 삭제 (실제 %r)' % v)
        page.fill('#gq', '')
        page.wait_for_timeout(300)

        title = 'form[data-form="guide"] input[name="title"]'
        body_sel = 'form[data-form="guide"] textarea[name="body"]'

        page.click(title)
        page.keyboard.type('1234567890')
        page.wait_for_timeout(250)
        v = page.input_value(title)
        check(v == '1234567890', '사용법 제목에 숫자 0~9 모두 입력됨 (실제 %r)' % v)
        page.keyboard.press('Backspace')
        page.wait_for_timeout(200)
        v = page.input_value(title)
        check(v == '123456789', '사용법 제목에서 Backspace 로 삭제됨 (실제 %r)' % v)

        # 본문: Enter 로 줄바꿈
        page.click(body_sel)
        page.keyboard.type('1. 전원 켜기')
        page.keyboard.press('Enter')
        page.keyboard.type('2. 볼륨 0에서 올리기')
        page.wait_for_timeout(250)
        v = page.input_value(body_sel)
        print('본문:', repr(v))
        check(v == '1. 전원 켜기\n2. 볼륨 0에서 올리기', '본문에서 Enter 로 줄바꿈되고 숫자·마침표 입력됨 (실제 %r)' % v)
        page.keyboard.press('Backspace')
        page.wait_for_timeout(200)
        v2 = page.input_value(body_sel)
        check(v2 == '1. 전원 켜기\n2. 볼륨 0에서 올리', '본문에서 Backspace 로 삭제됨 (실제 %r)' % v2)
        page.screenshot(path=os.path.join(SHOTS, 'pin-unlock-guide-form.png'))

        # 실제 저장까지 (폼 제출 동작 확인)
        page.click('form[data-form="guide"] button[type="submit"]')
        page.wait_for_timeout(900)
        titles = page.evaluate("() => [...document.querySelectorAll('.gtitle')].map(e => e.textContent)")
        check(any('123456789' in t for t in titles), '사용법 저장까지 완료 (%s)' % titles[:3])

        # ---------- 3) 장비 추가 폼 ----------
        page.click('[data-act="tab"][data-id="check"]')
        page.wait_for_timeout(400)
        page.click('[data-act="newItemHere"]')
        page.wait_for_timeout(500)
        has_item_form = page.evaluate("() => !!document.querySelector('form[data-form=\"item\"]')")
        check(has_item_form, '장비 추가 폼 열림')
        if has_item_form:
            num = page.evaluate("""() => {
                const f = document.querySelector('form[data-form="item"]');
                const n = [...f.querySelectorAll('input')].filter(i => i.type === 'number');
                return n.length ? n[0].name : '';
            }""")
            name_sel = 'form[data-form="item"] input[name="name"]'
            page.click(name_sel)
            page.keyboard.type('테스트 장비 10')
            page.wait_for_timeout(200)
            v = page.input_value(name_sel)
            check(v == '테스트 장비 10', '장비 이름에 숫자 입력됨 (실제 %r)' % v)
            page.keyboard.press('Backspace')
            page.wait_for_timeout(150)
            check(page.input_value(name_sel) == '테스트 장비 1', '장비 이름 Backspace 동작')
            if num:
                sel = 'form[data-form="item"] input[type="number"]'
                page.click(sel)
                page.keyboard.press('Control+a')
                page.keyboard.type('12')
                page.wait_for_timeout(200)
                check(page.input_value(sel) == '12', '장비 수량에 숫자 12 입력됨')
                page.keyboard.press('Backspace')
                page.wait_for_timeout(150)
                check(page.input_value(sel) == '1', '장비 수량 Backspace 동작')
            page.screenshot(path=os.path.join(SHOTS, 'pin-unlock-item-form.png'))
            page.click('form[data-form="item"] button[data-act="cancelEdit"]')
            page.wait_for_timeout(300)

        st = pin_stickers(page)
        check(not st['dots'] and not st['modalOn'], '모든 폼 사용 후에도 모달·PIN 잔여물 없음')
        check(not errs, '콘솔 에러 0 (실제 %s)' % errs)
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
