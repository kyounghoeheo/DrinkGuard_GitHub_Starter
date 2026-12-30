"""Read only the three known recordings. No image output. Run from any folder."""
from collections import Counter
import csv
from pathlib import Path
import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
# UI templates manually verified in each clip, in seconds.
CLIPS = [
    ("1차녹화.mp4",1918, [1,5,65,75,15]),
    ("2차.mp4",1918, [2,38.2,24.5,42.6]),
    ("2차-2.mp4",1438,[0,29.6,3.2,2]),
]
LABELS=["가림 없음","접근","순간 가림","지속 가림","관찰 불가"]


def analyze(index):
    name,width,times=CLIPS[index]
    v=cv2.VideoCapture(str(HERE.parents[2]/name))
    if not v.isOpened() or v.get(3)!=width or v.get(5)!=30:
        raise ValueError(name)
    def region(a):
        return a[196:246,1555:1730] if not index else a[196:246,-365:-176]
    refs=[]
    for t in times:
        v.set(cv2.CAP_PROP_POS_MSEC,1000*t)
        refs.append(region(v.read()[1]).astype(np.float32))
    v.set(cv2.CAP_PROP_POS_FRAMES,0)
    refs=np.stack(refs)
    rows=[]
    for i in range(int(v.get(7))):
        if not v.grab():
            break
        if i%3:
            continue
        a=v.retrieve()[1]
        err=np.mean(np.abs(refs-region(a)),axis=(1,2,3))
        state=LABELS[int(err.argmin())] if err.min()<5 else '재검토'
        rows.append((name,i/30,state,round(float(err.min()),2)))
    v.release()
    print(name,len(rows),Counter(r[2] for r in rows),max(r[-1] for r in rows))
    return rows


if __name__=="__main__":
    rows=[r for i in range(3) for r in analyze(i)]
    with (HERE/"녹화_판정표.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["녹화","시각_초","우측_가림상태","화면_템플릿_평균절대차"])
        w.writerows(rows)
