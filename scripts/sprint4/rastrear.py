"""Agrupa detecções por caixa (rastreio por IoU/centro) e gera prancha de recortes."""
import cv2,json,numpy as np
dets=json.load(open('deteccoes_brutas.json'));tracks=[];nid=0
def iou(a,b):
    ix=max(0,min(a[2],b[2])-max(a[0],b[0]));iy=max(0,min(a[3],b[3])-max(a[1],b[1]));i=ix*iy
    return i/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-i)
active=[]
for f in dets:
    used=set();new=[]
    for b in f['bboxes']:
        best=max(active,key=lambda t:iou(t['last'],b),default=None)
        if best and iou(best['last'],b)>0.3 and id(best) not in used:
            used.add(id(best));best['frames'].append([f['frame_index'],b]);best['last']=b;best['miss']=0;new.append(best)
        else:
            t={'track':nid,'frames':[[f['frame_index'],b]],'last':b,'miss':0};nid+=1;tracks.append(t);new.append(t)
    for t in active:
        if t not in new and t['miss']<3: t['miss']+=1;new.append(t)
    active=new
tracks=[t for t in tracks if len(t['frames'])>=8]
for t in tracks: t.pop('last');t.pop('miss')
json.dump(tracks,open('trilhas.json','w'))
tiles=[]
for t in tracks:
    fi,b=max(t['frames'],key=lambda x:(x[1][2]-x[1][0])*(x[1][3]-x[1][1]))
    im=cv2.imread(f'quadros/f{fi+1:03d}.png')[b[1]:b[3],b[0]:b[2]]
    im=cv2.resize(im,(400,300));cv2.putText(im,f"T{t['track']} f{t['frames'][0][0]}-{t['frames'][-1][0]}",(5,30),0,1,(0,255,0),2);tiles.append(im)
while len(tiles)%4: tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite('trilhas.jpg',np.vstack([np.hstack(tiles[i:i+4]) for i in range(0,len(tiles),4)]))
for t in tracks: print(t['track'],t['frames'][0][0],t['frames'][-1][0],len(t['frames']))
