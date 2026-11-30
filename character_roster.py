"""Read visible roster cells using level labels, without saved character portraits."""
import hashlib
import re
import cv2
import numpy as np
from game_vision import crop


def roster_entries(image, ocr, settings, boxes=None):
    roi = settings['roster_roi']
    result = []
    if boxes is None:
        boxes=ocr.boxes(crop(image,roi))
    else:
        offset=np.array([round(image.width*roi[0]),round(image.height*roi[1])])
        boxes=[(np.asarray(p)-offset,t,c) for p,t,c in boxes
               if roi[0] <= np.asarray(p)[:,0].mean()/image.width <= roi[2]
               and roi[1] <= np.asarray(p)[:,1].mean()/image.height <= roi[3]]
    if settings.get('cell_level_fallback') and settings.get('column_centers'):
        # Merged neighbouring labels can hide a cell from the detector. Re-read
        # only missing cells on rows evidenced by visible level text.
        boxes=list(boxes)
        anchors=[]
        occupied=[]
        for points,text,confidence in boxes:
            if float(confidence)<.6 or '级' not in str(text):continue
            center=np.asarray(points).mean(axis=0)
            y=roi[1]+center[1]/image.height
            if y+.098>roi[3]+.005:continue
            if not any(abs(y-other)<.012 for other in anchors):anchors.append(y)
            if confidence>=.8 and re.search(r'(?:等级|级)[:：]?\s*(\d{1,2})(?!\d)',str(text)):
                occupied.append((roi[0]+center[0]/image.width-.008,y))
        for y in anchors:
            for x in settings['column_centers']:
                if any(abs(x-ox)<.026 and abs(y-oy)<.012 for ox,oy in occupied):continue
                # A tighter vertical crop can isolate labels from bright artwork.
                for left, top, right, bottom in ((-.010,-.015,.032,.014), (-.017,-.010,.028,.010)):
                    label=crop(image,[x+left,y+top,x+right,y+bottom])
                    label=label.resize((label.width*3,label.height*3))
                    text=ocr.single_line(label)
                    match=re.fullmatch(r'\s*(?:等?级)\s*[:：]?\s*(\d{1,2})\s*',str(text))
                    if not match or not 1<=int(match[1])<=60:continue
                    px=(x+.008-roi[0])*image.width;py=(y-roi[1])*image.height
                    points=np.array([[px-5,py-5],[px+5,py-5],[px+5,py+5],[px-5,py+5]])
                    boxes.append((points,'等级:'+match[1],.99))
                    break
    for points, text, confidence in boxes:
        match = re.search(r'(?:等级|级)[:：]?\s*(\d{1,2})(?!\d)', str(text))
        if not match or confidence < .8 or not 1 <= int(match[1]) <= 60:
            continue
        points = np.asarray(points)
        x = roi[0] + points[:, 0].mean()/image.width - .008
        columns = settings.get('column_centers')
        if columns:
            x = min(columns,key=lambda value:abs(value-x))
        y = roi[1] + points[:, 1].mean()/image.height
        # Only fully visible portrait cells can be selected.
        if y + .098 > roi[3] + .005:
            continue
        art = crop(image, [x-.024,y+.026,x+.024,y+.098]).convert('L').resize((12,12))
        gray = np.asarray(art)
        fingerprint = hashlib.sha256(np.packbits(gray > gray.mean()).tobytes()).hexdigest()[:20]
        hsv = cv2.cvtColor(np.asarray(crop(image,[x-.034,y-.012,x+.034,y+.113]).convert('RGB')),cv2.COLOR_RGB2HSV)
        cyan = cv2.inRange(hsv,np.array([75,35,120]),np.array([110,255,255])) > 0
        horizontal = cyan.mean(axis=1)
        # Artwork can reach the inner border on both sides. The selection glow
        # extends outside the portrait and forms a vertical line there.
        sides = cyan[round(cyan.shape[0]*.19):round(cyan.shape[0]*.71)]
        left_glow_width = max(1, round(image.width*.006))
        right_edge_width = max(1, round(image.width*.011))
        selected = (
            float(sides[:, :left_glow_width].mean(axis=0).max()) > .55
            and float(sides[:, -right_edge_width:].mean(axis=0).max()) > .45
            and float(horizontal[:max(2,round(image.height*.030))].max()) > .40
            and float(horizontal[-max(2,round(image.height*.035)):].max()) > .40
        )
        level_hsv = cv2.cvtColor(np.asarray(crop(image,[x-.010,y-.012,x+.025,y+.010]).convert('RGB')),cv2.COLOR_RGB2HSV)
        gold = cv2.inRange(level_hsv,np.array([18,125,165]),np.array([38,255,255]))
        portrait=crop(image,[x-.024,y+.026,x+.024,y+.098]).convert('L').resize((24,32))
        result.append(dict(level=int(match[1]),position=(x,y+.050),selected=selected,
                           portrait=np.asarray(portrait,dtype=np.uint8).tobytes().hex(),
                           maxed=float((gold>0).mean()) > .075,key=fingerprint))
    return sorted(result,key=lambda row:(round(row['position'][1]/.045),row['position'][0]))
