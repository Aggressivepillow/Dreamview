"""What an unlinked light shows by itself: one color, or a slow animation. No Qt, no Windows, no network."""
import colorsys
import math
import re

EFFECTS={'static':'One color','breathe':'Breathing','fade':'Fading between two colors','flow':'Two colors moving along the light',
         'rainbow':'Rainbow moving along the light'}
TWO=('fade','flow')               # effects that use the second color
HEX=re.compile(r'#[0-9a-f]{6}\Z')
SLOWEST,FASTEST=20.0,2.0          # seconds a round takes: even the fastest stays far below 3 flashes a second


def rgb(text):return tuple(int(text[i:i+2],16) for i in (1,3,5))


def period(speed):return SLOWEST+(FASTEST-SLOWEST)*(speed-1)/99


def shown(effect,count,time,color,color2,speed):
    """One color per section at this time. Lights with the same choices move together."""
    turn=time/period(speed)%1.0;wave=lambda x:0.5+0.5*math.cos(2*math.pi*x);mix=lambda k:tuple(b+(a-b)*k for a,b in zip(color,color2))
    if effect=='breathe':
        k=0.1+0.9*wave(turn);return [tuple(v*k for v in color)]*count
    if effect=='fade':return [mix(wave(turn))]*count
    if effect=='flow':return [mix(wave(i/count-turn)) for i in range(count)]
    if effect=='rainbow':return [tuple(v*255 for v in colorsys.hsv_to_rgb((i/count-turn)%1.0,1,1)) for i in range(count)]
    return [tuple(color)]*count
