#!/usr/bin/env python3
"""Captación adicional pública: lluvia y cota, sin alterar los aforos.
Usa el mismo endpoint dinámico verificado por la Raspberry.
"""
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from update_saih import api_date, HOST

ROOT=Path(__file__).resolve().parent
TARGET=ROOT/'data'/'hidro_extra.json'
RAIN={
 'P117':('Fontibre','P117K83PA24H'),
 'P109':('Brañavieja / Alto Campoo','P109L83PA24H'),
 'P002':('Puerto del Escudo','P002L83PA24H'),
 'P060':('Soncillo','P060Z83PA24H'),
 'P003':('Basconcillos','P003L83PA24H'),
 'P062':('Quintanaloma','P062L83PA24H'),
 'A279':('Valdelateja','A279Z83PA24H'),
 'E281':('Cereceda','E281L83PA24H'),
 'P013':('Cornejo','P013L83PA24H'),
 'P058':('Espinosa','P058Z83PA24H'),
 'P074':('Lunada','P074L83PA24H'),
 'A283':('Villarcayo','A283L83PA24H'),
 'P033':('Castil de Peones','P033L83PA24H'),
 'P063':('Piérnigas','P063L83PA24H'),
}
SPECS={s:{s+'_rain24':(name,signal,'rain24')} for s,(name,signal) in RAIN.items()}
SPECS['E281']['E281_stage']=('Cota embalse Cereceda','E281L17NEMBA','stage')
SPECS['E281']['E281_volume']=('Volumen embalse Cereceda','E281L65VEMBA','volume')
SPECS['A331']={'A331_level':('Trueba en Espinosa','A331Z66NRIO1','level')}

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]
        self.row=None
        self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='tr':
            self.row=[]
        elif tag in ('td','th') and self.row is not None:
            self.cell=['',[]]
        if self.cell is not None:
            self.cell[1].extend(str(v) for k,v in attrs if v is not None)
    def handle_data(self,data):
        if self.cell is not None:
            self.cell[0]+=' '+data.strip()
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None and self.row is not None:
            self.row.append(self.cell)
            self.cell=None
        if tag=='tr' and self.row is not None:
            self.rows.append(self.row)
            self.row=None

def parse(html,specs,now):
    parser=Rows()
    parser.feed(html)
    out={}
    patterns={'rain24':r'(?:mm|l/m[²2])','stage':r'(?:m\s*s\.?\s*n\.?\s*m\.?|m)','volume':r'hm[³3]','level':r'm'}
    units={'rain24':'mm','stage':'m s. n. m.','volume':'hm³','level':'m'}
    for key,(name,signal,kind) in specs.items():
        found=[]
        for row in parser.rows:
            if len(row)!=4 or not any(signal in v for c in row for v in [c[0],*c[1]]):
                continue
            m=re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*'+patterns[kind]+r'\s*',row[1][0],re.I)
            if not m:
                continue
            try:
                value=float(m[1].replace(',','.'))
                date=api_date(row[2][0])
                if not math.isfinite(value) or date>now+timedelta(minutes=5):
                    continue
                found.append((date,value))
            except (ValueError,TypeError):
                continue
        if len(set(found))==1:
            date,value=found[0]
            out[key]={'name':name,'signal':signal,'value':value,'unit':units[kind],'date':date.isoformat()}
    return out

def fetch(st,now):
    url=HOST+'/api/ficha/procesarTablaValoresActuales?estacion='+st
    try:
        req=Request(url,headers={'Accept':'application/json','User-Agent':'Alto-Ebro/0.8','Referer':HOST+'/tiempo-real/'})
        with urlopen(req,timeout=12) as res:
            data=json.loads(res.read(2_000_000))
        out=parse(data['VALORES_ACTUALES'],SPECS[st],now)
        missing=set(SPECS[st])-set(out)
        return out, {k:'Sin lectura inequívoca' for k in missing}
    except Exception as exc:
        return {}, {k:type(exc).__name__ for k in SPECS[st]}

