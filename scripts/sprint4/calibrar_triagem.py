"""Calibra os limiares de triagem do A1 (CONFORMING/NON_CONFORMING) com eventos do I8 nas caixas de calibração."""
import json,sys
from pathlib import Path
O=Path(sys.argv[1]);ev=[json.loads(l) for l in open(O/'replay_eventos.jsonl')];g={(x['frame_index'],x['detection_id']):x for x in json.load(open(O/'replay_gabarito.json'))}
CAL={'T2','T3'};TEST={'T4','T5','T6'};MARGEM=0.02
rows=[]
for e in ev:
    p=e.get('payload',e);x=g[(p['frame_index'],p['detection_id'])];rows.append((x['box'],x['expected'],p['result'],p['confidence']))
def limiar(res,ruim):
    errados=[c for b,ex,r,c in rows if b in CAL and r==res and ruim(ex)]
    return round(min(1.0,max(errados)+MARGEM),3) if errados else None
cC=limiar('CONFORMING',lambda ex:ex!='CONFORMING');cN=limiar('NON_CONFORMING',lambda ex:ex=='CONFORMING')
print('limiar CONFORMING',cC,'limiar NON_CONFORMING',cN)
def triagem(r,c):
    if r=='CONFORMING' and cC is not None and c>=cC: return 'APPROVED'
    if r=='NON_CONFORMING' and cN is not None and c>=cN: return 'REJECTED'
    return 'REVIEW'
for nome,grupo in (('calibração',CAL),('teste',TEST)):
    sub=[(ex,triagem(r,c)) for b,ex,r,c in rows if b in grupo]
    erro=sum((t=='APPROVED' and ex!='CONFORMING') or (t=='REJECTED' and ex=='CONFORMING') for ex,t in sub)
    auto=sum(t!='REVIEW' for ex,t in sub)
    print(f'{nome}: {len(sub)} detecções, automáticas {auto} ({auto/len(sub):.0%}), decisões automáticas erradas {erro}')
json.dump(dict(CONFORMING=cC,NON_CONFORMING=cN,margem=MARGEM,caixas_calibracao=sorted(CAL),caixas_teste=sorted(TEST)),open(O/'limiares_triagem.json','w'),indent=2)
