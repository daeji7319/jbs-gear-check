#!/usr/bin/env python3
"""방송부 장비 체크 — 관리자 공지(📌) 기능 검증 (Playwright 390x844).

사용: python3 test/notice_test.py [--url <url>] [--room <room>] [--port 8766]
  --url   배포본 주소 (없으면 로컬 http 서버로 index.html 서빙)
  --room  클라우드 방 코드 (기본: 새 테스트 방 — 운영 방 jinyang-jbs 는 건드리지 않는다)

확인 항목
  1) 공지 0개: 부원 화면에 배너 자리 없음(hidden), 관리자에게만 ＋ 공지 작성
  2) PIN 7319 해제 → 공지 작성 → 배너 제목 표시 → 탭하면 본문 모달
  3) 수정(제목·📌 고정) → 고정 공지가 배너 맨 위, 나머지 개수 +N
  4) 다른 기기(둘째 브라우저) 같은 방 → 공지 동기화
  5) 클라우드 문서(data.notices)에 공지가 올라감
  6) 삭제 → 배너 사라짐(부원) / 라이트·다크 가독성 스크린샷
  7) 콘솔 에러 0
"""
import argparse, functools, http.server, json, os, socketserver, sys, threading, time, urllib.parse, urllib.request

os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.scratch/root/usr/lib/x86_64-linux-gnu')
os.makedirs('/workspace/.scratch/shots', exist_ok=True)
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SB_URL = 'https://etgliarqjycklufspmve.supabase.co'
SB_KEY = 'sb_publishable_0XJMvXWklNfKZVHJwyCbqg_N0tiSvXB'
SHOTS = '/workspace/.scratch/shots'


def cloud_get(room):
    url = '%s/rest/v1/jbs_gear_state?room_id=eq.%s&select=data,updated_at' % (SB_URL, urllib.parse.quote(room))
    req = urllib.request.Request(url, headers={'apikey': SB_KEY, 'Authorization': 'Bearer ' + SB_KEY})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    return d[0] if d else None


class Log:
    def __init__(self):
        self.fails = []

    def ok(self, cond, label, extra=''):
        print(('  PASS  ' if cond else '  FAIL  ') + label + (('  ' + str(extra)) if extra else ''))
        if not cond:
            self.fails.append(label + ((' | ' + str(extra)) if extra else ''))


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def pin(page, digits='7319'):
    page.click('#abadge')
    page.wait_for_timeout(300)
    for k in list(digits) + ['ok']:
        page.click('[data-act="pinKey"][data-v="%s"]' % k)
        page.wait_for_timeout(60)
    page.wait_for_timeout(500)


def bar(page):
    return page.evaluate("""() => {
      const b = document.getElementById('nbar');
      if(!b) return {exists:false};
      const r = b.getBoundingClientRect();
      const btn = b.querySelector('[data-act="noticeOpen"]');
      const add = b.querySelector('[data-act="noticeNew"]');
      return {
        exists:true, hidden:b.hidden, h:Math.round(r.height), w:Math.round(r.width),
        banner: !!btn, bannerText: btn ? btn.querySelector('.tx').textContent : '',
        bannerTitle: btn ? btn.getAttribute('title') : '',
        pinned: btn ? btn.classList.contains('pin') : false,
        count: btn && btn.querySelector('.cnt') ? btn.querySelector('.cnt').textContent : '',
        add: !!add, addText: add ? add.textContent : '',
        notices: (window.__jbs && window.__jbs.notices) ? window.__jbs.notices() : null
      };
    }""")


def sheet(page):
    return page.evaluate("""() => {
      const m = document.getElementById('modal');
      const box = m.querySelector('.sheet-box');
      return {on:m.classList.contains('on'), txt: box ? box.innerText : '',
              items: m.querySelectorAll('.nitem').length,
              form: !!m.querySelector('form[data-form="notice"]'),
              editBtns: m.querySelectorAll('[data-act="noticeEdit"]').length,
              delBtns: m.querySelectorAll('[data-act="noticeDel"]').length};
    }""")


