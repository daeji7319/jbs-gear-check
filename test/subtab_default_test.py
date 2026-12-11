#!/usr/bin/env python3
"""행사 선택 시 서브탭(🕒 타임테이블 우선) + 라이트/다크 테마 가독성 검증.

사용: python3 test/subtab_default_test.py              (로컬 index.html)
      python3 test/subtab_default_test.py --url <배포주소>
"""
import argparse, functools, http.server, json, os, socketserver, threading, time
os.environ.setdefault('LD_LIBRARY_PATH', '/workspace/.scratch/root/usr/lib/x86_64-linux-gnu')
from playwright.sync_api import sync_playwright

ROOT = __file__.rsplit('/test/', 1)[0]
SHOTS = '/workspace/.scratch/shots'


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def parse(c):
    parts = [x.strip() for x in c.replace('rgba(', '').replace('rgb(', '').replace(')', '').split(',')]
    rgb = [int(float(x)) for x in parts[:3]]
    alpha = float(parts[3]) if len(parts) > 3 else 1.0
    return rgb, alpha


def hexrgb(h):
    h = h.lstrip('#')
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def blend(fg, bg):
    (f, a), (b, _) = parse(fg), parse(bg)
    return [int(round(f[i] * a + b[i] * (1 - a))) for i in range(3)]


