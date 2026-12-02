"""Compara formas de 'similaridade com o normal' nos embeddings ResNet18 do I8 (leave-one-piece-out)."""
import csv,numpy as np,sys
from pathlib import Path
from feature_extractor import FeatureExtractor
from preprocessing import load_image
R=Path('dataset/real');rows=list(csv.DictReader(open(R/'manifest.csv',encoding='utf-8')))
ex=FeatureExtractor('cpu');X=np.stack([ex.extract(load_image(R/r['image'])).numpy() for r in rows])
X=X/np.linalg.norm(X,axis=1,keepdims=True);y=np.array([r['label']=='CONFORMING' for r in rows]);pc=np.array([r['piece_id'] for r in rows])
np.save('../../output/sprint4-i8/emb.npy',X)
def auc(s,y):
    p,n=s[y],s[~y];return np.mean([(a>b)+0.5*(a==b) for a in p for b in n])
knn=np.zeros(len(rows));lr=np.zeros(len(rows))
for i,p in enumerate(pc):
    tr=pc!=p
    knn[i]=(X[tr&y]@X[i]).max()
    # logística binária simples (conforme x defeito)
    Xt,yt=X[tr],y[tr].astype(float);w=np.zeros(X.shape[1]);b=0.
    for _ in range(400):
        z=1/(1+np.exp(-(Xt@w+b)));g=z-yt;w-=0.5*(Xt.T@g/len(yt)+1e-3*w);b-=0.5*g.mean()
    lr[i]=1/(1+np.exp(-(X[i]@w+b)))
print('AUC kNN cos:',round(auc(knn,y),3),' AUC logística:',round(auc(lr,y),3))
for name,s in (('knn',knn),('lr',lr)):
    for dom in ('fotos','video'):
        m=np.array([r['image'].startswith(dom) for r in rows])
        print(name,dom,'AUC',round(auc(s[m],y[m]),3) if y[m].any() and (~y[m]).any() else '-')
