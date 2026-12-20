#!/usr/bin/env python3
"""HMH 로봇·지역·R&D 공고 수집기.
사용: python3 -I collect.py <이전 data.json 경로 또는 -> <출력 data.json 경로>
기업마당, IRIS, SMTECH, 한국로봇산업진흥원 목록을 읽어 이전 데이터와 합친다.
마감 후 90일이 지난 공고는 삭제한다."""
import sys, re, json, time, ssl, os, urllib.request, urllib.parse, datetime as dt
from html.parser import HTMLParser
try:
    from bs4 import BeautifulSoup
except ImportError:
    import subprocess
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'beautifulsoup4'], check=True)
    from bs4 import BeautifulSoup

KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()
KEEP_DAYS = 90
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
      'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
      'Accept-Language': 'ko-KR,ko;q=0.9,en;q=0.5'}
ROBOT = re.compile(r'로봇|피지컬\s*AI|휴머노이드|엔드이펙터|자율제조|매니퓰레이터|협동로봇')
RND = re.compile(r'R\s*&\s*D|연구개발|기술개발|연구인력')
REGION = re.compile(r'\[경기\]|경기도|안산')
log = []

def get(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=UA)
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            err = e; time.sleep(5)
    raise err

def dates(text):
    d = re.findall(r'(\d{4})[.\-/]\s*(\d{1,2})[.\-/]\s*(\d{1,2})', text or '') or \
        re.findall(r'(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)', text or '')
    return [dt.date(int(y), int(m), int(dd)).isoformat() for y, m, dd in d]

def cats(title, src, field=''):
    c = []
    if ROBOT.search(title): c.append('로봇')
    if src in ('IRIS', 'SMTECH') or RND.search(title): c.append('R&D')
    if REGION.search(title) and field in ('', '기술', '창업', '인력'): c.append('경기·안산')
    return c

def item(src, sid, title, org, period, url, field=''):
    ds = dates(period)
    start = ds[0] if len(ds) >= 2 else None
    end = ds[-1] if ds else None
    return {'id': f'{src}:{sid}', 'src': src, 'title': title.strip(), 'org': org.strip(),
            'period': re.sub(r'\s+', ' ', period).strip(), 'start': start, 'end': end,
            'url': url, 'field': field, 'cats': cats(title, src, field)}

def bizinfo():
    out = {}
    base = 'https://www.bizinfo.go.kr/sii/siia/selectSIIA200View.do'
    for kw in ['로봇', '피지컬', '휴머노이드', '자율제조', 'R&D', '연구개발', '기술개발', '안산', '경기']:
        for page in range(1, 4):
            q = {'rows': '100', 'cpage': str(page), 'schEndAt': 'N', 'condition': 'searchPblancNm',
                 'condition1': 'AND', 'keyword': kw, 'rescan': 'N'}
            s = BeautifulSoup(get(base + '?' + urllib.parse.urlencode(q)), 'html.parser')
            rows = s.select('tbody tr')
            n = 0
            for tr in rows:
                td = [t.get_text(' ', strip=True) for t in tr.find_all('td')]
                a = tr.find('a', href=True)
                m = re.search(r'pblancId=(\w+)', a['href']) if a else None
                if len(td) < 6 or not m: continue
                n += 1
                pid = m.group(1)
                it = item('기업마당', pid, td[2], f'{td[5]} ({td[4]})', td[3],
                          f'https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={pid}', td[1])
                if it['cats']: out[it['id']] = it
            if n < 100: break
    return list(out.values())

def _items(obj):
    """공공데이터 JSON 응답에서 item 목록을 꺼낸다 (구조 차이에 대비)."""
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ('response', 'body', 'items', 'item', 'jsonArray'):
            if k in obj:
                return _items(obj[k])
    return []

def bizinfo_api(key):
    out = {}
    base = 'https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService'
    page, total = 1, None
    while page <= 30:
        q = urllib.parse.urlencode({'serviceKey': key, 'dataType': 'json', 'pageNo': page, 'numOfRows': 100})
        raw = get(base + '?' + q)
        try:
            js = json.loads(raw)
        except Exception:
            raise RuntimeError('API 응답이 JSON이 아님: ' + raw[:200])
        hdr = js.get('response', js).get('header', {}) if isinstance(js, dict) else {}
        if hdr and str(hdr.get('resultCode', '00')) not in ('00', '0', '200'):
            raise RuntimeError(f"API 오류 {hdr.get('resultCode')}: {hdr.get('resultMsg')}")
        rows = _items(js)
        if isinstance(rows, dict): rows = [rows]
        if total is None:
            body = js.get('response', js).get('body', {}) if isinstance(js, dict) else {}
            try: total = int(body.get('totalCount') or 0)
            except Exception: total = 0
        for r in rows:
            pid = r.get('pblancId') or ''
            if not pid: continue
            org = (r.get('excInsttNm') or '') + (f" ({r.get('jrsdInsttNm')})" if r.get('jrsdInsttNm') else '')
            url = r.get('pblancUrl') or f'https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={pid}'
            if url.startswith('/'): url = 'https://www.bizinfo.go.kr' + url
            it = item('기업마당', pid, r.get('pblancNm') or '', org, r.get('reqstBeginEndDe') or '', url,
                      r.get('pldirSportRealmLclasCodeNm') or '')
            if it['end'] and it['end'] < TODAY.isoformat(): continue
            if it['cats']: out[it['id']] = it
        if not rows or len(rows) < 100 or (total and page * 100 >= total): break
        page += 1
    return list(out.values())

