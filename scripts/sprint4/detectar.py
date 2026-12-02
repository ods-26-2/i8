"""Detector local de caixas na esteira (substituto do I1 só para teste local)."""
import cv2,json,sys,numpy as np
from pathlib import Path
d=Path(sys.argv[1]);out=[]
for i,p in enumerate(sorted((d/'quadros').glob('f*.png'))):
    im=cv2.imread(str(p));h,w=im.shape[:2]
    hsv=cv2.cvtColor(im,cv2.COLOR_BGR2HSV)
    # esteira: cinza escuro pouco saturado; caixas: claras (V alto) ou pardas (S médio)
    H,S,V=hsv[...,0],hsv[...,1],hsv[...,2]
    pardo=(H>=5)&(H<=28)&(S>=45)&(V>=90)
    branco=(S<35)&(V>=185)
    mask=(pardo|branco).astype(np.uint8)*255
    # faixa acima da borda distante da esteira = depósito ao fundo
    yy=np.arange(h)[:,None]; xx=np.arange(w)[None,:]
    mask[yy< (0.20*h + 0.06*h*(xx/w))]=0
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((9,9),np.uint8))
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((11,11),np.uint8))
    n,lab,st,_=cv2.connectedComponentsWithStats(mask)
    dets=[]
    for k,(x,y,bw,bh,a) in enumerate(st[1:],1):
        if a<=0.015*w*h or bh>=0.75*h: continue
        comp=(lab[y:y+bh,x:x+bw]==k)
        col=comp.sum(0).astype(float); thr=0.18*col.max()
        # corta onde a coluna quase não tem caixa (vão de esteira entre duas caixas)
        cuts=[0]+[i for i in range(1,bw-1) if col[i]<thr and col[i-1]>=thr]+[bw]
        for c0,c1 in zip(cuts,cuts[1:]):
            sub=comp[:,c0:c1]; cols=np.where(sub.sum(0)>=thr)[0]; rows_=np.where(sub.any(1))[0]
            if len(cols)<0.08*w or not len(rows_): continue
            bx0,bx1=x+c0+cols[0],x+c0+cols[-1]+1; by0,by1=y+rows_[0],y+rows_[-1]+1
            if sub.sum()>0.35*(bx1-bx0)*(by1-by0) and (bx1-bx0)*(by1-by0)>0.015*w*h: dets.append([int(bx0),int(by0),int(bx1),int(by1)])
    out.append({'frame_index':i,'bboxes':dets})
    if i%24==0:
        v=im.copy()
        for b in dets: cv2.rectangle(v,(b[0],b[1]),(b[2],b[3]),(0,255,0),4)
        cv2.imwrite(str(d/f'det_{i:03d}.jpg'),cv2.resize(v,(640,360)))
json.dump(out,open(d/'deteccoes_brutas.json','w'))
print(sum(len(o['bboxes']) for o in out),'detecções em',len(out),'quadros')
