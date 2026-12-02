"""Monta dataset/real: 20 fotos rotuladas + recortes das caixas do vídeo VER1, split por caixa física."""
import csv,json,cv2,sys
from pathlib import Path
O=Path(sys.argv[1]);R=Path(sys.argv[2])/'dataset'/'real'
# foto -> (caixa física, rótulo). Rótulos propostos por inspeção visual; revisar com a equipe.
FOTOS={4:('P01','AMASSADO'),16:('P01','FURADO_AMASSADO'),5:('P02','FURADO_AMASSADO'),14:('P02','FURADO_AMASSADO'),
 6:('P03','FURADO_AMASSADO'),7:('P04','FURADO'),8:('P05','CONFORMING'),9:('P06','FURADO_AMASSADO'),10:('P07','FURADO_AMASSADO'),
 11:('P08','CONFORMING'),12:('P09','FURADO_AMASSADO'),13:('P10','CONFORMING'),15:('P10','CONFORMING'),17:('P11','CONFORMING'),
 18:('P12','AMASSADO'),19:('P13','AMASSADO'),20:('P14','CONFORMING'),21:('P15','AMASSADO'),22:('P16','AMASSADO'),23:('P17','AMASSADO')}
SPLIT={'P01':'train','P02':'train','P04':'train','P05':'train','P06':'train','P08':'train','P10':'train','P12':'train','P13':'train',
 'P03':'calibration','P07':'calibration','P11':'calibration','P14':'calibration','P15':'calibration','P16':'calibration',
 'P09':'test','P17':'test','T0':'train','T1':'train','T2':'calibration','T3':'calibration','T4':'test','T5':'test','T6':'test'}
GAB={'T0':('CONFORMING',0,53),'T1':('FURADO_AMASSADO',32,102),'T2':('FURADO_AMASSADO',64,133),'T3':('CONFORMING',100,205),
 'T4':('FURADO_AMASSADO',132,207),'T5':('CONFORMING',169,239),'T6':('FURADO_AMASSADO',214,239)}
rows=[]
for n,(piece,label) in sorted(FOTOS.items()):
    rows.append(dict(product_id='caixa_papelao',image=f'fotos/{n}.jpg',label=label,piece_id=piece,session_id=f'fotos-{piece}',split=SPLIT[piece],source_image=''))
tracks={f"T{t['track']}":t for t in json.load(open(O/'trilhas.json'))}
for tid,(label,a,b) in GAB.items():
    frames=[x for x in tracks[tid]['frames'] if a<=x[0]<=b]
    for fi,bb in frames[::2]:
        im=cv2.imread(str(O/'quadros'/f'f{fi+1:03d}.png'))
        if (bb[0]<=2 or bb[2]>=im.shape[1]-2) and bb[2]-bb[0]<350: continue  # caixa quase fora do quadro
        p=R/'video'/f'{tid}_f{fi:03d}.jpg';cv2.imwrite(str(p),im[bb[1]:bb[3],bb[0]:bb[2]],[cv2.IMWRITE_JPEG_QUALITY,92])
        rows.append(dict(product_id='caixa_papelao',image=f'video/{p.name}',label=label,piece_id=f'VER1-{tid}',session_id=f'VER1-{tid}',split=SPLIT[tid],source_image=''))
with open(R/'manifest.csv','w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
json.dump({tid:dict(label=l,first_frame=a,last_frame=b) for tid,(l,a,b) in GAB.items()},open(O/'gabarito_caixas.json','w'),indent=2)
from collections import Counter
print(len(rows),Counter((r['split'],r['label']) for r in rows))