def corr(x,y):
    if len(x)<20:
        return None
    ax=sum(x)/len(x);ay=sum(y)/len(y)
    sx=sum((v-ax)**2 for v in x);sy=sum((v-ay)**2 for v in y)
    if sx<=0 or sy<=0:return None
    return sum((u-ax)*(v-ay) for u,v in zip(x,y))/math.sqrt(sx*sy)

def lag_pair(data, upstream, downstream):
    # Compare measured 1h changes rather than water levels or absolute flow.
    # This is a statistical gauge-to-gauge lag, not a travel-time forecast.
    def series(st):
        a={}
        for p in data.get('history',{}).get(st,[]):
            if p.get('source_type')=='station_observation':
                try:
                    t=api_date(p['date']);q=float(p['flow'])
                    if math.isfinite(q):a[t]=q
                except (ValueError,TypeError,KeyError):pass
        return {t:q-a[t-timedelta(hours=1)] for t,q in a.items() if t-timedelta(hours=1) in a}
    up,down=series(upstream),series(downstream)
    times=sorted(down)
    if len(times)<1000 or times[-1]-times[0]<timedelta(days=30):
        return {'status':'sin_historico_suficiente','n':len(times)}
    split=times[int(len(times)*.7)]
    def score(lag,train):
        pairs=[(up[t-lag],down[t]) for t in times if t-lag in up and (t<split-timedelta(days=2) if train else t>=split)]
        if len(pairs)<200:return None
        return corr([p[0] for p in pairs],[p[1] for p in pairs])
    candidates=[]
    for i in range(1,145):
        lag=timedelta(minutes=15*i);r=score(lag,True)
        if r is not None:candidates.append((r,lag))
    if not candidates:return {'status':'sin_parejas'}
    train_r,lag=max(candidates)
    test_r=score(lag,False)
    if train_r<.5 or test_r is None or test_r<.5:return {'status':'sin_desfase_robusto'}
    return {'status':'evaluado','lag_h':lag.total_seconds()/3600,'train_r':round(train_r,3),'test_r':round(test_r,3),'nota':'Desfase estadístico entre aforadores. No predicción de llegada ni validación de crecidas.'}

def main():
    now=datetime.now(timezone.utc)
    try:old=json.loads(TARGET.read_text(encoding='utf-8'))
    except (OSError,ValueError):old={}
    readings=dict(old.get('readings',{}));errors={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for values,err in pool.map(lambda st:fetch(st,now),SPECS):
            readings.update(values);errors.update(err)
    hist=old.get('history',{})
    for k,p in readings.items():
        prior={x['date']:x for x in hist.get(k,[]) if api_date(x['date'])>=now-timedelta(days=365)}
        prior[p['date']]={'date':p['date'],'value':p['value']}
        hist[k]=sorted(prior.values(),key=lambda x:x['date'])[-35040:]
    data=json.loads((ROOT/'data'/'saih.json').read_text(encoding='utf-8'))
    record={'version':1,'retrieved_at':now.isoformat(),'source':'SAIH Ebro','readings':readings,'history':hist,'errors':errors,'lags':{key:lag_pair(data,a,b) for key,a,b in [('nela','A283','A092'),('santelices_villarcayo','A332','A283'),('trueba_nela','A254','A092'),('arroyo_riosequillo','A026','A333'),('rudron_riosequillo','A279','A333')]}}
    tmp=TARGET.with_suffix('.tmp')
    tmp.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(TARGET)
    print('Hidro extra:',len(readings),'señales conservadas;',len(errors),'sin lectura en esta consulta')

def self_test():
    html='<tr><td><a href="P117K83PA24H">Precipitación 24h</a></td><td>12,5l/m²</td><td>02/12/2026 10:00</td><td>-</td></tr>'
    now=api_date('2026-12-02T12:00:00Z')
    assert parse(html,SPECS['P117'],now)['P117_rain24']['value']==12.5
    assert parse(html,SPECS['P109'],now)=={}
    assert lag_pair({},'A283','A092')['status']=='sin_historico_suficiente'
    print('Pruebas de captación adicional correctas; datos sintéticos de prueba.')

if __name__=='__main__':
    import sys
    self_test() if '--self-test' in sys.argv else main()
