"""Compara eventos do I8 com o gabarito do vídeo: por detecção e por caixa (maioria)."""
import json,sys,collections
from pathlib import Path
O=Path(sys.argv[1]);ev=[json.loads(l) for l in open(sys.argv[2])];gab={(g['frame_index'],g['detection_id']):g for g in json.load(open(O/'replay_gabarito.json'))}
def pay(e): return e.get('payload',e)
def got(e):
    p=pay(e);return p['result'] if p['result']!='NON_CONFORMING' else 'NON_CONFORMING:'+p.get('defect_class','')
def exp(g): return 'CONFORMING' if g['expected']=='CONFORMING' else 'NON_CONFORMING:'+g['expected']
ok_bin=ok_cls=n=0;per=collections.defaultdict(collections.Counter);unc=0
for e in ev:
    p=pay(e);g=gab[(p['frame_index'],p['detection_id'])];n+=1
    r=got(e);x=exp(g);per[g['box']][r]+=1
    unc+=p['result'] in ('UNCERTAIN','ANOMALY')
    ok_bin+=(r=='CONFORMING')==(x=='CONFORMING') and p['result']!='UNCERTAIN';ok_cls+=r==x
print(f'detecções {n}: acerto conforme/defeito {ok_bin/n:.1%}, acerto com classe {ok_cls/n:.1%}, dúvida/anomalia {unc}')
boxes={}
for b,c in sorted(per.items()):
    exp_b=exp({'expected':json.load(open(O/'gabarito_caixas.json'))[b]['label']});maj=c.most_common(1)[0][0];boxes[b]=dict(esperado=exp_b,maioria=maj,acerto=maj==exp_b,votos=dict(c))
    print(b,'esperado',exp_b,'| maioria',maj,'|',dict(c))
print('caixas corretas',sum(v['acerto'] for v in boxes.values()),'de',len(boxes))
json.dump(dict(deteccoes=n,acerto_binario=ok_bin/n,acerto_classe=ok_cls/n,duvida=unc,caixas=boxes),open(O/'avaliacao_video.json','w'),indent=2,ensure_ascii=False)
