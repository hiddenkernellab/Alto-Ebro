#!/usr/bin/env python3
"""Alto Ebro: observaciones públicas SAIH con fecha de origen.
Consulta informativa; no mide ni predice caudales en presas.
"""
import json
import re
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / 'data' / 'saih.json'
STATIONS = ('A026', 'A279', 'A093', 'A092', 'A283', 'A161')
HOST = 'https://www.saihebro.com'
LOCAL = ZoneInfo('Europe/Madrid')
FLOW = re.compile(r'^([0-9][0-9.,]*)\s*m\s*[³3]\s*/\s*s$', re.I)
DATE = re.compile(r'^\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}$')

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.row = None
        self.cell = None
    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data.strip())
    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            if self.row is not None:
                self.row.append(' '.join(x for x in self.cell if x))
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None

def parse_station(html, station, now):
    parser = Rows()
    parser.feed(html)
    # The current-values table has a signal, value, observation date and chart.
    # Statistical tables have additional columns: do not use their extrema.
    # Require the station code in the page itself.
    if not re.search(r'\b' + re.escape(station) + r'\b', html):
        raise ValueError('Código de estación no encontrado')
    candidates = []
    for row in parser.rows:
        if len(row) != 4 or not row[0].lower().startswith('caudal '):
            continue
        flow = FLOW.fullmatch(row[1].strip())
        if not flow or not DATE.fullmatch(row[2].strip()):
            continue
        raw = flow.group(1)
        if ',' in raw:
            raw = raw.replace('.', '').replace(',', '.')
        q = float(raw)
        if not math.isfinite(q) or not 0 <= q < 1_000_000:
            continue
        naive = datetime.strptime(row[2], '%d/%m/%Y %H:%M')
        # Official pages display local civil time; reject ambiguous/nonexistent
        # DST times instead of inventing an offset.
        a = naive.replace(tzinfo=LOCAL, fold=0)
        b = naive.replace(tzinfo=LOCAL, fold=1)
        if a.utcoffset() != b.utcoffset():
            continue
        stamp = a.astimezone(timezone.utc)
        if stamp > now + timedelta(minutes=5):
            continue
        candidates.append((stamp, q))
    if len(set(candidates)) != 1:
        raise ValueError('No hay una lectura de caudal actual inequívoca con fecha')
    return candidates[0]

def fetch_station(station, now):
    url = f'{HOST}/tiempo-real/estacion-aforos-{station}'
    try:
        req = Request(url, headers={'User-Agent':'Alto-Ebro/0.5 (consulta informativa de aforos públicos)', 'Accept':'text/html', 'Accept-Language':'es-ES,es;q=0.9'})
        with urlopen(req, timeout=18) as res:
            html = res.read(2_000_000).decode('utf-8', errors='replace')
        stamp, q = parse_station(html, station, now)
        return {'status':'observado','flow':q,'date':stamp.isoformat(),
                'stale':now-stamp > timedelta(hours=2),
                'observation_time_verified':True,'source_url':url}, None
    except Exception as exc:
        return None, f'{type(exc).__name__}: {str(exc)[:180]}'

def clean_history(points, now, new):
    by_date = {}
    for p in points or []:
        if p.get('source_type') != 'station_observation':
            continue
        try:
            d = datetime.fromisoformat(p['date']).astimezone(timezone.utc)
            q = float(p['flow'])
            if now-timedelta(days=365) <= d <= now+timedelta(minutes=5) and math.isfinite(q) and 0 <= q < 1_000_000:
                by_date[d.isoformat()] = {'date':d.isoformat(),'flow':q,'source_type':'station_observation'}
        except (ValueError, TypeError, KeyError):
            continue
    if new and new['observation_time_verified']:
        by_date[new['date']] = {'date':new['date'],'flow':new['flow'],'source_type':'station_observation'}
    return sorted(by_date.values(),key=lambda p:p['date'])[-35040:]

def main():
    now = datetime.now(timezone.utc)
    try:
        old = json.loads(TARGET.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        old = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(zip(STATIONS, pool.map(lambda s: fetch_station(s,now), STATIONS)))
    readings, history, errors = {}, {}, {}
    for s,(reading,error) in results.items():
        history[s] = clean_history(old.get('history',{}).get(s,[]),now,reading)
        if error:
            errors[s] = error
            prior = history[s][-1] if history[s] else None
            reading = {'status':'sin_datos','stale':True,'flow':None,'date':'','observation_time_verified':False}
            if prior:
                reading.update(status='ultima_observacion',flow=prior['flow'],date=prior['date'],observation_time_verified=True)
        readings[s] = reading
        print(s, reading['status'], reading['flow'], reading['date'], error or '')
    rec = {'version':3,'retrieved_at':now.isoformat(),
           'source':'SAIH Ebro: fichas individuales de aforos públicos',
           'readings':readings,'history':history,'errors':errors,
           'fresh_count':sum(not r['stale'] for r in readings.values()),
           'published_count':sum(r['status']=='observado' for r in readings.values()),
           'note':'Fechas originales publicadas, interpretadas como Europe/Madrid. Datos provisionales. No uso operativo.'}
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    tmp = TARGET.with_suffix('.tmp')
    tmp.write_text(json.dumps(rec,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(TARGET)
    return 0

def self_test():
    now = datetime(2026,12,2,13,tzinfo=timezone.utc)
    html = '<h1>A026</h1><table><tr><td>Caudal Ebro en Arroyo</td><td>7,86m³/s</td><td>02/12/2026 13:15</td><td>-</td></tr><tr><td>Caudal Ebro en Arroyo</td><td>-</td><td>1,75</td><td>8,22</td><td>15,49</td></tr></table>'
    d,q = parse_station(html,'A026',now)
    assert q == 7.86 and d.hour == 12 and d.minute == 15
    for bad in (html.replace('A026','A279'), html.replace('m³/s','m'), html.replace('02/12/2026','03/12/2026'),html.replace('02/12/2026 13:15','25/10/2026 02:15')):
        try:
            parse_station(bad,'A026',now)
        except ValueError:
            pass
        else:
            raise AssertionError('Lectura inválida aceptada')
    reading = {'date':d.isoformat(),'flow':q,'observation_time_verified':True}
    h = clean_history([{'date':d.isoformat(),'flow':99,'source_type':'snapshot_table_no_station_timestamp'}],now,reading)
    assert len(h)==1 and h[0]['flow']==7.86 and clean_history(h,now,reading)==h
    print('Pruebas de análisis de fichas e histórico: OK')

if __name__ == '__main__':
    if '--self-test' in sys.argv:
        self_test()
    else:
        raise SystemExit(main())
