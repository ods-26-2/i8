"""Gera a entrada do replay do I8 a partir do vídeo VER1 e das trilhas do detector local (substituto do I1)."""
import json,sys,uuid,datetime as d
from pathlib import Path
O=Path(sys.argv[1]);stride=int(sys.argv[2]) if len(sys.argv)>2 else 2
tracks=json.load(open(O/'trilhas.json'));gab=json.load(open(O/'gabarito_caixas.json'))
by_frame={}
for t in tracks:
    tid=f"T{t['track']}"
    if tid not in gab: continue
    for fi,bb in t['frames']:
        if gab[tid]['first_frame']<=fi<=gab[tid]['last_frame']: by_frame.setdefault(fi,[]).append((tid,bb))
session=str(uuid.uuid4());t0=d.datetime.now(d.timezone.utc);rows=[];truth=[]
for fi in sorted(by_frame):
    if fi%stride: continue
    cap=(t0+d.timedelta(seconds=fi/24)).isoformat(timespec='milliseconds').replace('+00:00','Z')
    for det,(tid,bb) in enumerate(sorted(by_frame[fi],key=lambda x:x[1][0])):
        rows.append(dict(source_id='file_VER1',session_id=session,frame_index=fi,detection_id=det,captured_at=cap,bbox=bb,frame_path=str((O/'quadros'/f'f{fi+1:03d}.png').resolve())))
        truth.append(dict(frame_index=fi,detection_id=det,box=tid,expected=gab[tid]['label']))
open(O/'replay_input.jsonl','w').write(''.join(json.dumps(r)+'\n' for r in rows))
json.dump(truth,open(O/'replay_gabarito.json','w'))
print(len(rows),'detecções, sessão',session)
