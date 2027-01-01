"""Draws dreamview/icon.ico: a dark screen with colored light around it. Run again only to change the icon."""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer,QPointF,QRectF,Qt
from PySide6.QtGui import QColor,QConicalGradient,QGuiApplication,QImage,QPainter

COLORS=('#ff4d6d','#ffb03a','#54e08a','#38b6ff','#8f6bff','#e05cff','#ff4d6d')


def draw(size):
    image=QImage(size,size,QImage.Format.Format_ARGB32);image.fill(Qt.GlobalColor.transparent);p=QPainter(image);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size/64,size/64);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#232327'));p.drawRoundedRect(QRectF(1,1,62,62),14,14)
    glow=QConicalGradient(QPointF(32,32),200)
    for i,c in enumerate(COLORS):glow.setColorAt(i/(len(COLORS)-1),QColor(c))
    for grow,alpha in ((5,0.18),(2.5,0.35),(0,1)) if size>24 else ((3,1),):
        p.setOpacity(alpha);p.setBrush(glow);p.drawRoundedRect(QRectF(9-grow,15-grow,46+2*grow,34+2*grow),8+grow,8+grow)
    p.setOpacity(1);p.setBrush(QColor('#141417'));p.drawRoundedRect(QRectF(15,21,34,22),3.5,3.5);p.end();return image


def entry(size):
    image=draw(size)
    if size>=256:
        out=QBuffer();out.open(QBuffer.OpenModeFlag.WriteOnly);image.save(out,'PNG');return bytes(out.data())
    rows=b''.join(bytes(image.constScanLine(y))[:size*4] for y in range(size-1,-1,-1));mask=bytes(((size+31)//32*4)*size)
    return struct.pack('<IiiHHIIiiII',40,size,size*2,1,32,0,len(rows)+len(mask),0,0,0,0)+rows+mask


if __name__=='__main__':
    app=QGuiApplication(sys.argv);sizes=(16,20,24,32,40,48,64,256);data=[entry(s) for s in sizes];at=6+16*len(sizes);head=struct.pack('<HHH',0,1,len(sizes))
    for s,d in zip(sizes,data):head+=struct.pack('<BBBBHHII',s%256,s%256,0,0,1,32,len(d),at);at+=len(d)
    (Path(__file__).parent.parent/'dreamview'/'icon.ico').write_bytes(head+b''.join(data))
