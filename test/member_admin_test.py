#!/usr/bin/env python3
"""방송부 장비 체크 — 부원/관리자 모드 분리 검증 (Playwright 390x844).

사용: python3 test/member_admin_test.py [--url <url>] [--room <room>]
  --url   배포본 주소 (없으면 로컬 http 서버로 index.html 서빙)
  --room  클라우드 방 코드 (기본: 새 테스트 방)
  --readonly  데이터를 바꾸지 않는 확인만 (운영 방 jinyang-jbs용)
"""
import argparse, functools, http.server, json, os, socketserver, sys, threading, time, urllib.request

os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.scratch/root/usr/lib/x86_64-linux-gnu')
os.makedirs('/workspace/.scratch/shots', exist_ok=True)
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SB_URL = 'https://etgliarqjycklufspmve.supabase.co'
SB_KEY = 'sb_publishable_0XJMvXWklNfKZVHJwyCbqg_N0tiSvXB'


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


def snap(page):
    return page.evaluate("""() => {
      const main = document.getElementById('main');
      const txt = main ? main.innerText : '';
      return {
        txt,
        tabs: [...document.querySelectorAll('.tab')].map(b => b.innerText.trim()),
        hasAddItem: txt.includes('＋ 장비 추가'),
        hasAddEvent: txt.includes('＋ 행사 추가'),
        hasSel: txt.includes('☑️ 선택'),
        addEventChip: !!document.querySelector('#ctx [data-act="newEventSheet"]'),
        abadge: (document.getElementById('abadge') || {}).textContent,
        admin: window.__jbs.admin(),
        state: window.__jbs.state(),
        cloud: window.__jbs.cloud(),
        preToggles: document.querySelectorAll('[data-act="pre"]').length,
        postToggles: document.querySelectorAll('[data-act="post"]').length,
        memoBoxes: document.querySelectorAll('textarea[data-memo]').length,
        modalOn: document.getElementById('modal').classList.contains('on')
      };
    }""")


def pin(page, digits):
    for k in list(digits) + ['ok']:
        page.click('[data-act="pinKey"][data-v="%s"]' % k)


