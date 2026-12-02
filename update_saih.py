#!/usr/bin/env python3
"""Alto Ebro: observaciones públicas SAIH con fecha de origen.
Consulta informativa; no mide ni predice caudales en presas.
"""
import json
import re
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / 'data' / 'saih.json'
STATIONS = ('A026', 'A279', 'A093', 'A092', 'A283', 'A161', 'A333', 'A332', 'A254', 'A178', 'A203', 'A202', 'A166')
HOST = 'https://www.saihebro.com'
LOCAL = ZoneInfo('Europe/Madrid')
SIGNALS = {'A026':'A026L66QRIO1','A279':'A279Z65QRIO1','A093':'A093L65QRIO1','A092':'A092L65QRIO1','A283':'A283L65QRIO1','A161':'A161L65QRIO1','A333':'A333L66QRIO2','A332':'A332Z67QRIO1','A254':'A254L65QRIO1','A178':'A178L65QRIO1','A203':'A203L65QRIO1','A202':'A202L65QRIO1','A166':'A166L65QRIO1'}
API = HOST + '/datos/apiopendata'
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
    # Require the exact configured flow signal. The dynamic fragment contains
    # the code as a prefix (for example A026L66QRIO1), not as a separate word.
    if SIGNALS.get(station) not in html:
        raise ValueError('Señal de caudal de la estación no encontrada')
    candidates = []
    for row in parser.rows:
        if len(row) != 4 or not row[0].lower().startswith('caudal '):
            continue
        if station == 'A161' and ('total' in row[0].lower() or 'canal' in row[0].lower()):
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
    page_url = f'{HOST}/tiempo-real/estacion-aforos-{station}'
    url = f'{HOST}/api/ficha/procesarTablaValoresActuales?estacion={station}'
    try:
        req = Request(url, headers={
            'User-Agent':'Alto-Ebro/0.6 (consulta informativa de aforos públicos)',
            'Accept':'application/json',
            'Accept-Language':'es-ES,es;q=0.9',
            'Referer':page_url,
        })
        with urlopen(req, timeout=18) as res:
            data = json.loads(res.read(2_000_000))
        if not isinstance(data, dict) or not isinstance(data.get('VALORES_ACTUALES'), str):
            raise ValueError('Respuesta de valores actuales no reconocida')
        html = data['VALORES_ACTUALES']
        stamp, q = parse_station(html, station, now)
        return {'status':'observado','flow':q,'date':stamp.isoformat(),
                'stale':now-stamp > timedelta(hours=2),
                'observation_time_verified':True,'source_url':page_url}, None
    except Exception as exc:
        return None, f'{type(exc).__name__}: {str(exc)[:180]}'


def api_date(raw):
    value = str(raw).strip()
    try:
        dt = datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        dt = None
        for pattern in ('%d/%m/%Y %H:%M','%d/%m/%Y %H:%M:%S'):
            try:
                dt = datetime.strptime(value,pattern)
                break
            except ValueError:
                pass
        if dt is None:
            raise ValueError('Fecha API no reconocida')
    if dt.tzinfo is None:
        a,b = dt.replace(tzinfo=LOCAL,fold=0),dt.replace(tzinfo=LOCAL,fold=1)
        if a.utcoffset()!=b.utcoffset():
            raise ValueError('Fecha local ambigua')
        dt=a
    return dt.astimezone(timezone.utc)

def parse_api(data, now):
    if not isinstance(data,list):
        raise ValueError('Formato API no reconocido')
    out = {}
    codes = {v:k for k,v in SIGNALS.items()}
    for item in data:
        if not isinstance(item,dict) or item.get('senal') not in codes:
            continue
        st=codes[item['senal']]
        try:
            unit=str(item.get('unidades','')).replace(' ','').replace('³','3').lower()
            if unit!='m3/s':
                continue
            q=float(str(item['valor']).replace(',','.'))
            stamp=api_date(item['fecha'])
            if not math.isfinite(q) or not 0<=q<1_000_000 or stamp>now+timedelta(minutes=5):
                continue
            reading={'status':'observado','flow':q,'date':stamp.isoformat(),
                     'stale':now-stamp>timedelta(hours=2),
                     'observation_time_verified':True,'source_url':API}
            if st not in out or reading['date']>out[st]['date']:
                out[st]=reading
        except (ValueError,TypeError,KeyError):
            continue
    return out

def fetch_api(key,now):
    # The key remains in runner memory. Never print URL or exception text,
    # because the provider takes credentials in a query parameter.
    # Certificate verification stays enabled.
    try:
        result={}
        signals=list(SIGNALS.values())
        for start in range(0,len(signals),5):
            query=urlencode({'senal':','.join(signals[start:start+5]),'inicio':'','apikey':key})
            request=Request(API+'?'+query,headers={'Accept':'application/json','User-Agent':'Alto-Ebro/0.5'})
            with urlopen(request,timeout=20) as res:
                result.update(parse_api(json.loads(res.read(2_000_000)),now))
        return result,None
    except Exception as exc:
        return {},'Open Data: '+type(exc).__name__+' (sin detalles para proteger credenciales)'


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
    key = os.environ.get('SAIH_API_KEY','').strip()
    api, api_error = fetch_api(key,now) if key else ({},None)
    results = {st:(reading,None) for st,reading in api.items()}
    missing = [st for st in STATIONS if st not in results]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results.update(zip(missing,pool.map(lambda st: fetch_station(st,now),missing)))
    readings, history, errors = {}, {}, {}
    if api_error:
        errors['api'] = api_error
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
           'source':'SAIH Ebro: Open Data y fichas individuales de aforos públicos',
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
    html = '<h1>A026</h1><table><tr><td><a href="A026L66QRIO1">Caudal Ebro en Arroyo</a></td><td>7,86m³/s</td><td>02/12/2026 13:15</td><td>-</td></tr><tr><td>Caudal Ebro en Arroyo</td><td>-</td><td>1,75</td><td>8,22</td><td>15,49</td></tr></table>'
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
    data=[{'senal':SIGNALS['A026'],'valor':7.86,'unidades':'m³/s','fecha':'02/12/2026 13:15'}]
    assert parse_api(data,now)['A026']['flow']==7.86
    assert parse_api([{**data[0],'unidades':'m'}],now)=={}
    print('Pruebas de análisis de fichas, API e histórico: OK')

if __name__ == '__main__':
    if '--self-test' in sys.argv:
        self_test()
    else:
        raise SystemExit(main())
