#!/usr/bin/env python3
"""Evaluación local lluvia-caudal a 1 y 24 h. No es un modelo de operación.
CSV horario UTC con fecha, Q_objetivo, aforos aguas arriba verificados,
precipitación horaria (mm), humedad de suelo (m3/m3), ET0 (mm), nieve (cm).
Usar series oficiales y meteo históricas, nunca rellenar huecos con ceros.
Las predicciones del ajuste son retrospectivas; no se publican.
"""
import argparse
import csv
import json
import math
from datetime import datetime,timedelta,timezone
from statistics import mean
from calibrar import fit

H=timedelta(hours=1)
LAGS=(0,1,3,6,12,24,48)
WINDOWS=(6,24,72,168)
METEO=('rain','soil','et0','snow')
def load(path,gauges,points):
    req=['fecha','Q_objetivo',*gauges,*[p+'_'+v for p in points for v in METEO]]
    rows={}
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(req).issubset(reader.fieldnames or []):
            raise ValueError('Faltan columnas: '+','.join(sorted(set(req)-set(reader.fieldnames or []))))
        for row in reader:
            t=datetime.fromisoformat(row['fecha'].replace('Z','+00:00'))
            if t.tzinfo is None:raise ValueError('Fecha sin zona horaria')
            t=t.astimezone(timezone.utc)
            if t.minute or t.second or t.microsecond:raise ValueError('Usar horas exactas')
            if t in rows:raise ValueError('Fecha duplicada')
            try:v={k:float(row[k]) for k in req[1:]}
            except (TypeError,ValueError):continue
            if all(math.isfinite(x) and x>=0 for x in v.values()) and all(v[p+'_soil']<=1 for p in points):
                rows[t]=v
    return rows

def features(rows,t,gauges,points):
    if any(t-i*H not in rows for i in range(max(WINDOWS))):return None
    x=[rows[t]['Q_objetivo']]
    for g in gauges:
        x.extend(rows[t-i*H][g] for i in LAGS)
    for p in points:
        for w in WINDOWS:
            seq=[rows[t-i*H] for i in range(w)]
            rain=sum(r[p+'_rain'] for r in seq)
            soil=mean(r[p+'_soil'] for r in seq)
            x.extend([rain,soil,rain*soil,sum(r[p+'_et0'] for r in seq),sum(r[p+'_snow'] for r in seq)])
    return x

def evaluate(rows,gauges,points,h):
    examples=[]
    for t in sorted(rows):
        if t+h*H not in rows:continue
        x=features(rows,t,gauges,points)
        if x is not None:examples.append((t,x,rows[t+h*H]['Q_objetivo'],rows[t]['Q_objetivo']))
    if len(examples)<1500 or examples[-1][0]-examples[0][0]<timedelta(days=120):
        return {'horizonte_h':h,'estado':'historico_insuficiente','muestras':len(examples)}
    split=examples[int(len(examples)*.7)][0]
    train=[e for e in examples if e[0]+h*H<split-168*H]
    test=[e for e in examples if e[0]>=split]
    if len(train)<720 or len(test)<300:return {'horizonte_h':h,'estado':'sin_prueba_independiente'}
    predict=fit(train)
    mae=mean(abs(predict(x)-y) for _,x,y,_ in test)
    base=mean(abs(p-y) for _,_,y,p in test)
    # Compare against a model that does not use precipitation/soil etc.
    count=1+len(gauges)*len(LAGS)
    simple=fit([(t,x[:count],y,p) for t,x,y,p in train])
    dry=mean(abs(simple(x[:count])-y) for _,x,y,_ in test)
    return {'horizonte_h':h,'estado':'experimental',
            'n_train':len(train),'n_test':len(test),'mae_modelo':round(mae,3),
            'mae_persistencia':round(base,3),'mae_sin_meteo':round(dry,3),
            'mejora_con_meteo':mae<dry,'supera_persistencia':mae<base,
            'prediccion_operativa':False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv');p.add_argument('--aforos',nargs='+',required=True)
    p.add_argument('--puntos',nargs='+',required=True)
    args=p.parse_args()
    rows=load(args.csv,args.aforos,args.puntos)
    print(json.dumps([evaluate(rows,args.aforos,args.puntos,h) for h in (1,24)],ensure_ascii=False,indent=2))
if __name__=='__main__':main()
