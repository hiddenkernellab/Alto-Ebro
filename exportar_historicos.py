#!/usr/bin/env python3
"""Exporta únicamente observaciones de aforadores públicos, sin interpolar.

Puede incorporar exportaciones SAIH normalizadas en CSV (fecha,A026,...)
si se han comprobado unidades, identidad de señales y zona horaria.
No añade valores de caudal o cota en presas ni predicciones.
"""
import argparse
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATIONS=('A026','A279','A093','A092','A283','A161')
UTC=timezone.utc

def timestamp(value):
    dt=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Fecha sin zona horaria explícita')
    return dt.astimezone(UTC)

def flow(value):
    if isinstance(value,bool):
        raise ValueError('Caudal inválido')
    q=float(value)
    if not math.isfinite(q) or not 0<=q<1_000_000:
        raise ValueError('Caudal inválido')
    return q

def record(series, station, date, value, now):
    dt=timestamp(date)
    if dt>now+timedelta(minutes=5):
        raise ValueError('Fecha futura')
    q=flow(value)
    if dt in series[station] and series[station][dt]!=q:
        raise ValueError(f'Lecturas discordantes para {station} a {dt.isoformat()}')
    series[station][dt]=q

def read_capture(path,series,now):
    d=json.loads(Path(path).read_text(encoding='utf-8'))
    if d.get('version')!=3:
        raise ValueError('Versión JSON no compatible')
    for s in STATIONS:
        for p in d.get('history',{}).get(s,[]):
            if p.get('source_type')=='station_observation':
                record(series,s,p['date'],p['flow'],now)
    return d

def read_normalized(path,series,now):
    # CSV con cabecera fecha,A026,...; una columna por señal oficial de caudal.
    # No aceptar otros datos (especialmente Q_presa o cotas).
    with open(path,encoding='utf-8-sig',newline='') as fh:
        reader=csv.DictReader(fh)
        headers=reader.fieldnames or []
        if len(set(headers))!=len(headers) or 'fecha' not in headers or not set(headers)-{'fecha'} or not set(headers).issubset({'fecha',*STATIONS}):
            raise ValueError('Cabecera esperada: fecha y códigos A026,A279,A093,A092,A283,A161')
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError('Fila CSV incompleta o con columnas adicionales')
            date=timestamp(row['fecha'])
            for st in STATIONS:
                val=row.get(st,'').strip()
                if val:
                    record(series,st,date,val,now)

def build(series,source):
    stats={}
    for s,v in series.items():
        dates=sorted(v)
        stats[s]={'muestras':len(dates),'inicio_utc':dates[0].isoformat() if dates else None,
                  'fin_utc':dates[-1].isoformat() if dates else None,
                  'horas_cubiertas':round((dates[-1]-dates[0]).total_seconds()/3600,2) if dates else 0,
                  'min_m3s':min(v.values()) if v else None,'max_m3s':max(v.values()) if v else None,
                  'ultimo_m3s':v[dates[-1]] if dates else None}
    return {'version':1,'fuente':'SAIH Ebro: observaciones de aforadores públicos',
            'ultima_consulta_utc':source.get('retrieved_at'),
            'estaciones':stats,'muestras_totales':sum(len(v) for v in series.values()),
            'estado_prediccion_presas':'pendiente_de_series_de_referencia_y_validacion',
            'nota':'Datos provisionales; no representan el caudal entrante ni la cota de las presas.'}

def write_csv(path,series):
    all_dates=sorted(set().union(*(set(v) for v in series.values())))
    with open(path,'w',encoding='utf-8',newline='') as fh:
        writer=csv.writer(fh)
        writer.writerow(['fecha',*STATIONS])
        for dt in all_dates:
            writer.writerow([dt.isoformat(),*(series[s].get(dt,'') for s in STATIONS)])

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',default='data/saih.json')
    parser.add_argument('--csv-saih',action='append',default=[],help='CSV normalizado de aforos oficiales, revisado antes de publicar')
    parser.add_argument('--output-dir',required=True)
    args=parser.parse_args()
    now=datetime.now(UTC)
    series={s:{} for s in STATIONS}
    source=read_capture(args.input,series,now)
    for p in args.csv_saih:
        read_normalized(p,series,now)
    output=Path(args.output_dir)
    output.mkdir(parents=True,exist_ok=True)
    write_csv(output/'historico_aforos.csv',series)
    report=build(series,source)
    (output/'historico_estado.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