def bizinfo_any():
    key = os.environ.get('DATA_GO_KR_KEY', '').strip()
    if key:
        try:
            return bizinfo_api(key)
        except Exception as e:
            log.append(f'기업마당 API 실패, 사이트 직접 조회로 전환: {e}'.replace(key, '***'))
    return bizinfo()

def iris():
    out = []
    for prg in ['ancmIng', 'ancmPre']:
        s = BeautifulSoup(get('https://www.iris.go.kr/contents/retrieveBsnsAncmBtinSituListView.do',
                              {'ancmPrg': prg, 'pageIndex': '1'}), 'html.parser')
        for li in s.find_all('li'):
            a = li.select_one('.title a')
            if not a or '공고번호' not in li.get_text(): continue
            m = re.search(r"view\('(\d+)'", a.get('onclick', ''))
            if not m: continue
            aid = m.group(1)
            url = f'https://www.iris.go.kr/contents/retrieveBsnsAncmView.do?ancmId={aid}&ancmPrg={prg}'
            period = ''
            try:
                dt_txt = BeautifulSoup(get(url), 'html.parser').get_text(' ', strip=True)
                pm = re.search(r'접수기간\s*([\d\-\s:~]+)', dt_txt)
                period = pm.group(1) if pm else ''
            except Exception as e:
                log.append(f'IRIS 상세 실패 {aid}: {e}')
            inst = li.select_one('.inst_title')
            it = item('IRIS', aid, a.get_text(strip=True), inst.get_text(strip=True) if inst else '', period, url)
            out.append(it)
    return out

def smtech():
    out = []
    s = BeautifulSoup(get('https://www.smtech.go.kr/front/ifg/no/notice02_list.do'), 'html.parser')
    for tr in s.select('tbody tr'):
        td = tr.find_all('td')
        a = tr.find('a', class_='board')
        if len(td) < 6 or not a: continue
        status = (td[6].find('img') or {}).get('alt', '') if len(td) > 6 else ''
        if status and status not in ('접수중', '접수예정'): continue
        m = re.search(r'ancmId=(\w+)', a['href'])
        it = item('SMTECH', m.group(1) if m else a.get_text(strip=True), a.get_text(strip=True),
                  '중소기업기술정보진흥원 (' + td[2].get_text(strip=True) + ')', td[4].get_text(' ', strip=True),
                  'https://www.smtech.go.kr' + a['href'])
        if it['end'] and it['end'] < TODAY.isoformat(): continue
        out.append(it)
    return out

def kiria():
    out = []
    s = BeautifulSoup(get('https://www.kiria.org/portal/info/portalInfoBusinessList.do'), 'html.parser')
    for tr in s.select('tbody tr'):
        td = tr.find_all('td')
        a = tr.find('a', class_='title')
        if len(td) < 4 or not a: continue
        status = td[3].get_text(strip=True)
        if status == '완료': continue
        m = re.search(r"fn_update\('(\w+)'\)", a.get('href', ''))
        code = m.group(1) if m else ''
        it = item('한국로봇산업진흥원', code, a.get_text('', strip=True), '한국로봇산업진흥원',
                  td[2].get_text(' ', strip=True),
                  f'https://www.kiria.org/portal/info/portalInfoBusinessWrite.do?mode=update&ibusCode={code}')
        if '로봇' not in it['cats']: it['cats'].insert(0, '로봇')
        out.append(it)
    return out

def main():
    prev_path, out_path = sys.argv[1], sys.argv[2]
    prev = {}
    if prev_path != '-' and os.path.exists(prev_path):
        try:
            prev = {i['id']: i for i in json.load(open(prev_path, encoding='utf-8')).get('items', [])}
        except Exception as e:
            log.append(f'이전 데이터 읽기 실패: {e}')
    now = TODAY.isoformat()
    fresh, ok = {}, {}
    for name, fn in [('기업마당', bizinfo_any), ('IRIS', iris), ('SMTECH', smtech), ('한국로봇산업진흥원', kiria)]:
        try:
            got = fn(); ok[name] = len(got)
            for it in got: fresh[it['id']] = it
        except Exception as e:
            ok[name] = None; log.append(f'{name} 수집 실패: {e}')
    items = {}
    for k, it in prev.items():
        if re.fullmatch(r'\s*test\s*', it.get('title',''), re.I): continue
        items[k] = it
    for k in [k for k, it in fresh.items() if re.fullmatch(r'\s*test\s*', it['title'], re.I)]:
        del fresh[k]
    for k, it in fresh.items():
        it['first_seen'] = prev.get(k, {}).get('first_seen', now)
        it['last_seen'] = now
        items[k] = it
    cutoff = (TODAY - dt.timedelta(days=KEEP_DAYS)).isoformat()
    keep = []
    for it in items.values():
        ref = it.get('end') or it.get('last_seen') or now
        if it['id'] not in fresh and not it.get('end'):
            ref = it.get('last_seen') or now  # 목록에서 사라진 상시공고: 마지막 확인일 기준
        if ref < cutoff: continue
        keep.append(it)
    keep.sort(key=lambda i: (i.get('end') or '9999', i['title']))
    data = {'updated': dt.datetime.now(KST).strftime('%Y-%m-%d %H:%M'), 'sources': ok, 'log': log, 'items': keep}
    json.dump(data, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(json.dumps({'sources': ok, 'total': len(keep), 'new': len([k for k in fresh if k not in prev]), 'log': log}, ensure_ascii=False))

if __name__ == '__main__':
    main()
