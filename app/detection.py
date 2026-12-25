import av
from core import LABELS, MODEL

class Detector:
    def __init__(self):
        import torch
        from ultralytics import YOLO
        self.device = 0 if torch.cuda.is_available() else 'cpu'
        torch.set_num_threads(4)
        self.model = YOLO(str(MODEL),task='detect')
        self.names = {i:name.lower().strip() for i,name in self.model.names.items()}
        if set(self.names.values()) != set(LABELS):
            raise RuntimeError(f'Проверьте справочник модели {self.names}')

    def predict(self, image, size, conf):
        result = self.model.predict(image, imgsz=size, conf=conf, device=self.device,
                                    verbose=False)[0]
        for x1,y1,x2,y2,score,cls in result.boxes.data.cpu().tolist():
            box = tuple(map(round,(x1,y1,x2,y2)))
            if box[0]<box[2] and box[1]<box[3]:
                yield self.names[int(cls)],score,*box

def samples(path,rate):
    with av.open(str(path),format='mov',options={'protocol_whitelist':'file'}) as src:
        stream = src.streams.video[0]
        stream.codec_context.thread_type = 'AUTO'
        stream.codec_context.thread_count = 4
        start = None
        index = 0
        for n,frame in enumerate(src.decode(stream)):
            pts = frame.time if frame.time is not None else n/float(stream.average_rate)
            if start is None:
                start = pts
            if pts-start+1e-6 >= index/rate:
                yield round((pts-start)*1000),frame.to_ndarray(format='bgr24')
                index += 1
        if not index:
            raise ValueError('Нет кадров')
