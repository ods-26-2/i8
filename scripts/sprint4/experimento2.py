"""Compara (a) logística binária global e (b) PatchCore-lite (patches layer2+layer3) no split real."""
import csv,numpy as np,torch,torchvision as tv
from pathlib import Path
from PIL import Image
R=Path('dataset/real');rows=list(csv.DictReader(open(R/'manifest.csv',encoding='utf-8')))
m=tv.models.resnet18(weights=tv.models.ResNet18_Weights.IMAGENET1K_V1).eval()
tf=tv.transforms.Compose([tv.transforms.Resize((224,224)),tv.transforms.ToTensor(),tv.transforms.Normalize([0.485,0.456,0.406],[0.229,0.224,0.225])])
feats={}
def hook(n):
    def f(_,__,o): feats[n]=o
    return f
m.layer2.register_forward_hook(hook('l2'));m.layer3.register_forward_hook(hook('l3'))
G=[];P=[]
with torch.no_grad():
    for r in rows:
        x=tf(Image.open(R/r['image']).convert('RGB'))[None];g=m(x)  # dispara hooks
        l2=torch.nn.functional.avg_pool2d(feats['l2'],3,1,1);l3=torch.nn.functional.interpolate(torch.nn.functional.avg_pool2d(feats['l3'],3,1,1),size=l2.shape[-2:],mode='bilinear')
        p=torch.cat([l2,l3],1)[0].flatten(1).T.numpy();P.append(p)
        G.append(torch.nn.functional.adaptive_avg_pool2d(feats['l3'],1).flatten().numpy())
G=np.stack(G);G/=np.linalg.norm(G,axis=1,keepdims=True)
y=np.array([r['label']!='CONFORMING' for r in rows]);sp=np.array([r['split'] for r in rows]);src=np.array(['video' if r['image'].startswith('video') else 'foto' for r in rows])
def auc(s,y):
    p,n=s[y],s[~y]; return float(np.mean([(a>b)+0.5*(a==b) for a in p for b in n])) if len(p) and len(n) else float('nan')
# (a) logística binária treinada no train
tr=sp=='train';w=np.zeros(G.shape[1]);b=0.
for _ in range(2000):
    z=1/(1+np.exp(-(G[tr]@w+b)));g=z-y[tr];w-=0.5*(G[tr].T@g/tr.sum()+1e-3*w);b-=0.5*g.mean()
sa=1/(1+np.exp(-(G@w+b)))
# (b) PatchCore-lite: memória = patches dos CONFORMING de treino (subamostrada)
mem=np.concatenate([P[i] for i in np.where(tr&~y)[0]]);rng=np.random.default_rng(0);mem=mem[rng.choice(len(mem),min(20000,len(mem)),replace=False)]
memt=torch.tensor(mem)
sb=np.array([float(torch.cdist(torch.tensor(p),memt).min(1).values.topk(10).values.mean()) for p in P])
for name,s in (('logistica',sa),('patchcore',sb)):
    for part in ('calibration','test'):
        for d in ('foto','video'):
            k=(sp==part)&(src==d);print(name,part,d,'n',k.sum(),'AUC',round(auc(s[k],y[k]),3))
np.save('../../output/sprint4-i8/scores.npy',np.stack([sa,sb]))
