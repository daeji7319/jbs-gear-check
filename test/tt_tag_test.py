#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""방송부 장비 체크 — 타임테이블 강조 색(태그) 검증 (Playwright 390x844).

확인
  1) 부원 모드: 배지·틴트만 보이고 강조 전환 버튼·수정/삭제 없음
  2) 관리자 모드: '＋ 강조' 배지를 눌러 기본→방송부→중요·큐→이벤트→기본 순환
  3) 일정 수정 폼의 색 선택(4칩)으로 저장 → 새로고침 후 유지
  4) 라이트/다크 모두 배지·제목 대비 4.5:1 이상, 왼쪽 바 색 반영
  5) 클라우드(jbs_gear_state) 동기화·병합 후에도 tag 필드 유지 (다른 기기 추가와 병합)
  6) 콘솔 에러 0건
  7) 테스트 방은 끝나면 삭제 (운영 방 jinyang-jbs 는 건드리지 않음)

사용: python3 test/tt_tag_test.py [--shots browser/tt_tag]
"""
import argparse, functools, http.server, json, os, socketserver, sys, threading, time, urllib.parse, urllib.request
os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.scratch/root/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SB = 'https://etgliarqjycklufspmve.supabase.co/rest/v1/'
SB_KEY = 'sb_publishable_0XJMvXWklNfKZVHJwyCbqg_N0tiSvXB'
H = {'apikey': SB_KEY, 'Authorization': 'Bearer ' + SB_KEY, 'Content-Type': 'application/json'}


def sb(path, method='GET', body=None, prefer=None):
    h = dict(H)
    if prefer:
        h['Prefer'] = prefer
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    req = urllib.request.Request(SB + path, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode('utf-8')
    return json.loads(raw) if raw.strip() else None


def room_row(room):
    rows = sb('jbs_gear_state?room_id=eq.' + urllib.parse.quote(room) + '&select=data,updated_at')
    return rows[0] if rows else None


def drop_room(room):
    sb('jbs_gear_state?room_id=eq.' + urllib.parse.quote(room), 'DELETE')
    sb('jbs_gear_photos?room_id=eq.' + urllib.parse.quote(room), 'DELETE')


class Log:
    def __init__(self):
        self.fails = []

    def ok(self, cond, label, extra=''):
        print(('  PASS  ' if cond else '  FAIL  ') + label + (('  ' + str(extra)) if extra else ''))
        if not cond:
            self.fails.append(label)


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def pin(page, digits):
    for k in list(digits) + ['ok']:
        page.click('[data-act="pinKey"][data-v="%s"]' % k)
        page.wait_for_timeout(60)
    page.wait_for_timeout(500)


def admin_on(page):
    page.click('#abadge')
    page.wait_for_timeout(350)
    pin(page, '7319')


def wait_saved(page, timeout=25000):
    page.wait_for_function(
        "() => { var b=document.getElementById('cbadge'); return b && /저장됨/.test(b.textContent); }",
        timeout=timeout)
    page.wait_for_timeout(200)


def rows_info(page):
    return page.evaluate("""() => [...document.querySelectorAll('.ttrow')].map(e => {
      const b = e.querySelector('.tttag');
      return {
        time: (e.querySelector('.tttime')||{}).textContent || '',
        title: (e.querySelector('.tttitle')||{}).textContent || '',
        tag: e.getAttribute('data-tag') || '',
        badge: b ? b.textContent.trim() : '',
        badgeBtn: !!(b && b.tagName === 'BUTTON'),
        hasEdit: !!e.querySelector('[data-act="editTT"]'),
        bg: getComputedStyle(e).backgroundColor,
        border: getComputedStyle(e).borderTopColor,
        rail: getComputedStyle(e, '::before').backgroundColor,
        railW: getComputedStyle(e, '::before').width,
        titleColor: getComputedStyle(e.querySelector('.tttitle')).color,
        badgeColor: b ? getComputedStyle(b).color : '',
        badgeBg: b ? getComputedStyle(b).backgroundColor : '',
        badgeBd: b ? getComputedStyle(b).borderTopColor : ''
      };
    })""")


CONTRAST_JS = """() => {
  function parse(c){
    var m = c.match(/rgba?\\(([^)]+)\\)/); if(!m) return null;
    var p = m[1].split(',').map(function(x){ return parseFloat(x); });
    return {r:p[0], g:p[1], b:p[2], a:(p.length>3?p[3]:1)};
  }
  function over(top, bot){
    var a = top.a;
    return {r: top.r*a + bot.r*(1-a), g: top.g*a + bot.g*(1-a), b: top.b*a + bot.b*(1-a), a:1};
  }
  function lum(c){
    function ch(v){ v/=255; return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }
    return 0.2126*ch(c.r) + 0.7152*ch(c.g) + 0.0722*ch(c.b);
  }
  function ratio(a, b){
    var l1 = lum(a), l2 = lum(b);
    var hi = Math.max(l1,l2), lo = Math.min(l1,l2);
    return (hi+0.05)/(lo+0.05);
  }
  var bodyBg = parse(getComputedStyle(document.body).backgroundColor) || {r:255,g:255,b:255,a:1};
  var out = [];
  document.querySelectorAll('.ttrow').forEach(function(e, i){
    var rowBg = parse(getComputedStyle(e).backgroundColor);
    var eff = rowBg && rowBg.a < 1 ? over(rowBg, bodyBg) : rowBg;
    var b = e.querySelector('.tttag');
    var bb = b ? parse(getComputedStyle(b).backgroundColor) : null;
    var effBadge = bb && bb.a < 1 ? over(bb, eff) : bb;
    var title = parse(getComputedStyle(e.querySelector('.tttitle')).color);
    var badgeInk = b ? parse(getComputedStyle(b).color) : null;
    out.push({
      tag: e.getAttribute('data-tag') || '',
      effBg: [Math.round(eff.r), Math.round(eff.g), Math.round(eff.b)].join(','),
      titleRatio: +ratio(title, eff).toFixed(2),
      badgeRatio: (badgeInk && effBadge) ? +ratio(badgeInk, effBadge).toFixed(2) : null
    });
  });
  return out;
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', default='/workspace/.scratch/shots/tt_tag')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--url', default='', help='배포본 주소로 검증 (없으면 로컬 index.html)')
    ap.add_argument('--port', type=int, default=8791)
    a = ap.parse_args()
    os.makedirs(a.shots, exist_ok=True)

    room = 'pickle-tag-' + str(int(time.time()))[-6:]
    httpd = None
    if a.url:
        url = a.url.rstrip('/') + '/?room=' + room
    else:
        httpd = serve(a.port)
        url = 'http://127.0.0.1:%d/?room=%s' % (a.port, room)
    print('테스트 방:', room)
    op_row = room_row('jinyang-jbs') or {}
    op_rev = op_row.get('updated_at')

    log = Log()
    errors = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()

            def newctx():
                ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
                page = ctx.new_page()
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.on('pageerror', lambda e: errors.append('pageerror: %s' % e))
                return ctx, page

            ctxA, page = newctx()
            page.goto(url, wait_until='load')
            page.wait_for_selector('.cbtn', timeout=20000)
            wait_saved(page)
            page.click('#ctx [data-act="pickCtx"]:has-text("진양고 교내 축제")')
            page.wait_for_selector('.ttrow', timeout=15000)
            page.wait_for_timeout(400)

            # ---------- 1) 부원 모드 ----------
            print('\n[1] 부원 모드')
            r = rows_info(page)
            log.ok(len(r) == 3, '예시 타임테이블 3줄', len(r))
            log.ok(all(x['tag'] == '' for x in r), '기본값: 태그 없는 예전 데이터가 그대로 보임')
            log.ok(page.query_selector_all('[data-act="ttTagCycle"]') == [], '부원에게 강조 전환 버튼 없음')
            log.ok(page.query_selector_all('.tttag') == [], '부원: 태그 없을 때 배지도 없음(깔끔)')
            log.ok(not any(x['hasEdit'] for x in r), '부원에게 수정 버튼 없음')
            page.screenshot(path='%s/01_member_light.png' % a.shots)

            # ---------- 2) 관리자: 배지 순환 ----------
            print('\n[2] 관리자 모드 강조 배지 순환')
            admin_on(page)
            log.ok(page.evaluate("() => window.__jbs.admin().on"), '7319로 관리자 열림')
            log.ok(len(page.query_selector_all('[data-act="ttTagCycle"]')) == 3, "각 줄에 '＋ 강조' 버튼", len(page.query_selector_all('[data-act="ttTagCycle"]')))
            page.screenshot(path='%s/02_admin_light.png' % a.shots)

            def cycle(i, times):
                for _ in range(times):
                    page.click('.ttrow:nth-of-type(%d) [data-act="ttTagCycle"]' % (i + 1))
                    page.wait_for_timeout(220)

            cycle(0, 1)
            s = rows_info(page)
            log.ok(s[0]['tag'] == 'jbs' and '방송부' in s[0]['badge'], '1번째: 눌러서 🎙️ 방송부', (s[0]['tag'], s[0]['badge']))
            cycle(0, 1)
            log.ok(rows_info(page)[0]['tag'] == 'cue', '다시 눌러 📌 중요·큐')
            cycle(0, 1)
            log.ok(rows_info(page)[0]['tag'] == 'event', '다시 눌러 🎉 이벤트')
            cycle(0, 1)
            log.ok(rows_info(page)[0]['tag'] == '', '한 번 더: 강조 해제(기본)')
            cycle(0, 1)  # jbs 로 두기
            cycle(1, 2)  # cue
            cycle(2, 3)  # event
            s = rows_info(page)
            log.ok([x['tag'] for x in s] == ['jbs', 'cue', 'event'], '세 줄에 방송부·중요·큐·이벤트 지정', [x['tag'] for x in s])
            log.ok(all(x['badgeBtn'] for x in s), '관리자: 배지를 다시 눌러 바꿀 수 있음')
            log.ok(s[0]['railW'] == '4px' and s[0]['rail'] != 'rgba(0, 0, 0, 0)', '왼쪽 포인트 바 색 적용', (s[0]['railW'], s[0]['rail']))
            page.screenshot(path='%s/03_admin_tagged_light.png' % a.shots)

            # 진행 완료를 켜도 강조 색이 유지되는지 (체크는 초록, 왼쪽 바는 태그 색)
            page.click('.ttrow:nth-of-type(1) [data-act="ttDone"]')
            page.wait_for_timeout(300)
            d = page.evaluate(
                "() => { var e=document.querySelector('.ttrow');"
                "return {done:e.classList.contains('done'), tag:e.getAttribute('data-tag'),"
                "rail:getComputedStyle(e,'::before').backgroundColor,"
                "check:getComputedStyle(e.querySelector('.ttcheck')).backgroundColor}; }")
            log.ok(d['done'] and d['tag'] == 'jbs' and d['rail'] == 'rgb(124, 58, 237)', '진행 완료 표시 후에도 강조 색 유지', d)
            page.screenshot(path='%s/03b_admin_done_light.png' % a.shots)
            page.click('.ttrow:nth-of-type(1) [data-act="ttDone"]')
            page.wait_for_timeout(300)

            # ---------- 3) 대비 ----------
            print('\n[3] 라이트 모드 대비')
            for row in page.evaluate(CONTRAST_JS):
                log.ok(row['titleRatio'] >= 4.5, '제목 대비 %s: %s' % (row['tag'] or '기본', row['titleRatio']))
                if row['badgeRatio']:
                    log.ok(row['badgeRatio'] >= 4.5, '배지 대비 %s: %s' % (row['tag'], row['badgeRatio']))

            # ---------- 4) 수정 폼으로 강조 저장 ----------
            print('\n[4] 수정 폼 색 선택')
            page.click('.ttrow:nth-of-type(1) [data-act="editTT"]')
            page.wait_for_selector('.ttform')
            log.ok(len(page.query_selector_all('.ttform .tagchip')) == 4, '색 선택 4칩', len(page.query_selector_all('.ttform .tagchip')))
            onchip = page.evaluate("() => (document.querySelector('.ttform .tagchip.on')||{}).textContent")
            log.ok('방송부' in (onchip or ''), '현재 색(방송부)이 선택돼 있음', onchip)
            page.screenshot(path='%s/04_form_light.png' % a.shots)
            page.click('.ttform .tagchip[data-v="cue"]')
            page.wait_for_timeout(150)
            page.click('.ttform .tagchip[data-v="jbs"]')
            page.wait_for_timeout(150)
            log.ok(page.evaluate("() => document.querySelector('.ttform input[name=tag]').value") == 'jbs', '칩 선택이 hidden 값에 반영')
            page.click('.ttform button[type="submit"]')
            page.wait_for_timeout(500)
            log.ok(rows_info(page)[0]['tag'] == 'jbs', '칩으로 고른 색으로 저장')

            # ---------- 5) 새로고침 유지 ----------
            print('\n[5] 새로고침 후 유지')
            page.reload(wait_until='load')
            page.wait_for_selector('.cbtn', timeout=20000)
            wait_saved(page)
            page.click('#ctx [data-act="pickCtx"]:has-text("진양고 교내 축제")')
            page.wait_for_selector('.ttrow', timeout=15000)
            page.wait_for_timeout(400)
            s = rows_info(page)
            log.ok([x['tag'] for x in s] == ['jbs', 'cue', 'event'], '새로고침 후에도 방송부·중요·큐·이벤트 유지', [x['tag'] for x in s])
            log.ok([x['badge'] for x in s][0].startswith('🎙️'), '배지 문구 유지', s[0]['badge'])
            log.ok(page.evaluate("() => window.__jbs.admin().on"), '관리자 인증도 이 기기에 유지')

            # ---------- 6) 클라우드 ----------
            print('\n[6] 클라우드 동기화')
            wait_saved(page)
            row = room_row(room)
            tt = ((row or {}).get('data') or {}).get('tt', {}).get('e-fest', [])
            log.ok([x.get('tag', '') for x in tt] == ['jbs', 'cue', 'event'], '클라우드 tt[e-fest] 에 tag 저장', [(x.get('title'), x.get('tag')) for x in tt])

            # ---------- 7) 다크 모드 ----------
            print('\n[7] 다크 모드')
            page.click('#tbtn')
            page.wait_for_timeout(400)
            log.ok(page.evaluate("() => document.documentElement.getAttribute('data-theme')") == 'dark', '다크 모드 전환')
            page.screenshot(path='%s/05_admin_tagged_dark.png' % a.shots)
            for row in page.evaluate(CONTRAST_JS):
                log.ok(row['titleRatio'] >= 4.5, '다크 제목 대비 %s: %s' % (row['tag'] or '기본', row['titleRatio']))
                if row['badgeRatio']:
                    log.ok(row['badgeRatio'] >= 4.5, '다크 배지 대비 %s: %s' % (row['tag'], row['badgeRatio']))
            page.screenshot(path='%s/06_form_light.png' % a.shots)
            page.click('#tbtn')
            page.wait_for_timeout(300)

            # ---------- 8) 다른 기기(부원) ----------
            print('\n[8] 다른 기기에서 보기')
            ctxB, pageB = newctx()
            pageB.goto(url, wait_until='load')
            pageB.wait_for_selector('.cbtn', timeout=20000)
            wait_saved(pageB)
            pageB.click('#ctx [data-act="pickCtx"]:has-text("진양고 교내 축제")')
            pageB.wait_for_selector('.ttrow', timeout=15000)
            pageB.wait_for_timeout(400)
            sB = rows_info(pageB)
            log.ok([x['tag'] for x in sB] == ['jbs', 'cue', 'event'], '다른 기기에도 강조 색 그대로', [x['tag'] for x in sB])
            log.ok(not any(x['badgeBtn'] for x in sB), '다른 기기(부원): 배지는 읽기 전용(버튼 아님)')
            log.ok(not any(x['hasEdit'] for x in sB), '다른 기기(부원): 수정 잠김')
            pageB.screenshot(path='%s/07_other_device.png' % a.shots)

            # 부원이 진행 완료를 켜도 태그가 지워지지 않는지
            pageB.click('.ttrow:nth-of-type(2) [data-act="ttDone"]')
            pageB.wait_for_timeout(600)
            wait_saved(pageB)
            log.ok(rows_info(pageB)[1]['tag'] == 'cue', '부원이 진행 체크해도 태그 유지', rows_info(pageB)[1]['tag'])
            pageB.click('.ttrow:nth-of-type(2) [data-act="ttDone"]')
            pageB.wait_for_timeout(500)

            # B에서 관리자로 일정 추가(태그 포함) → A와 병합
            admin_on(pageB)
            pageB.click('[data-act="newTT"]')
            pageB.wait_for_selector('.ttform')
            pageB.fill('.ttform input[name="start"]', '16:15')
            pageB.fill('.ttform input[name="title"]', '해산 · 장비 철수')
            pageB.click('.ttform .tagchip[data-v="jbs"]')
            pageB.click('.ttform button[type="submit"]')
            pageB.wait_for_timeout(800)
            wait_saved(pageB)
            row = room_row(room)
            tt = ((row or {}).get('data') or {}).get('tt', {}).get('e-fest', [])
            log.ok(len(tt) == 4 and tt[-1].get('tag') == 'jbs', 'B에서 추가한 줄도 jbs 태그로 클라우드에 저장', [(x.get('title'), x.get('tag')) for x in tt])

            print('\n[9] A 기기 병합 후 태그 유지')
            page.evaluate("() => window.__jbs.pull()")
            page.wait_for_timeout(1500)
            s = rows_info(page)
            log.ok(len(s) == 4, 'A에 B가 추가한 줄이 들어옴', len(s))
            log.ok([x['tag'] for x in s] == ['jbs', 'cue', 'event', 'jbs'], '병합 후에도 기존 태그 유지', [x['tag'] for x in s])
            page.screenshot(path='%s/08_merged_light.png' % a.shots)

            # ---------- 10) 현황 텍스트 ----------
            txt = page.evaluate("() => window.__jbs ? 1 : 0")
            log.ok(txt == 1, '앱 상태 훅 정상')

            ctxA.close()
            ctxB.close()
            b.close()
    finally:
        if httpd:
            httpd.shutdown()

    op_after = (room_row('jinyang-jbs') or {}).get('updated_at')
    if not a.keep:
        drop_room(room)
        gone = room_row(room)
        print('\n테스트 방 정리:', '삭제됨' if gone is None else '남아 있음!')
        if gone is not None:
            log.fails.append('테스트 방 미삭제')
    print('운영 방 jinyang-jbs updated_at 변화:', '없음' if op_after == op_rev else ('바뀜! %s → %s' % (op_rev, op_after)))
    if op_after != op_rev:
        log.fails.append('운영 방이 바뀜')

    print('\n콘솔 에러 %d건' % len(errors))
    for e in errors[:10]:
        print('  ERR', e)
    if errors:
        log.fails.append('콘솔 에러')
    print('\n결과:', 'PASS' if not log.fails else 'FAIL')
    for f in log.fails:
        print('  -', f)
    return 0 if not log.fails else 1


if __name__ == '__main__':
    sys.exit(main())