def open_tt(page):
    """타임테이블 줄이 있는 행사 칩을 찾아 타임테이블 서브탭을 연다. 줄 수를 돌려준다."""
    n = len(page.query_selector_all('#ctx [data-act="pickCtx"]'))
    for i in range(n):
        chips = page.query_selector_all('#ctx [data-act="pickCtx"]')
        chips[i].click()
        page.wait_for_timeout(700)
        page.click('[data-act="subTab"][data-v="tt"]')
        page.wait_for_timeout(500)
        rows = page.evaluate("() => document.querySelectorAll('.ttrow').length")
        if rows:
            return rows
        page.click('[data-act="subTab"][data-v="gear"]')
        page.wait_for_timeout(300)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--room', default='jbs-selftest-' + str(int(time.time())))
    ap.add_argument('--url', default='')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--readonly', action='store_true')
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
        page.wait_for_timeout(3000)

        # ---------- 1) 부원 모드 ----------
        print('\n[1] 부원(비관리자) 기본 화면')
        s = snap(page)
        log.ok(s['admin']['on'] is False, '기본은 잠금 상태', s['admin'])
        log.ok(not s['hasAddItem'], '＋ 장비 추가 없음')
        log.ok(not s['hasAddEvent'], '＋ 행사 추가 없음')
        log.ok(not s['hasSel'], '☑️ 선택 없음')
        log.ok(not s['addEventChip'], '칩바 ＋ 행사 없음')
        log.ok('관리' not in s['tabs'], '관리 탭 없음', s['tabs'])
        log.ok(s['preToggles'] > 0 and s['postToggles'] > 0, '점검/반납 토글 있음', (s['preToggles'], s['postToggles']))
        log.ok(len(s['state']['items']) > 0, '장비 목록 로드', len(s['state']['items']))
        log.ok(s['cloud']['status'] in ('saved', 'saving'), '클라우드 연결', s['cloud']['status'])
        print('        scope=%s items=%d events=%d' % (s['state']['scope'], len(s['state']['items']), len(s['state']['events'])))
        page.screenshot(path='/workspace/.scratch/shots/1_member_home.png')

        page.click('.card .chev')
        page.wait_for_timeout(400)
        more = page.evaluate("""() => {
          const el = document.querySelector('.card.open .more');
          if(!el) return null;
          return {txt: el.innerText, memo: el.querySelectorAll('textarea[data-memo]').length,
                  tags: el.querySelectorAll('[data-act=tag]').length,
                  edit: el.querySelectorAll('[data-act=editItem]').length,
                  del: el.querySelectorAll('[data-act=delItem]').length,
                  reset: el.querySelectorAll('[data-act=resetOne]').length,
                  owner: el.querySelectorAll('[data-act=owner]').length};
        }""")
        log.ok(more is not None, '카드 펼침')
        log.ok(more and more['memo'] == 1 and more['tags'] > 0, '태그·메모 작성 가능', more and (more['tags'], more['memo']))
        log.ok(more and more['edit'] == 0 and more['del'] == 0 and more['reset'] == 0, '펼침에 수정/삭제/초기화 없음')
        log.ok(more and more['owner'] == 0, '담당 변경 칩 없음(보기 전용)')
        log.ok('담당' in (more or {}).get('txt', ''), '담당자 표시(보기)')
        page.screenshot(path='/workspace/.scratch/shots/2_member_card_open.png')
        page.click('.card .chev')
        page.wait_for_timeout(200)

        # 위치 모달 = 보기 전용
        page.click('.locbtn')
        page.wait_for_timeout(400)
        m = page.evaluate("() => document.querySelector('.sheet-box').innerText")
        log.ok('보관 위치' in m, '위치 모달 열림')
        log.ok(not any(x in m for x in ['위치 저장', '사진 촬영', '사진 변경', '사진 삭제']), '위치 모달에 수정/사진 버튼 없음')
        log.ok(page.evaluate("() => !document.getElementById('locInput')"), '위치 입력칸 없음')
        page.screenshot(path='/workspace/.scratch/shots/3_member_loc.png')
        page.click('[data-act="closeModal"]')
        page.wait_for_timeout(250)

        # 행사 타임테이블 = 보기 + 완료 체크
        rows = open_tt(page)
        log.ok(rows > 0, '타임테이블 있는 행사 열기', rows)
        tt = page.evaluate("""() => ({
          addBtn: !!document.querySelector('[data-act=newTT]'),
          seedBtn: !!document.querySelector('[data-act=seedTT]'),
          editBtn: document.querySelectorAll('[data-act=editTT]').length,
          delBtn: document.querySelectorAll('[data-act=delTT]').length,
          checks: document.querySelectorAll('[data-act=ttDone]').length
        })""")
        log.ok(not tt['addBtn'], '＋ 일정 추가 없음')
        log.ok(not tt['seedBtn'], '예시 큐시트 버튼 없음')
        log.ok(tt['editBtn'] == 0 and tt['delBtn'] == 0, '일정 수정/삭제 없음', (tt['editBtn'], tt['delBtn']))
        log.ok(tt['checks'] > 0, '진행 완료 체크 토글 있음', tt['checks'])
        if not a.readonly:
            page.click('[data-act="ttDone"]')
            page.wait_for_timeout(400)
            log.ok(page.evaluate("() => !!document.querySelector('.ttrow.done')"), '부원이 진행 완료 체크 가능')
        page.screenshot(path='/workspace/.scratch/shots/4_member_tt.png')

        # 캘린더
        page.click('.tab[data-id="cal"]')
        page.wait_for_timeout(500)
        cal = page.evaluate("""() => ({
          newEv: document.querySelectorAll('[data-act=newEventOn]').length,
          editEv: document.querySelectorAll('[data-act=editEventFromCal]').length
        })""")
        log.ok(cal['newEv'] == 0, '캘린더 ＋ 새 행사 없음', cal['newEv'])
        log.ok(cal['editEv'] == 0, '캘린더 일정 수정 없음', cal['editEv'])
        page.screenshot(path='/workspace/.scratch/shots/5_member_cal.png')

        # 담당자 / 사용법(인수인계 탭을 대신함)
        page.click('.tab[data-id="people"]')
        page.wait_for_timeout(400)
        page.screenshot(path='/workspace/.scratch/shots/6_member_people.png')
        page.click('.tab[data-id="handoff"]')
        page.wait_for_timeout(400)
        ho = page.evaluate("""() => ({
          tabLabel: (document.querySelector('.tab[data-id=handoff] span')||{}).textContent,
          search: !!document.querySelector('#gq'),
          cards: document.querySelectorAll('[data-gcard]').length,
          add: document.querySelectorAll('[data-act=newGuide],[data-act=editGuide],[data-act=delGuide]').length,
          copy: !!document.querySelector('[data-act=copy]')
        })""")
        log.ok(ho['tabLabel'] == '사용법', '인수인계 탭이 「사용법」으로 바뀜', ho['tabLabel'])
        log.ok(ho['search'] and ho['cards'] > 0, '부원도 사용법 검색·목록을 읽을 수 있음', ho['cards'])
        log.ok(ho['add'] == 0, '부원에게 사용법 추가·수정·삭제 버튼 없음', ho['add'])
        log.ok(not ho['copy'], '사용법 탭에는 인수인계 복사 버튼 없음(관리>데이터로 이동)')
        page.screenshot(path='/workspace/.scratch/shots/7_member_guides.png')

        # ---------- 2) 관리자 PIN ----------
        print('\n[2] 🔒 관리자 → 7319')
        page.click('.tab[data-id="check"]')
        page.wait_for_timeout(300)
        page.click('[data-act="subTab"][data-v="gear"]')
        page.wait_for_timeout(300)
        page.click('#abadge')
        page.wait_for_timeout(400)
        log.ok(page.evaluate("() => document.getElementById('modal').classList.contains('on')"), 'PIN 모달 열림')
        log.ok(len(page.query_selector_all('[data-act="pinKey"]')) == 12, '숫자 키패드 12칸')
        page.screenshot(path='/workspace/.scratch/shots/8_pin_sheet.png')
        pin(page, '0000')
        page.wait_for_timeout(300)
        err = page.evaluate("() => document.getElementById('pinErr').textContent")
        log.ok('맞지 않' in err and not page.evaluate("() => window.__jbs.admin().on"), '틀린 PIN 거부', err)
        pin(page, '7319')
        page.wait_for_timeout(800)
        s = snap(page)
        log.ok(s['admin']['on'] is True, '7319로 관리자 열림', s['admin'])
        log.ok(s['abadge'].startswith('🔓'), '버튼 🔓 관리자로 바뀜', s['abadge'])
        log.ok('관리' in s['tabs'], '관리 탭 복구', s['tabs'])
        log.ok(s['hasAddItem'] and s['hasAddEvent'] and s['hasSel'], '추가·선택 버튼 복구',
               (s['hasAddItem'], s['hasAddEvent'], s['hasSel']))
        log.ok(s['addEventChip'], '칩바 ＋ 행사 복구')
        page.screenshot(path='/workspace/.scratch/shots/9_admin_home.png')

        # 카드 수정/삭제 + 다중 선택
        page.click('.card .chev')
        page.wait_for_timeout(400)
        more = page.evaluate("""() => {
          const el = document.querySelector('.card.open .more');
          return {edit: el.querySelectorAll('[data-act=editItem]').length,
                  del: el.querySelectorAll('[data-act=delItem]').length,
                  loc: el.querySelectorAll('[data-act=loc]').length,
                  reset: el.querySelectorAll('[data-act=resetOne]').length,
                  owner: el.querySelectorAll('[data-act=owner]').length};
        }""")
        log.ok(more['edit'] > 0 and more['del'] > 0 and more['reset'] > 0, '카드 수정/삭제/초기화 복구', more)
        log.ok(more['owner'] > 0, '담당 변경 칩 복구')
        page.screenshot(path='/workspace/.scratch/shots/10_admin_card.png')
        page.click('.card .chev')
        page.wait_for_timeout(200)
        page.click('[data-act="selMode"]')
        page.wait_for_timeout(400)
        sel = page.evaluate("""() => ({boxes: document.querySelectorAll('.cchk').length,
                                       bar: !!document.querySelector('.selbar')})""")
        log.ok(sel['boxes'] > 0 and sel['bar'], '다중 선택 모드 동작', sel['boxes'])
        page.screenshot(path='/workspace/.scratch/shots/11_admin_select.png')
        page.click('[data-act="selMode"]')
        page.wait_for_timeout(300)

        # ＋ 장비 추가 폼
        page.click('[data-act="newItemHere"]')
        page.wait_for_timeout(400)
        log.ok(page.evaluate("() => !!document.querySelector('form[data-form=item]')"), '＋ 장비 추가 폼 열림')
        page.click('[data-act="cancelEdit"]')
        page.wait_for_timeout(300)

        # 관리 탭 > 데이터
        page.click('.tab[data-id="mgmt"]')
        page.wait_for_timeout(500)
        log.ok(page.evaluate("() => !!document.querySelector('.seg')"), '관리 탭 열림')
        page.click('[data-act="mgmt"][data-id="data"]')
        page.wait_for_timeout(500)
        dt = page.evaluate("() => document.getElementById('main').innerText")
        log.ok('관리자 비밀번호' in dt and '비밀번호 변경' in dt, '관리 > 데이터에 비밀번호 변경 있음')
        page.screenshot(path='/workspace/.scratch/shots/12_admin_data.png')

        # 타임테이블 관리자 화면
        page.click('.tab[data-id="check"]')
        page.wait_for_timeout(300)
        page.click('[data-act="subTab"][data-v="tt"]')
        page.wait_for_timeout(400)
        tt2 = page.evaluate("""() => ({addBtn: !!document.querySelector('[data-act=newTT]'),
                                       editBtn: document.querySelectorAll('[data-act=editTT]').length})""")
        log.ok(tt2['addBtn'] and tt2['editBtn'] > 0, '관리자에겐 일정 추가/수정 복구', tt2)
        page.screenshot(path='/workspace/.scratch/shots/13_admin_tt.png')
        page.click('[data-act="subTab"][data-v="gear"]')
        page.wait_for_timeout(300)

        # ---------- 3) 다시 잠금 ----------
        print('\n[3] 잠금 전환')
        page.click('#abadge')
        page.wait_for_timeout(600)
        s = snap(page)
        log.ok(s['admin']['on'] is False, '버튼 눌러 다시 잠금', s['admin'])
        log.ok(s['abadge'].startswith('🔒'), '버튼 🔒로 복귀', s['abadge'])
        log.ok('관리' not in s['tabs'] and not s['hasAddItem'], '관리 기능 다시 숨김', s['tabs'])
        log.ok(not page.evaluate("() => !!localStorage.getItem('jbs:admin')"), 'localStorage 인증 해제')
        page.reload(wait_until='load')
        page.wait_for_timeout(2500)
        log.ok(snap(page)['admin']['on'] is False, '새로고침 후에도 잠금 유지')
        page.click('#abadge')
        page.wait_for_timeout(300)
        pin(page, '7319')
        page.wait_for_timeout(700)
        page.reload(wait_until='load')
        page.wait_for_timeout(2500)
        s = snap(page)
        log.ok(s['admin']['on'] is True and '관리' in s['tabs'], '관리자 인증은 새로고침 후에도 유지')

        # ---------- 4) 비밀번호 변경 → 클라우드 반영 ----------
        if not a.readonly:
            print('\n[4] 비밀번호 변경 (클라우드 방 반영)')
            page.click('.tab[data-id="mgmt"]')
            page.wait_for_timeout(400)
            page.click('[data-act="mgmt"][data-id="data"]')
            page.wait_for_timeout(500)
            page.fill('form[data-form="pinChange"] input[name="pin"]', '4821')
            page.fill('form[data-form="pinChange"] input[name="pin2"]', '4821')
            page.click('form[data-form="pinChange"] button[type="submit"]')
            page.wait_for_timeout(2500)
            row = cloud_get(a.room)
            got = (row or {}).get('data', {}).get('pin')
            log.ok(got == '4821', '클라우드 방 문서에 새 비밀번호 저장', got)
            log.ok(page.evaluate("() => window.__jbs.admin().pin") == '4821', '이 기기 비밀번호 갱신')

            # 다른 기기(새 컨텍스트)에서 새 비밀번호로 열기
            ctx2 = br.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR')
            p2 = ctx2.new_page()
            p2.goto(url, wait_until='load')
            p2.wait_for_timeout(2500)
            p2.click('#abadge')
            p2.wait_for_timeout(300)
            pin(p2, '7319')
            p2.wait_for_timeout(400)
            log.ok(p2.evaluate("() => !window.__jbs.admin().on"), '다른 기기: 기본 7319 거부')
            pin(p2, '4821')
            p2.wait_for_timeout(500)
            log.ok(p2.evaluate("() => window.__jbs.admin().on"), '다른 기기: 새 비밀번호로 열림')
            ctx2.close()
            # 원래 PIN으로 되돌려 두기
            page.click('.tab[data-id="check"]')
            page.wait_for_timeout(300)
            page.click('#abadge')
            page.wait_for_timeout(400)

        log.ok(not errs, '콘솔 에러 0', errs[:4])
        br.close()

    if httpd:
        httpd.shutdown()
    print('\n결과:', 'ALL PASS' if not log.fails else ('FAIL %d건' % len(log.fails)))
    for f in log.fails:
        print(' -', f)
    return 0 if not log.fails else 1


if __name__ == '__main__':
    import urllib.parse
    sys.exit(main())