def lum(rgb):
    v = [int(x) / 255.0 for x in rgb]
    f = [(c / 12.92) if c <= 0.03928 else (((c + 0.055) / 1.055) ** 2.4) for c in v]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contrast(fg, bg, over=None):
    fg_rgb, fg_a = parse(fg)
    bg_rgb, bg_a = parse(bg)
    base = parse(over)[0] if over else [255, 255, 255]
    bg_eff = [int(round(bg_rgb[i] * bg_a + base[i] * (1 - bg_a))) for i in range(3)]
    fg_eff = [int(round(fg_rgb[i] * fg_a + bg_eff[i] * (1 - fg_a))) for i in range(3)]
    a, b = lum(fg_eff), lum(bg_eff)
    hi, lo = max(a, b), min(a, b)
    return round((hi + 0.05) / (lo + 0.05), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default='')
    ap.add_argument('--room', default='jbs-subtab-' + str(int(time.time())))
    ap.add_argument('--port', type=int, default=8769)
    a = ap.parse_args()
    httpd = None if a.url else serve(a.port)
    url = a.url or ('http://127.0.0.1:%d/index.html?room=%s' % (a.port, a.room))
    print('URL:', url)

    seed = {
        'jbs:cats': [{'id': 'c-etc', 'name': '기타'}],
        'jbs:people': [],
        'jbs:items': [
            {'id': 'i1', 'name': '테스트 무선1', 'cat': 'c-etc', 'owner': '', 'qty': 1, 'loc': ''},
            {'id': 'i2', 'name': '테스트 무선2', 'cat': 'c-etc', 'owner': '', 'qty': 1, 'loc': ''},
        ],
        'jbs:events': [
            {'id': 'e1', 'name': '테스트 행사1', 'date': '2026-12-20'},
            {'id': 'e2', 'name': '테스트 행사2', 'date': '2026-12-24'},
        ],
        'jbs:active': 'e1',
        'jbs:mode': 'all',
        'jbs:tt:e1': [
            {'id': 't1', 'start': '09:00', 'end': '09:20', 'title': '개회식', 'note': '', 'done': False},
            {'id': 't2', 'start': '09:30', 'end': '10:00', 'title': '리허설', 'note': '', 'done': False},
        ],
        'jbs:tt:e2': [],
        'jbs:chk:e1:i1': {'pre': 'none', 'post': 'wait', 'tags': [], 'memo': '', 'owner': '', 'off': False},
        'jbs:chk:e1:i2': {'pre': 'none', 'post': 'wait', 'tags': [], 'memo': '', 'owner': '', 'off': False},
    }
    # 첫 로드에서만 시드 (새로고침 시 앱이 저장한 상태 유지 → 초기 행사 진입 검증)
    init = ("(() => { if(sessionStorage.getItem('__seeded')) return; const s = %s;"
            " for (const k in s) localStorage.setItem(k, JSON.stringify(s[k]));"
            " localStorage.removeItem('jbs:admin'); localStorage.removeItem('jbs:theme');"
            " sessionStorage.setItem('__seeded','1'); })();"
            % json.dumps(seed, ensure_ascii=False))

    fails = []

    def ok(cond, label, extra=''):
        print(('  PASS  ' if cond else '  FAIL  ') + label + (('  ' + str(extra)) if extra else ''))
        if not cond:
            fails.append(label)

    def state(page):
        return page.evaluate("""() => {
          const bar = document.querySelector('.ttbar');
          const btns = bar ? [...bar.querySelectorAll('button')].map(b => ({
            v: b.getAttribute('data-v'), on: b.classList.contains('on'),
            t: b.textContent.trim().replace(/\\s+/g, ' ')})) : [];
          return {
            bar: btns,
            tt: !!document.querySelector('.ttsum'),
            empty: (document.querySelector('.empty') || {}).innerText || '',
            rows: document.querySelectorAll('.ttrow').length,
            cards: document.querySelectorAll('.card').length,
            preToggles: document.querySelectorAll('[data-act=pre]').length,
            allOn: !!document.querySelector('#ctx [data-act=useAll].on'),
            theme: window.__jbs.theme()
          };
        }""")

    def palette(page):
        return page.evaluate("""() => {
          const cs = el => el ? getComputedStyle(el) : null;
          const g = (sel, prop) => { const e = document.querySelector(sel); return e ? cs(e)[prop] : null; };
          return {
            attr: document.documentElement.getAttribute('data-theme'),
            scheme: getComputedStyle(document.documentElement).colorScheme,
            meta: (document.getElementById('themeColor') || {}).content,
            btn: (document.getElementById('tbtn') || {}).textContent,
            bodyBg: g('body', 'backgroundColor'), bodyFg: g('body', 'color'),
            hdrBg: g('.hdr', 'backgroundColor'),
            cardBg: g('.card', 'backgroundColor'), cardBd: g('.card', 'borderTopColor'),
            titleFg: g('.c-name h3', 'color'), subFg: g('.c-sub', 'color'),
            tglBg: g('.tgl', 'backgroundColor'), tglBd: g('.tgl', 'borderTopColor'), tglFg: g('.tgl', 'color'),
            chipBg: g('.ctx .cbtn:not(.on)', 'backgroundColor'), chipFg: g('.ctx .cbtn:not(.on)', 'color'),
            chipOnBg: g('.ctx .cbtn.on', 'backgroundColor'), chipOnFg: g('.ctx .cbtn.on', 'color'),
            tabFg: g('.tab.on', 'color'), tabBg: g('.tab.on', 'backgroundColor'),
            inBg: g('.memo', 'backgroundColor'), inBd: g('.memo', 'borderTopColor'),
            bodyBgVar: cs(document.body).backgroundColor,
            btnVar: getComputedStyle(document.documentElement).getPropertyValue('--btn').trim(),
            btnInkVar: getComputedStyle(document.documentElement).getPropertyValue('--btn-ink').trim(),
            inBgVar: getComputedStyle(document.documentElement).getPropertyValue('--in-bg').trim(),
            inBdVar: getComputedStyle(document.documentElement).getPropertyValue('--in-bd').trim(),
            ph: getComputedStyle(document.documentElement).getPropertyValue('--ph').trim()
          };
        }""")

    with sync_playwright() as p:
        br = p.chromium.launch()

        # ================= 라이트 =================
        ctx = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                             locale='ko-KR', timezone_id='Asia/Seoul', color_scheme='light')
        ctx.add_init_script(init)
        page = ctx.new_page()
        errs = []
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append(str(e)))
        page.goto(url, wait_until='load')
        page.wait_for_timeout(2500)

        print('\n[1] 라이트 기본 화면')
        s = state(page)
        ok(s['cards'] > 0 and not s['bar'], '전체 장비 = 장비 목록만, 서브탭 없음', (s['cards'], len(s['bar'])))
        ok(s['preToggles'] > 0, '점검 토글 표시', s['preToggles'])
        ok(s['theme']['mode'] == 'light', '시스템 라이트 → 라이트 테마', s['theme'])
        page.screenshot(path=SHOTS + '/theme_1_light_all.png')

        print('\n[2] 행사 칩 선택 → 타임테이블 먼저')
        page.click('#ctx [data-act=pickCtx][data-id="e1"]')
        page.wait_for_timeout(700)
        s = state(page)
        ok([b['v'] for b in s['bar']] == ['tt', 'gear'], '서브탭 순서 = 타임테이블 | 장비 체크',
           [b['v'] for b in s['bar']])
        ok(s['bar'][0]['on'], '첫 탭이 선택됨(타임테이블)', s['bar'])
        ok('타임테이블' in s['bar'][0]['t'], '첫 탭 라벨 = 🕒 타임테이블', s['bar'][0]['t'])
        ok(s['tt'] and s['rows'] == 2, '타임테이블 내용이 먼저 보임', (s['tt'], s['rows']))
        ok(s['preToggles'] == 0, '장비 체크 목록은 숨김', s['preToggles'])
        page.screenshot(path=SHOTS + '/theme_2_light_event_tt.png')

        print('\n[3] 장비 체크 탭 전환')
        page.click('[data-act=subTab][data-v="gear"]')
        page.wait_for_timeout(500)
        s = state(page)
        ok(s['preToggles'] == 2 and not s['tt'] and s['rows'] == 0, '장비 체크로 전환됨',
           (s['preToggles'], s['tt'], s['rows']))
        ok([b['v'] for b in s['bar']] == ['tt', 'gear'] and s['bar'][1]['on'],
           '전환 후에도 순서 유지, 두 번째 탭 선택', s['bar'])
        page.screenshot(path=SHOTS + '/theme_3_light_gear.png')

        print('\n[4] 다른 행사 칩(타임테이블 없음) 선택')
        page.click('#ctx [data-act=pickCtx][data-id="e2"]')
        page.wait_for_timeout(700)
        s = state(page)
        ok(s['bar'] and s['bar'][0]['on'], '새 행사도 타임테이블 탭이 선택', s['bar'])
        ok('타임테이블' in s['empty'], '빈 타임테이블 안내 표시', s['empty'][:40])

        print('\n[5] 전체 장비로 돌아가기')
        page.click('#ctx [data-act=useAll]')
        page.wait_for_timeout(500)
        s = state(page)
        ok(s['cards'] > 0 and not s['bar'], '전체 장비 = 장비 목록만', (s['cards'], len(s['bar'])))

        print('\n[6] 캘린더에서 행사 열기')
        page.click('#ctx [data-act=pickCtx][data-id="e1"]')
        page.wait_for_timeout(600)
        page.click('[data-act=subTab][data-v="gear"]')
        page.wait_for_timeout(400)
        page.click('.tab[data-id="cal"]')
        page.wait_for_timeout(600)
        page.click('[data-act=calDay][data-id="2026-12-20"]')
        page.wait_for_timeout(500)
        page.click('[data-act=openEvent][data-id="e1"]')
        page.wait_for_timeout(800)
        s = state(page)
        ok(s['tt'] and s['rows'] == 2 and s['bar'][0]['on'], '캘린더에서 열어도 타임테이블 먼저',
           (s['tt'], s['rows'], s['bar']))

        print('\n[7] 새로고침(행사 모드 유지) → 타임테이블 먼저')
        page.reload(wait_until='load')
        page.wait_for_timeout(2500)
        s = state(page)
        ok(s['bar'] and s['bar'][0]['on'] and s['tt'], '초기 행사 진입도 타임테이블 먼저',
           (s['bar'], s['tt']))

        print('\n[8] 라이트 대비·콘솔')
        page.click('#ctx [data-act=useAll]')
        page.wait_for_timeout(500)
        lt = palette(page)
        ok(lt['attr'] == 'light' and lt['scheme'] == 'light', 'data-theme=light / color-scheme light',
           (lt['attr'], lt['scheme']))
        ok(lum(parse(lt['bodyBg'])[0]) > 0.85, '배경 #F5F7FA', lt['bodyBg'])
        ok(lum(parse(lt['cardBg'])[0]) > 0.95, '카드 순백', lt['cardBg'])
        ok(contrast(lt['bodyFg'], lt['bodyBg']) >= 10, '본문 대비 ≥10', contrast(lt['bodyFg'], lt['bodyBg']))
        ok(contrast(lt['subFg'], lt['cardBg']) >= 4.5, '보조 글씨 대비 ≥4.5', contrast(lt['subFg'], lt['cardBg']))
        ok(lt['meta'] == '#F5F7FA', 'theme-color 라이트', lt['meta'])
        ok(lt['btn'] == '🌙', '토글 아이콘 🌙', lt['btn'])
        ok(len(errs) == 0, '라이트 콘솔 에러 0', errs[:5])
        ctx.close()

        # ================= 다크 =================
        print('\n[9] 시스템 다크모드 → 다크 테마')
        dctx = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                              locale='ko-KR', timezone_id='Asia/Seoul', color_scheme='dark')
        dctx.add_init_script(init)
        dpage = dctx.new_page()
        derrs = []
        dpage.on('console', lambda m: derrs.append(m.text) if m.type == 'error' else None)
        dpage.on('pageerror', lambda e: derrs.append(str(e)))
        dpage.goto(url, wait_until='load')
        dpage.wait_for_timeout(2500)
        dk = palette(dpage)
        ok(dk['attr'] == 'dark' and dk['scheme'] == 'dark', 'data-theme=dark / color-scheme dark',
           (dk['attr'], dk['scheme']))
        ok(dk['bodyBg'] == 'rgb(15, 23, 42)', '배경 #0F172A', dk['bodyBg'])
        ok(dk['cardBg'] == 'rgb(30, 41, 59)', '카드 #1E293B', dk['cardBg'])
        ok(dk['cardBd'] == 'rgb(71, 85, 105)', '테두리 #475569', dk['cardBd'])
        ok(dk['hdrBg'] == 'rgb(30, 41, 59)', '헤더 = 카드색(구분)', dk['hdrBg'])
        ok(dk['tglBg'] == 'rgb(38, 51, 72)', '카드 내 서브 박스 #263348', dk['tglBg'])
        ok(dk['inBgVar'] == '#0F172A' and dk['inBdVar'] == '#64748B',
           '입력창 토큰 #0F172A / 테두리 #64748B', (dk['inBgVar'], dk['inBdVar']))
        ok(dk['ph'] == '#94A3B8', 'placeholder #94A3B8', dk['ph'])
        ok(contrast(dk['bodyFg'], dk['cardBg']) >= 12, '카드 위 글씨 대비 ≥12',
           contrast(dk['bodyFg'], dk['cardBg']))
        ok(contrast(dk['titleFg'], dk['cardBg']) >= 12, '장비명 대비 ≥12',
           contrast(dk['titleFg'], dk['cardBg']))
        ok(contrast(dk['subFg'], dk['cardBg']) >= 7, '보조 글씨 대비 ≥7',
           contrast(dk['subFg'], dk['cardBg']))
        ok(contrast(dk['tglFg'], dk['tglBg']) >= 7, '서브 박스 글씨 대비 ≥7',
           contrast(dk['tglFg'], dk['tglBg']))
        ok(contrast(dk['chipFg'], dk['chipBg']) >= 7, '칩 글씨 대비 ≥7',
           contrast(dk['chipFg'], dk['chipBg']))
        ok(contrast(dk['chipOnFg'], dk['chipOnBg'], over=dk['bodyBg']) >= 4.5, '활성 칩 대비 ≥4.5',
           contrast(dk['chipOnFg'], dk['chipOnBg'], over=dk['bodyBg']))
        ok(contrast('rgb(%d,%d,%d)' % tuple(hexrgb(dk['btnInkVar'])),
                    'rgb(%d,%d,%d)' % tuple(hexrgb(dk['btnVar']))) >= 4.5,
           '주요 버튼 글씨 대비 ≥4.5',
           contrast('rgb(%d,%d,%d)' % tuple(hexrgb(dk['btnInkVar'])), 'rgb(%d,%d,%d)' % tuple(hexrgb(dk['btnVar']))))
        ok(dk['meta'] == '#0F172A', 'theme-color 다크', dk['meta'])
        ok(dk['btn'] == '☀️', '토글 아이콘 ☀️', dk['btn'])
        dpage.click('.card .chev')
        dpage.wait_for_timeout(400)
        memo = dpage.evaluate("""() => {
          const m = document.querySelector('.card.open .memo');
          if(!m) return null;
          const cs = getComputedStyle(m);
          return {bg: cs.backgroundColor, bd: cs.borderTopColor, fg: cs.color};
        }""")
        ok(memo and memo['bg'] == 'rgb(15, 23, 42)' and memo['bd'] == 'rgb(100, 116, 139)',
           '메모 입력칸 #0F172A / #64748B', memo)
        ok(memo and contrast(memo['fg'], memo['bg']) >= 12, '입력 글씨 대비 ≥12',
           memo and contrast(memo['fg'], memo['bg']))
        dpage.click('.card .chev')
        dpage.wait_for_timeout(300)
        dpage.screenshot(path=SHOTS + '/theme_4_dark_all.png')

        print('\n[10] 다크에서 행사 선택 → 타임테이블 먼저')
        dpage.click('#ctx [data-act=pickCtx][data-id="e1"]')
        dpage.wait_for_timeout(700)
        ds = state(dpage)
        ok(ds['tt'] and ds['rows'] == 2 and ds['bar'][0]['on'], '다크에서도 타임테이블 먼저',
           (ds['tt'], ds['rows'], ds['bar']))
        ok(dpage.evaluate("() => window.__jbs.theme()")['mode'] == 'dark', '테마 유지(다크)')
        dpage.screenshot(path=SHOTS + '/theme_5_dark_event_tt.png')
        dpage.click('[data-act=subTab][data-v="gear"]')
        dpage.wait_for_timeout(500)
        ok(dpage.evaluate("() => document.querySelectorAll('[data-act=pre]').length") == 2,
           '다크 장비 체크 탭 전환')
        dpage.screenshot(path=SHOTS + '/theme_6_dark_gear.png')

        print('\n[11] ☀️/🌙 토글 + 저장 + 다크 콘솔')
        dpage.click('#tbtn')
        dpage.wait_for_timeout(600)
        p2 = palette(dpage)
        ok(p2['attr'] == 'light' and p2['bodyBg'] == 'rgb(245, 247, 250)', '☀️ 눌러 라이트로 전환',
           (p2['attr'], p2['bodyBg']))
        ok(dpage.evaluate("() => localStorage.getItem('jbs:theme')") == 'light', '선택이 기기에 저장됨')
        ok(p2['btn'] == '🌙', '버튼 아이콘 🌙로 갱신', p2['btn'])
        dpage.screenshot(path=SHOTS + '/theme_7_toggled_light.png')
        dpage.reload(wait_until='load')
        dpage.wait_for_timeout(2200)
        ok(dpage.evaluate("() => window.__jbs.theme()")['mode'] == 'light', '새로고침 후에도 라이트 유지')
        dpage.click('#tbtn')
        dpage.wait_for_timeout(600)
        ok(dpage.evaluate("() => window.__jbs.theme()")['mode'] == 'dark', '🌙 눌러 다시 다크')
        dpage.reload(wait_until='load')
        dpage.wait_for_timeout(2200)
        ok(dpage.evaluate("() => window.__jbs.theme()")['mode'] == 'dark', '새로고침 후에도 다크 유지')
        ok(len(derrs) == 0, '다크 콘솔 에러 0', derrs[:5])
        dctx.close()
        br.close()

    if httpd:
        httpd.shutdown()
    print('\n결과: %s' % ('전체 통과' if not fails else ('실패 %d건: %s' % (len(fails), fails))))
    return 1 if fails else 0


if __name__ == '__main__':
    raise SystemExit(main())
