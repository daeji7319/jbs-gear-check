#!/usr/bin/env python3
"""상단 행사 칩 정렬 검증: 오늘·다가오는 순 → 지난 행사 최근 순 → 날짜 미지정 맨 뒤.

사용: python3 test/chip_order_test.py            (로컬 index.html)
      python3 test/chip_order_test.py --url <배포주소>
"""
import argparse, datetime, functools, http.server, os, socketserver, sys, threading, time, json
os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.scratch/root/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--room', default='jbs-selftest-sort')
    ap.add_argument('--port', type=int, default=8767)
    a = ap.parse_args()
    httpd = None if a.url else serve(a.port)
    url = a.url or ('http://127.0.0.1:%d/index.html?room=%s' % (a.port, a.room))

    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()

    def d(off):
        return (today + datetime.timedelta(days=off)).isoformat()

    events = [
        {'id': 'e-none', 'name': '날짜미정'},
        {'id': 'e-past-old', 'name': '지난10일', 'date': d(-10)},
        {'id': 'e-past-new', 'name': '지난2일', 'date': d(-2)},
        {'id': 'e-far', 'name': '먼행사', 'date': d(120)},
        {'id': 'e-today', 'name': '오늘행사', 'date': d(0)},
        {'id': 'e-near', 'name': '가까운행사', 'date': d(2)},
    ]
    expect = ['e-today', 'e-near', 'e-far', 'e-past-new', 'e-past-old', 'e-none']
    seed = {
        'jbs:items': [{'id': 'i1', 'name': '테스트 장비', 'cat': 'c-etc', 'owner': '', 'qty': 1, 'loc': ''}],
        'jbs:cats': [{'id': 'c-etc', 'name': '기타'}],
        'jbs:people': [],
        'jbs:events': events,
        'jbs:active': 'e-today',
    }
    init = "(() => { const s = %s; for (const k in s) localStorage.setItem(k, JSON.stringify(s[k])); })();" % json.dumps(seed)

    fails = []
    def ok(cond, label, extra=''):
        print(('  PASS  ' if cond else '  FAIL  ') + label + (('  ' + str(extra)) if extra else ''))
        if not cond:
            fails.append(label)

    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                             locale='ko-KR', timezone_id='Asia/Seoul')
        ctx.add_init_script(init)
        page = ctx.new_page()
        errs = []
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append(str(e)))
        page.goto(url, wait_until='load')
        page.wait_for_timeout(2500)
        order = page.evaluate("() => [...document.querySelectorAll('#ctx [data-act= \"pickCtx\"]')].map(b => b.getAttribute('data-id'))")
        print('URL:', url)
        print('  칩 순서:', order)
        ok(order == expect, '칩 정렬: 오늘 → 가까운 → 먼 → 지난(최근) → 지난 → 날짜미정', order)
        ok(page.evaluate("() => !!document.querySelector('#ctx .cbtn.on')"), '선택된 행사 칩 표시 유지')
        page.screenshot(path='/workspace/.scratch/shots/chip_order.png')
        # 관리자에서도 같은 순서
        page.click('#abadge'); page.wait_for_timeout(300)
        for k in ['7', '3', '1', '9', 'ok']:
            page.click('[data-act="pinKey"][data-v="%s"]' % k)
        page.wait_for_timeout(600)
        order2 = page.evaluate("() => [...document.querySelectorAll('#ctx [data-act= \"pickCtx\"]')].map(b => b.getAttribute('data-id'))")
        ok(order2 == expect, '관리자 모드에서도 같은 순서', order2)

        # 행사 추가 → 자동으로 날짜 위치에 꿑입
        page.click('#ctx [data-act="newEventSheet"]')
        page.wait_for_timeout(500)
        page.fill('form[data-form="event"] input[name="name"]', '새로추가행사')
        page.fill('form[data-form="event"] input[name="date"]', d(1))
        page.click('form[data-form="event"] button[type="submit"]')
        page.wait_for_timeout(900)
        order3 = page.evaluate("() => [...document.querySelectorAll('#ctx [data-act= \"pickCtx\"]')].map(b => (b.querySelector('.t')||{}).textContent)")
        print('  추가 후:', order3)
        ok(order3[:3] == ['오늘행사', '새로추가행사', '가까운행사'], '추가한 행사가 날짜 위치에 자동 삽입', order3)
        # 날짜 수정 → 지난 행사 그룹으로 이동
        page.click('.tab[data-id="mgmt"]')
        page.wait_for_timeout(500)
        page.click('[data-act="mgmt"][data-id="events"]')
        page.wait_for_timeout(400)
        page.click('[data-act="editEvent"][data-id="e-far"]')
        page.wait_for_timeout(400)
        page.fill('form[data-form="event"][data-id="e-far"] input[name="date"]', d(-3))
        page.click('form[data-form="event"][data-id="e-far"] button[type="submit"]')
        page.wait_for_timeout(800)
        page.click('.tab[data-id="check"]')
        page.wait_for_timeout(600)
        order4 = page.evaluate("() => [...document.querySelectorAll('#ctx [data-act= \"pickCtx\"]')].map(b => (b.querySelector('.t')||{}).textContent)")
        print('  날짜 수정 후:', order4)
        ok(order4 == ['오늘행사', '새로추가행사', '가까운행사', '지난2일', '먼행사', '지난10일', '날짜미정'],
           '날짜를 지난 날로 바꾸면 지난 그룹으로 자동 이동', order4)

        ok(not errs, '콘솔 에러 0', errs[:3])
        br.close()
    if httpd:
        httpd.shutdown()
    print('결과:', 'ALL PASS' if not fails else 'FAIL')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
