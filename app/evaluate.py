"""NFR-06. Input: a JSON mapping from image paths to [class,x1,y1,x2,y2] lists."""
from collections import Counter
import json
from pathlib import Path
import sys

import cv2
from core import LABELS, profile, version
from detection import Detector

def iou(a,b):
    def area(box):
        return (box[2]-box[0])*(box[3]-box[1])
    intersection = max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
    return intersection/(area(a)+area(b)-intersection)

def match(truth,predictions):
    counts = {k:Counter() for k in LABELS}
    left = list(truth)
    for kind,_,*box in sorted(predictions,key=lambda x:-x[1]):
        choices = [(i,iou(box,rect[1:])) for i,rect in enumerate(left) if rect[0]==kind]
        idx,overlap = max(choices,key=lambda pair:pair[1],default=(-1,0))
        if overlap>=.5:
            left.pop(idx)
            counts[kind]['TP']+=1
        else:
            counts[kind]['FP']+=1
    for rect in left:
        counts[rect[0]]['FN']+=1
    return counts

def run(path):
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    instances=Counter(m[0] for boxes in data.values() for m in boxes)
    if len(data)<100 or sum(not boxes for boxes in data.values())<20 or any(instances[k]<50 for k in LABELS):
        sys.exit('Требуется минимум 100 кадров, 20 пустых и по 50 экземпляров каждого класса.')
    detector=Detector()
    size,conf=profile()
    print(version(),detector.device,size,conf)
    total={k:Counter() for k in LABELS}
    for name,truth in data.items():
        loc=(path.parent/name).resolve()
        if not loc.is_relative_to(path.parent.resolve()):
            sys.exit('Изображение вне набора')
        image=cv2.imread(str(loc))
        if image is None:
            sys.exit('Не удалось открыть '+name)
        h,w=image.shape[:2]
        for kind,x1,y1,x2,y2 in truth:
            if kind not in LABELS or not (0<=x1<x2<=w and 0<=y1<y2<=h):
                sys.exit('Ошибка разметки '+name)
        for kind,counts in match(truth,detector.predict(image,size,conf)).items():
            total[kind].update(counts)
    passed=True
    for kind,c in total.items():
        tp,fp,fn=c['TP'],c['FP'],c['FN']
        precision=tp/max(1,tp+fp)
        recall=tp/(tp+fn)
        print(kind,f'TP={tp} FP={fp} FN={fn} Precision={precision} Recall={recall}')
        passed &= precision>=.8 and recall>=.8
    sys.exit(0 if passed else 1)

if __name__=='__main__':
    run(Path(sys.argv[1]))
