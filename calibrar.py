#!/usr/bin/env python3
"""Calibración LOCAL experimental de caudal. No es un modelo de operación.

CSV: fecha (ISO-8601 con zona horaria), Q_presa y las columnas de aforos
indicadas por --presa. Filas horarias exactas, sin interpolar huecos.
No sube datos, no usa servicios de pago, no genera avisos.
"""
import argparse
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from statistics import mean

GAUGES = {
    'quintanilla': ('A026',),
    'cereceda': ('A026', 'A279'),
    'cillaperlata': ('A026', 'A279', 'A093', 'A092'),
}
LAGS = (0, 3, 6, 12, 24, 48)
HORIZONS = (1, 24)
HOUR = timedelta(hours=1)

def read_rows(path, gauges):
    result = {}
    with open(path, encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh)
        required = {'fecha', 'Q_presa', *gauges}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Columnas obligatorias: '+', '.join(sorted(required)))
        for row in reader:
            t = datetime.fromisoformat(row['fecha'].replace('Z','+00:00'))
            if t.tzinfo is None:
                raise ValueError('Las fechas deben tener zona horaria explícita')
            t = t.astimezone(timezone.utc)
            if t.minute or t.second or t.microsecond:
                raise ValueError('Se requieren horas exactas (sin redondeo implícito)')
            if t in result:
                raise ValueError('Fecha duplicada: '+t.isoformat())
            try:
                vals = tuple(float(row[k]) for k in ('Q_presa', *gauges))
            except (TypeError, ValueError):
                continue
            if all(math.isfinite(x) and x >= 0 for x in vals):
                result[t] = vals
    return result

def features(rows, t, n):
    if any(t-HOUR*l not in rows for l in LAGS):
        return None
    return [rows[t][0]] + [rows[t-HOUR*l][i] for i in range(1,n+1) for l in LAGS]

def examples(rows,n,h):
    result=[]
    for t in sorted(rows):
        if t+HOUR*h not in rows:
            continue
        x=features(rows,t,n)
        if x is not None:
            result.append((t,x,rows[t+HOUR*h][0],rows[t][0]))
    return result

def fit(train, ridge=0.1):
    """Standardized ridge, deterministic coordinate descent."""
    xs=[r[1] for r in train]
    ys=[r[2] for r in train]
    k=len(xs[0]); n=len(xs)
    centers=[mean(x[j] for x in xs) for j in range(k)]
    scales=[max(1e-8,math.sqrt(mean((x[j]-centers[j])**2 for x in xs))) for j in range(k)]
    columns=[[(x[j]-centers[j])/scales[j] for x in xs] for j in range(k)]
    intercept=mean(ys)
    residual=[y-intercept for y in ys]
    weights=[0.0]*k
    for _ in range(100):
        max_delta=0.0
        for j,col in enumerate(columns):
            delta=(sum(c*r for c,r in zip(col,residual))-ridge*n*weights[j])/(sum(c*c for c in col)+ridge*n)
            weights[j]+=delta
            for i,c in enumerate(col):
                residual[i]-=delta*c
            max_delta=max(max_delta,abs(delta))
        if max_delta < 1e-7:
            break
    def predict(x):
        return max(0.0,intercept+sum(w*(v-c)/s for w,v,c,s in zip(weights,x,centers,scales)))
    return predict

def evaluate(rows,n,h):
    ex=examples(rows,n,h)
    # Minimum duration and sample count are engineering screening criteria,
    # not proof of hydrological validity or flood performance.
    if len(ex)<720 or ex[-1][0]-ex[0][0]<timedelta(days=60):
        return {'horizonte_h':h,'estado':'sin_historico_suficiente','muestras':len(ex)}
    boundary=ex[int(len(ex)*0.7)][0]
    train=[r for r in ex if r[0]+HOUR*h<boundary-HOUR*48]
    test=[r for r in ex if r[0]>=boundary]
    if len(train)<360 or len(test)<144:
        return {'horizonte_h':h,'estado':'sin_muestras_independientes'}
    predict=fit(train)
    errors=[abs(predict(x)-y) for _,x,y,_ in test]
    baseline=[abs(p-y) for _,_,y,p in test]
    mae=mean(errors); base=mean(baseline)
    # A model is not accepted unless it beats persistence out of sample.
    # No automated live forecast: technical review of floods and operations
    # is still needed even if the historical score improves.
    q90=sorted(errors)[math.ceil(len(errors)*0.9)-1]
    return {'horizonte_h':h,'estado':'evaluacion_experimental' if mae<base else 'no_supera_persistencia',
            'entrenamiento':len(train),'prueba':len(test),
            'inicio_prueba':test[0][0].isoformat(),'fin_prueba':test[-1][0].isoformat(),
            'mae_m3s':round(mae,3),'mae_persistencia_m3s':round(base,3),
            'p90_error_absoluto_m3s':round(q90,3),
            'prevision_publicada':False,
            'nota':'Evaluación retrospectiva, no validación para crecidas ni operación.'}

def self_test():
    t=datetime(2025,1,1,tzinfo=timezone.utc)
    rows={t+i*HOUR:(10+math.sin(i/9), 20+math.sin((i+6)/9)) for i in range(24*75)}
    assert features(rows,t,1) is None
    for h in HORIZONS:
        ex=examples(rows,1,h)
        assert all(r[2]==rows[r[0]+HOUR*h][0] for r in ex)
        report=evaluate(rows,1,h)
        assert report['prevision_publicada'] is False
        assert report['mae_m3s']>=0
    assert evaluate({},1,1)['estado']=='sin_historico_suficiente'
    print('Pruebas sintéticas de calibración local: OK (no son datos reales)')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--presa',choices=GAUGES)
    parser.add_argument('--csv')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not args.presa or not args.csv:
        parser.error('indica --presa y --csv')
    gauges=GAUGES[args.presa]
    rows=read_rows(args.csv,gauges)
    print(json.dumps({'presa':args.presa,'aforos':gauges,
                      'resultados':[evaluate(rows,len(gauges),h) for h in HORIZONS]},
                     ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
