#!/usr/bin/env python3
"""상단 헤더 검증: 제목(.logo)이 없고, 시계·클라우드·관리자·테마가 390x844·PC에서
빈 공간 없이 한 줄에 정렬되며, 가로 스크롤·콘솔 에러가 없는지 확인한다.

사용: python3 test/header_layout_test.py            (로컬 index.html)
      python3 test/header_layout_test.py --url https://jbs-gear-check.vercel.app/
"""
import argparse, functools, http.server, json, os, socketserver, sys, threading

os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.libs/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SHOTS = '/workspace/browser/jbs-gear-check'  # 앱 폴더 밖 (미니앱 업로드에 섞이지 않게)
os.makedirs(SHOTS, exist_ok=True)
TITLE = '방송부 장비 체크'
SIZES = [(390, 844, 'mobile'), (1280, 800, 'pc')]
fails, oks = [], []


def check(cond, msg):
    (oks if cond else fails).append(msg)


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


PROBE = """() => {
  const q = s => document.querySelector(s);
  const r = el => { const b = el.getBoundingClientRect();
    return {x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height)}; };
  const items = ['cbadge','abadge','tbtn','clock'].map(id => {
    const el = document.getElementById(id);
    return el ? {id, rect: r(el), text: (el.innerText||'').trim(), shown: getComputedStyle(el).display !== 'none'} : {id, missing: true};
  });
  return {
    logo: !!q('.logo'),
    hdrText: q('.hdr') ? q('.hdr').innerText : '',
    hasTitleInHeader: !!q('.hdr') && q('.hdr').innerText.indexOf('방송부 장비 체크') >= 0,
    title: document.title,
    topRow: q('.hdr-top') ? r(q('.hdr-top')) : null,
    items,
    scrollW: document.documentElement.scrollWidth,
    innerW: window.innerWidth,
    hdrH: q('.hdr') ? Math.round(q('.hdr').getBoundingClientRect().height) : 0
  };
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--room', default='jbs-selftest-header')
    ap.add_argument('--port', type=int, default=8769)
    a = ap.parse_args()
    httpd = None if a.url else serve(a.port)
    url = a.url or ('http://127.0.0.1:%d/index.html?room=%s' % (a.port, a.room))
    if a.url and '?' not in url:
        url = url.rstrip('/') + '/?room=' + a.room
    print('URL:', url)

    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h, tag in SIZES:
            ctx = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2,
                                locale='ko-KR', color_scheme='light')
            page = ctx.new_page()
            errs = []
            page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))
            page.goto(url, wait_until='networkidle')
            page.wait_for_timeout(1000)
            d = page.evaluate(PROBE)
            print('[%s %dx%d] %s' % (tag, w, h, json.dumps(d, ensure_ascii=False)))
            check(not d['logo'], '%s: .logo(제목) 요소 없음' % tag)
            check(not d['hasTitleInHeader'], '%s: 헤더에 "방송부 장비 체크" 글자 없음' % tag)
            check(TITLE in d['title'], '%s: 탭 제목은 그대로 유지' % tag)
            check(d['scrollW'] <= d['innerW'], '%s: 가로 스크롤 없음 (%d<=%d)' % (tag, d['scrollW'], d['innerW']))
            check(not errs, '%s: 콘솔 에러 0 (실제 %s)' % (tag, errs))
            shown = [i['id'] for i in d['items'] if not i.get('missing') and i['shown']]
            check(len(shown) == 4, '%s: 시계·클라우드·관리자·테마 모두 보임 %s' % (tag, shown))
            inside = all(i['rect']['x'] >= 0 and i['rect']['x'] + i['rect']['w'] <= w and
                         i['rect']['y'] >= 0 and i['rect']['y'] + i['rect']['h'] <= h
                         for i in d['items'] if not i.get('missing'))
            check(inside, '%s: 네 요소 모두 화면 안에 있음' % tag)
            row = d['topRow']
            check(row and row['x'] >= 0 and row['x'] + row['w'] <= w, '%s: 상단 줄이 화면 폭을 넘지 않음' % tag)
            # 시계는 왼쪽, 나머지 셋은 오른쪽 묶음
            clk = [i for i in d['items'] if i['id'] == 'clock'][0]['rect']
            right = [i['rect'] for i in d['items'] if i['id'] != 'clock']
            check(clk['x'] <= row['x'] + 2, '%s: 시계가 줄 왼쪽 끝' % tag)
            check(min(r['x'] for r in right) > clk['x'] + clk['w'], '%s: 시계와 버튼 묶음이 겹치지 않음' % tag)
            gap_of_row = (row['x'] + row['w']) - (max(r['x'] + r['w'] for r in right))
            check(0 <= gap_of_row <= 2, '%s: 버튼 묶음이 줄 오른쪽 끝에 붙음' % tag)
            # 세 버튼의 세로 중심이 서로 맞고, 시계도 같은 중심선
            centers = [i['rect']['y'] + i['rect']['h'] / 2 for i in d['items'] if not i.get('missing')]
            check(max(centers) - min(centers) <= 2.5, '%s: 네 요소 세로 중심 정렬 (%s)' % (tag, [round(c, 1) for c in centers]))
            ctx.close()
        # 다크 테마·테마 토글·관리자 PIN 시트·탭 이동 동작
        ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                            locale='ko-KR', color_scheme='light')
        page = ctx.new_page()
        errs = []
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))
        page.goto(url, wait_until='networkidle')
        page.wait_for_timeout(800)
        before = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
        page.click('#tbtn')
        page.wait_for_timeout(300)
        after = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
        check(before != after, '테마 토글 동작 (%s → %s)' % (before, after))
        page.click('#tbtn')
        page.wait_for_timeout(200)
        page.click('#abadge')
        page.wait_for_timeout(400)
        sheet = page.evaluate("() => !!document.querySelector('#pinDots') || document.body.innerText.indexOf('관리자') >= 0")
        check(sheet, '관리자 배지 → PIN 시트 열림')
        page.click('.sheet-bd', position={'x': 6, 'y': 6})  # 시트 밖 배경을 눌러 닫기
        page.wait_for_timeout(300)
        check(not page.evaluate("() => document.querySelector('#modal').classList.contains('on')"), 'PIN 시트 닫힘')
        page.click('[data-act="cloudSheet"]')
        page.wait_for_timeout(400)
        cloud = page.evaluate("() => document.body.innerText.indexOf('클라우드 저장') >= 0")
        check(cloud, '클라우드 배지 → 저장 상태 시트 열림')
        page.click('.sheet-bd', position={'x': 6, 'y': 6})
        page.wait_for_timeout(300)
        for tab in ('cal', 'people', 'handoff', 'check'):
            page.click('[data-act="tab"][data-id="%s"]' % tab)
            page.wait_for_timeout(250)
        ok_tabs = page.evaluate("() => document.querySelector('[data-act=\"tab\"].on')?.getAttribute('data-id')")
        check(ok_tabs == 'check', '탭 이동 정상 (마지막 체크 탭: %s)' % ok_tabs)
        check(not errs, '동작 확인 중 콘솔 에러 0 (실제 %s)' % errs)
        page.screenshot(path=os.path.join(SHOTS, 'header-verify-390.png'))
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