def fill_notice(page, title, bd, pinned=False):
    page.fill('form[data-form="notice"] input[name="title"]', title)
    page.fill('form[data-form="notice"] textarea[name="body"]', bd)
    cb = page.query_selector('form[data-form="notice"] input[name="pinned"]')
    if cb and cb.is_checked() != pinned:
        cb.click()
    page.click('form[data-form="notice"] button[type="submit"]')
    page.wait_for_timeout(700)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--room', default='jbs-notice-test-' + str(int(time.time())))
    ap.add_argument('--url', default='')
    ap.add_argument('--port', type=int, default=8766)
    a = ap.parse_args()
    url = a.url or ('http://127.0.0.1:%d/index.html?room=%s' % (a.port, a.room))
    httpd = None if a.url else serve(a.port)
    log = Log()
    print('URL:', url)

    with sync_playwright() as p:
        br = p.chromium.launch()
        ctx = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                             locale='ko-KR', timezone_id='Asia/Seoul')
        page = ctx.new_page()
        errs = []
        page.on('console', lambda m: errs.append('console:' + m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('pageerror:' + str(e)))
        page.goto(url, wait_until='load')
        page.wait_for_timeout(3500)

        # ---------- 1) 공지 0개 · 부원 ----------
        print('\n[1] 공지 0개 — 부원 화면')
        b = bar(page)
        print('        ', b)
        log.ok(b['exists'], '#nbar 존재')
        log.ok(b['hidden'] is True and b['h'] == 0, '부원 화면에서 배너 숨김(빈 공간 없음)', (b['hidden'], b['h']))
        log.ok(not b['add'], '부원에게 ＋ 공지 작성 없음')
        log.ok(b['notices'] == [], '공지 0개', b['notices'])
        page.screenshot(path=SHOTS + '/notice_1_member_empty.png')

        # ---------- 2) 관리자 PIN → 작성 ----------
        print('\n[2] 관리자 PIN 7319 → 공지 작성')
        pin(page)
        s = page.evaluate("() => window.__jbs.admin()")
        log.ok(s['on'] is True, '관리자 모드 열림', s)
        b = bar(page)
        log.ok(not b['hidden'] and b['add'], '관리자에게 ＋ 공지 작성 버튼 보임', b)
        log.ok('공지 작성' in b['addText'], '버튼 문구 = ＋ 공지 작성', b['addText'])
        page.screenshot(path=SHOTS + '/notice_2_admin_empty.png')

        page.click('#nbar [data-act="noticeNew"]')
        page.wait_for_timeout(400)
        s = sheet(page)
        log.ok(s['on'] and s['form'], '공지 작성 폼 열림', (s['on'], s['form']))
        log.ok(page.query_selector('form[data-form="notice"] textarea[name="body"]') is not None, '내용 여러 줄 입력칸')
        log.ok(page.query_selector('form[data-form="notice"] input[name="pinned"]') is not None, '📌 상단 고정 체크박스')
        page.screenshot(path=SHOTS + '/notice_3_form.png')
        fill_notice(page, '12/24 축제 장비 반납 안내', '축제 끝나고 무전기 6대는 충전 거치대에 꽂아 두고,\nXLR 케이블은 행거 A에 정리해 주세요.')
        s = sheet(page)
        log.ok(s['on'] and s['items'] == 1, '저장 후 공지 목록 1건', s['items'])
        log.ok('축제 장비 반납 안내' in s['txt'] and '충전 거치대' in s['txt'], '목록에 제목·본문 표시')
        log.ok('작성 20' in s['txt'], '작성 시간 표시', s['txt'][:80])
        page.screenshot(path=SHOTS + '/notice_4_list_admin.png')
        page.click('.sheet-box [data-act="closeModal"]')
        page.wait_for_timeout(400)
        b = bar(page)
        log.ok(not b['hidden'] and b['banner'], '배너 표시', b)
        log.ok('축제 장비 반납 안내' in b['bannerText'], '배너에 제목', b['bannerText'])
        log.ok(b['pinned'] is False, '일반 공지는 파란 배너', b['pinned'])
        page.screenshot(path=SHOTS + '/notice_5_banner_light.png')

        # 배너 탭 → 본문 모달
        page.click('#nbar [data-act="noticeOpen"]')
        page.wait_for_timeout(400)
        s = sheet(page)
        log.ok(s['on'] and s['items'] == 1 and 'XLR 케이블' in s['txt'], '배너 탭 → 본문 모달', s['items'])
        page.screenshot(path=SHOTS + '/notice_6_modal_light.png')
        page.click('.sheet-box [data-act="closeModal"]')
        page.wait_for_timeout(300)

        # ---------- 3) 수정 + 고정 + 두 번째 공지 ----------
        print('\n[3] 수정 · 📌 고정 · 두 번째 공지')
        page.click('#nbar [data-act="noticeOpen"]')
        page.wait_for_timeout(300)
        page.click('[data-act="noticeEdit"]')
        page.wait_for_timeout(400)
        val = page.evaluate("() => document.querySelector('form[data-form=notice] input[name=title]').value")
        log.ok('축제 장비 반납' in val, '수정 폼에 기존 제목 채워짐', val)
        page.fill('form[data-form="notice"] input[name="title"]', '📌 12/24 축제 반납 꼭 확인')
        page.wait_for_timeout(100)
        page.click('form[data-form="notice"] input[name="pinned"]')
        page.click('form[data-form="notice"] button[type="submit"]')
        page.wait_for_timeout(700)
        s = sheet(page)
        log.ok('📌 고정' in s['txt'], '고정 표시', s['txt'][:120])
        page.click('.sheet-box [data-act="noticeNew"]')
        page.wait_for_timeout(400)
        fill_notice(page, '월요일 리허설 17:00 방송실', '동발 리허설 (월) 17시에 방송실에서 모입니다.')
        page.click('.sheet-box [data-act="closeModal"]')
        page.wait_for_timeout(400)
        b = bar(page)
        log.ok(b['pinned'] is True, '고정 공지가 배너 맨 위(노란 배너)', b['pinned'])
        log.ok('축제 반납' in b['bannerText'], '배너 제목 = 고정 공지', b['bannerText'])
        log.ok(b['count'] == '+1', '나머지 공지 개수 +1', b['count'])
        page.screenshot(path=SHOTS + '/notice_7_banner_pinned.png')

        # 다크 모드
        page.click('#tbtn')
        page.wait_for_timeout(400)
        page.screenshot(path=SHOTS + '/notice_8_banner_dark.png')
        page.click('#nbar [data-act="noticeOpen"]')
        page.wait_for_timeout(400)
        page.screenshot(path=SHOTS + '/notice_9_modal_dark.png')
        page.click('.sheet-box [data-act="closeModal"]')
        page.wait_for_timeout(300)
        page.click('#tbtn')
        page.wait_for_timeout(300)

        # 배너는 모든 탭에서 보인다
        page.click('[data-act="tab"][data-id="cal"]')
        page.wait_for_timeout(400)
        b2 = bar(page)
        log.ok(not b2['hidden'] and '축제 반납' in b2['bannerText'], '캘린더 탭에서도 배너 유지', b2['bannerText'])
        page.click('[data-act="tab"][data-id="check"]')
        page.wait_for_timeout(400)

        # ---------- 4) 클라우드 동기화 ----------
        print('\n[4] 클라우드 동기화')
        page.evaluate("() => window.__jbs.flush()")
        page.wait_for_timeout(2500)
        row = cloud_get(a.room)
        docs = (row or {}).get('data') or {}
        cnotes = docs.get('notices') or []
        log.ok(len(cnotes) == 2, '클라우드 문서 notices 2건', [n.get('title') for n in cnotes])
        log.ok(any(n.get('pinned') for n in cnotes), '고정(pinned) 값도 올라감', cnotes)

        # 둘째 기기(같은 방) = 부원 → 배너가 따라온다
        ctx2 = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                              locale='ko-KR', timezone_id='Asia/Seoul')
        p2 = ctx2.new_page()
        errs2 = []
        p2.on('console', lambda m: errs2.append('console:' + m.text) if m.type == 'error' else None)
        p2.on('pageerror', lambda e: errs2.append('pageerror:' + str(e)))
        p2.goto(url.replace('room=' + a.room, 'room=' + a.room), wait_until='load')
        p2.wait_for_timeout(3500)
        b3 = bar(p2)
        adm2 = p2.evaluate("() => window.__jbs.admin()")
        log.ok(adm2['on'] is False, '둘째 기기는 부원 상태', adm2)
        log.ok(not b3['hidden'] and '축제 반납' in b3['bannerText'], '다른 기기에 공지 동기화됨', b3['bannerText'])
        log.ok(not b3['add'], '부원 기기에 작성 버튼 없음')
        p2.screenshot(path=SHOTS + '/notice_10_second_device.png')

        # 실시간: 둘째 기기에서 관리자 공지를 새로 올리고 첫 기기가 pull 로 받는지
        pin(p2)
        p2.click('#nbar [data-act="noticeNew"]')
        p2.wait_for_timeout(400)
        fill_notice(p2, '둘째 기기 공지', '동기화 확인용')
        p2.click(".sheet-box [data-act=\"closeModal\"]")
        p2.wait_for_timeout(600)
        page.evaluate("() => window.__jbs.pull()")
        page.wait_for_timeout(1500)
        page.evaluate("() => window.__jbs.pull()")
        page.wait_for_timeout(1200)
        b4 = bar(page)
        log.ok('둘째 기기 공지' in (b4['bannerText'] or '') or (b4['count'] or '') in ('+2', '+3'),
              '다른 기기에서 올린 공지가 내려옴', (b4['bannerText'], b4['count']))
        ctx2.close()

        # ---------- 5) 삭제 ----------
        print('\n[5] 삭제 → 배너 정리')
        page.evaluate("() => window.__jbs.pull()")
        page.wait_for_timeout(1200)
        page.click('#nbar [data-act="noticeOpen"]')
        page.wait_for_timeout(400)
        while sheet(page)['items'] > 0:
            n_before = sheet(page)['items']
            page.click('[data-act="noticeDel"]')
            page.wait_for_timeout(400)
            page.click('#cfmOk')
            page.wait_for_timeout(700)
            if sheet(page)['items'] >= n_before:
                break
        s = sheet(page)
        log.ok(s['items'] == 0, '공지 모두 삭제', s['items'])
        log.ok('아직 공지가 없어요' in s['txt'], '빈 목록 안내', s['txt'][:60])
        page.click('.sheet-box [data-act="closeModal"]')
        page.wait_for_timeout(500)
        b = bar(page)
        log.ok(b['banner'] is False and b['add'], '관리자에게는 작성 버튼만 남음', b)
        page.screenshot(path=SHOTS + '/notice_11_admin_after_delete.png')

        page.evaluate("() => window.__jbs.flush()")
        page.wait_for_timeout(2500)
        row = cloud_get(a.room)
        log.ok(len(((row or {}).get('data') or {}).get('notices') or []) == 0, '클라우드에서도 삭제 반영')

        # 잠그면 부원 화면 = 완전히 사라짐
        page.click('#abadge')
        page.wait_for_timeout(500)
        b = bar(page)
        log.ok(b['hidden'] is True and b['h'] == 0, '부원으로 잠그면 배너 자리까지 사라짐', (b['hidden'], b['h']))
        page.screenshot(path=SHOTS + '/notice_12_member_clean.png')

        # ---------- 6) 콘솔 ----------
        print('\n[6] 콘솔')
        log.ok(not errs, '콘솔 에러 0', errs[:5])
        log.ok(not errs2, '둘째 기기 콘솔 에러 0', errs2[:5])

        ctx.close()
        br.close()
    if httpd:
        httpd.shutdown()

    print('\n===== 결과: %s (%d fail) =====' % ('PASS' if not log.fails else 'FAIL', len(log.fails)))
    for f in log.fails:
        print('  -', f)
    return 1 if log.fails else 0


if __name__ == '__main__':
    sys.exit(main())
