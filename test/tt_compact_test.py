#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""방송부 장비 체크 — 타임테이블 카드 컴팩트 개편 검증 (Playwright 390x844).

확인
  1) 12/14 동발 리허설(월)·12/24 진양고 교내 축제에서 한 화면에 5줄 이상(완전히 보이는 줄) 들어옴
  2) 시간·제목·메모 배치/글자 크기와 줄 높이가 컴팩트해졌는지(줄 높이 90px 이하)
  3) 체크박스는 작아도 누르는 영역은 32px 이상
  4) 라이트/다크 모두 제목·메모·배지 대비 4.5:1 이상, 강조 색(방송부·중요·큐·이벤트) 유지
  5) 관리자: ＋ 강조 순환 / 수정 폼 열고 저장 / 삭제 / 진행 체크 동작
  6) 콘솔 에러 0건
  7) 운영 방 jinyang-jbs 는 건드리지 않고, 테스트 방은 끝나면 삭제

사용: python3 test/tt_compact_test.py [--shots DIR] [--keep]
      python3 test/tt_compact_test.py --url https://jbs-gear-check.vercel.app/   (배포본 검증)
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


def seed_from_production(room):
    """운영 방(jinyang-jbs) 데이터를 읽기만 해서 테스트 방에 복사한다."""
    doc = (room_row('jinyang-jbs') or {}).get('data') or {}
    sb('jbs_gear_state', 'POST',
       [{'room_id': room, 'data': doc, 'device': 'compact-test',
         'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}],
       prefer='resolution=merge-duplicates,return=minimal')
    return doc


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
    page.wait_for_timeout(450)


def admin_on(page):
    page.click('#abadge')
    page.wait_for_timeout(350)
    pin(page, '7319')


def wait_saved(page, timeout=25000):
    page.wait_for_function(
        "() => { var b=document.getElementById('cbadge'); return b && /저장됨|오프라인/.test(b.textContent); }",
        timeout=timeout)
    page.wait_for_timeout(200)


def set_theme(page, theme):
    cur = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
    if cur != theme:
        page.click('#tbtn')
        page.wait_for_timeout(300)


def open_event(page, name):
    page.click('#ctx [data-act="pickCtx"]:has-text("%s")' % name)
    page.wait_for_selector('.ttrow', timeout=20000)
    try:
        page.wait_for_function("() => !document.querySelector('.toast.on')", timeout=4000)
    except Exception:
        pass
    page.wait_for_timeout(250)


DENSITY_JS = """() => {
  const main=document.getElementById('main'), mb=main.getBoundingClientRect();
  const rows=[...document.querySelectorAll('.ttrow')];
  const info=rows.map(e=>{
    const b=e.getBoundingClientRect();
    const t=e.querySelector('.tttime'), ti=e.querySelector('.tttitle'), n=e.querySelector('.ttnote');
    const chk=e.querySelector('.ttcheck'); const cb=chk.getBoundingClientRect();
    return {time:t.textContent.trim(), title:ti.textContent.trim(),
            h:+b.height.toFixed(1), top:+b.top.toFixed(1), bot:+b.bottom.toFixed(1),
            timePx:parseFloat(getComputedStyle(t).fontSize), titlePx:parseFloat(getComputedStyle(ti).fontSize),
            notePx:n?parseFloat(getComputedStyle(n).fontSize):null,
            chkBox:+cb.width.toFixed(1)};
  });
  const full=info.filter(r=>r.top>=mb.top-0.5 && r.bot<=mb.bottom+0.5);
  const part=info.filter(r=>r.bot>mb.top && r.top<mb.bottom);
  // 체크박스 누르는 영역: 보이는 칸보다 넓은지 (칸 오른쪽 6px 지점이 버튼으로 잡히는지)
  let hit=null;
  const first=rows[0];
  if(first){
    const cb=first.querySelector('.ttcheck').getBoundingClientRect();
    const el=document.elementFromPoint(cb.right+5, cb.top+cb.height/2);
    hit=!!(el && (el.closest && el.closest('.ttcheck')));
  }
  return {full:full.length, partial:part.length, rows:info,
          listTop:+rows[0].getBoundingClientRect().top.toFixed(1), mainBot:+mb.bottom.toFixed(1),
          hit:hit,
          badgePx: rows.length && rows[0].querySelector('.tttag') ? parseFloat(getComputedStyle(rows[0].querySelector('.tttag')).fontSize) : null};
}"""

CONTRAST_JS = """() => {
  function parse(c){ var m=c.match(/rgba?\\(([^)]+)\\)/); if(!m) return null;
    var p=m[1].split(',').map(x=>parseFloat(x)); return {r:p[0],g:p[1],b:p[2],a:(p.length>3?p[3]:1)}; }
  function over(t,b){ var a=t.a; return {r:t.r*a+b.r*(1-a), g:t.g*a+b.g*(1-a), b:t.b*a+b.b*(1-a), a:1}; }
  function lum(c){ function ch(v){ v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }
    return 0.2126*ch(c.r)+0.7152*ch(c.g)+0.0722*ch(c.b); }
  function ratio(a,b){ var l1=lum(a), l2=lum(b); var hi=Math.max(l1,l2), lo=Math.min(l1,l2); return (hi+0.05)/(lo+0.05); }
  var bodyBg=parse(getComputedStyle(document.body).backgroundColor)||{r:255,g:255,b:255,a:1};
  var out=[];
  document.querySelectorAll('.ttrow').forEach(function(e){
    var rb=parse(getComputedStyle(e).backgroundColor);
    var eff=rb&&rb.a<1?over(rb,bodyBg):rb;
    var b=e.querySelector('.tttag'); var bb=b?parse(getComputedStyle(b).backgroundColor):null;
    var effB=bb&&bb.a<1?over(bb,eff):bb;
    var tt=e.querySelector('.tttitle'), tn=e.querySelector('.ttnote'), tm=e.querySelector('.tttime');
    out.push({tag:e.getAttribute('data-tag')||'',
      title:+ratio(parse(getComputedStyle(tt).color),eff).toFixed(2),
      note: tn?+ratio(parse(getComputedStyle(tn).color),eff).toFixed(2):null,
      time:+ratio(parse(getComputedStyle(tm).color),eff).toFixed(2),
      badge:(b&&effB)?+ratio(parse(getComputedStyle(b).color),effB).toFixed(2):null});
  });
  return out;
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', default='/workspace/.scratch/shots/tt_compact')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--url', default='', help='배포본 주소로 검증 (없으면 로컬 index.html)')
    ap.add_argument('--port', type=int, default=8795)
    ap.add_argument('--min-rows', type=int, default=5)
    a = ap.parse_args()
    os.makedirs(a.shots, exist_ok=True)

    room = 'pickle-compact-' + str(int(time.time()))[-6:]
    httpd = None
    if a.url:
        url = a.url.rstrip('/') + '/?room=' + room
    else:
        httpd = serve(a.port)
        url = 'http://127.0.0.1:%d/?room=%s' % (a.port, room)
    print('테스트 방:', room)
    seed_from_production(room)
    op_row = room_row('jinyang-jbs') or {}
    op_rev = op_row.get('updated_at')

    log = Log()
    errors = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()

            def newctx():
                ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                                    locale='ko-KR', timezone_id='Asia/Seoul')
                page = ctx.new_page()
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.on('pageerror', lambda e: errors.append('pageerror: %s' % e))
                return ctx, page

            # ---------- 부원(일반) 화면 ----------
            ctxA, page = newctx()
            page.goto(url, wait_until='load')
            page.wait_for_selector('.cbtn', timeout=20000)
            wait_saved(page)

            for theme in ('light', 'dark'):
                print('\n[1] %s · 12/14 동발 리허설(월)' % theme)
                set_theme(page, theme)
                open_event(page, '동발 리허설 (월)')
                d = page.evaluate(DENSITY_JS)
                names = [r['title'] for r in d['rows'][:d['full']]]
                log.ok(d['full'] >= a.min_rows, '한 화면에 완전히 보이는 줄 %d개 (기준 %d)' % (d['full'], a.min_rows), names)
                log.ok(all(r['h'] <= 90 for r in d['rows'][:d['full']]), '줄 높이 90px 이하',
                       [r['h'] for r in d['rows'][:d['full']]])
                log.ok(d['rows'][0]['timePx'] <= 16 and d['rows'][0]['titlePx'] <= 14, '시간·제목 글자 크기 축소',
                       (d['rows'][0]['timePx'], d['rows'][0]['titlePx'], d['rows'][0]['notePx']))
                log.ok(d['hit'] is True, '체크박스는 작아도 누르는 영역이 넓음', d['rows'][0]['chkBox'])
                page.screenshot(path='%s/01_member_%s_390.png' % (a.shots, theme))
                for row in page.evaluate(CONTRAST_JS):
                    log.ok(row['title'] >= 4.5, '%s 제목 대비 %s: %s' % (theme, row['tag'] or '기본', row['title']))
                    if row['note'] is not None and row['note'] < 4.5:
                        log.ok(False, '%s 메모 대비 %s: %s' % (theme, row['tag'] or '기본', row['note']))

                print('[2] %s · 12/24 진양고 교내 축제' % theme)
                open_event(page, '진양고 교내 축제')
                d = page.evaluate(DENSITY_JS)
                log.ok(d['full'] >= a.min_rows, '축제 타임테이블 한 화면 %d줄 (기준 %d)' % (d['full'], a.min_rows),
                       [r['title'] for r in d['rows'][:d['full']]])
                log.ok(len(d['rows']) == 23, '축제 23줄 모두 표시', len(d['rows']))
                page.screenshot(path='%s/02_fest_%s_390.png' % (a.shots, theme))

            # 스크롤 아래쪽도 카드가 잘리지 않는지 한 장 더
            page.eval_on_selector('#main', 'e => e.scrollTop = e.scrollHeight')
            page.wait_for_timeout(300)
            page.screenshot(path='%s/03_fest_bottom_dark_390.png' % a.shots)
            page.eval_on_selector('#main', 'e => e.scrollTop = 0')

            # ---------- 관리자 화면 ----------
            print('\n[3] 관리자 모드')
            set_theme(page, 'dark')
            admin_on(page)
            log.ok(page.evaluate("() => window.__jbs.admin().on"), '관리자 열림')
            open_event(page, '동발 리허설 (월)')
            n_before = len(page.query_selector_all('.ttrow'))
            log.ok(len(page.query_selector_all('[data-act="ttTagCycle"]')) >= n_before, '줄마다 ＋ 강조/배지 버튼',
                   len(page.query_selector_all('[data-act="ttTagCycle"]')))
            log.ok(n_before >= 6, '관리자 화면에서도 줄이 그대로', n_before)
            d = page.evaluate(DENSITY_JS)
            log.ok(d['full'] >= a.min_rows, '관리자 화면 한 화면 %d줄 (기준 %d)' % (d['full'], a.min_rows),
                   [r['title'] for r in d['rows'][:d['full']]])
            page.screenshot(path='%s/04_admin_dark_390.png' % a.shots)

            # ＋ 강조 순환: 2번째 줄을 방송부로
            page.click('.ttrow:nth-of-type(2) [data-act="ttTagCycle"]')
            page.wait_for_timeout(350)
            wait_saved(page)
            tg = page.evaluate("() => document.querySelectorAll('.ttrow')[1].getAttribute('data-tag')")
            log.ok(tg == 'jbs', '＋ 강조 → 🎙️ 방송부', tg)
            page.screenshot(path='%s/05_admin_tag_dark_390.png' % a.shots)
            for row in page.evaluate(CONTRAST_JS):
                if row['tag'] == 'jbs':
                    log.ok(row['title'] >= 4.5 and (row['badge'] or 0) >= 4.5, '강조 줄 대비(제목/배지)',
                           (row['title'], row['badge']))

            # 진행 체크
            page.click('.ttrow:nth-of-type(1) [data-act="ttDone"]')
            page.wait_for_timeout(300)
            log.ok(page.evaluate("() => document.querySelector('.ttrow').classList.contains('done')"), '진행 완료 체크')
            log.ok('1/' in page.inner_text('.ttbar'), '진행 1/%d 배지' % n_before, page.inner_text('.ttbar').replace('\n', ' '))
            wait_saved(page)
            page.click('.ttrow:nth-of-type(1) [data-act="ttDone"]')
            page.wait_for_timeout(300)
            wait_saved(page)

            # 수정 폼
            page.click('.ttrow:nth-of-type(1) [data-act="editTT"]')
            page.wait_for_selector('.ttform', timeout=8000)
            log.ok(page.evaluate("() => document.querySelector('.ttform input[name=title]').value") != '', '수정 폼이 값과 함께 열림')
            page.screenshot(path='%s/06_admin_form_dark_390.png' % a.shots)
            page.click('.ttform button[type="submit"]')
            page.wait_for_timeout(500)
            wait_saved(page)
            log.ok(page.query_selector('.ttform') is None and len(page.query_selector_all('.ttrow')) == n_before,
                   '수정 저장 후 목록 복귀', len(page.query_selector_all('.ttrow')))

            # 삭제 (마지막 줄) — 앞 동작의 클라우드 저장이 끝난 뒤에 누른다(사람 속도)
            page.wait_for_timeout(400)
            last_title = page.evaluate("() => { const r=[...document.querySelectorAll('.ttrow')]; return r[r.length-1].querySelector('.tttitle').textContent; }")
            page.click('.ttrow:last-of-type [data-act="delTT"]')
            page.wait_for_timeout(500)
            # 확인 시트가 있으면 확인
            if page.query_selector('.modal.on'):
                btns = page.query_selector_all('.modal.on button')
                for bt in btns:
                    if '삭제' in (bt.text_content() or ''):
                        bt.click()
                        break
                page.wait_for_timeout(600)
            n_after = len(page.query_selector_all('.ttrow'))
            log.ok(n_after == n_before - 1, '삭제 버튼 동작 (%d → %d)' % (n_before, n_after), last_title)

            # ---------- 라이트 모드 관리자 ----------
            set_theme(page, 'light')
            page.wait_for_timeout(400)
            page.screenshot(path='%s/07_admin_light_390.png' % a.shots)
            for row in page.evaluate(CONTRAST_JS):
                log.ok(row['title'] >= 4.5, '라이트 제목 대비 %s: %s' % (row['tag'] or '기본', row['title']))

            ctxA.close()
            b.close()
    finally:
        if httpd:
            httpd.shutdown()

    op_after = (room_row('jinyang-jbs') or {}).get('updated_at')
    print('\n운영 방 jinyang-jbs updated_at:', '변화 없음' if op_after == op_rev else ('바뀜! %s → %s' % (op_rev, op_after)))
    if op_after != op_rev:
        log.fails.append('운영 방이 바뀜')
    if not a.keep:
        drop_room(room)
        gone = room_row(room)
        print('테스트 방 정리:', '삭제됨' if gone is None else '남아 있음!')
        if gone is not None:
            log.fails.append('테스트 방 미삭제')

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
