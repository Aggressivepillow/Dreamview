"""Which part of the screen belongs to which part of a light, and what colour it gets. No Qt, no Windows, no network.

A picture is (width, height, bytes) with four bytes a pixel in the order blue, green, red, unused, already shrunk to a few dozen
pixels across (screen_capture.py).
"""
import math

LAYOUTS={'around':'All the way around the screen','three':'Left, top and right','bars':'Two bars, left and right','top':'One strip, matching the top edge',
         'bottom':'One strip, matching the bottom edge'}
STRIPS=('top','bottom')
CORNERS=('bottom left','top left','top right','bottom right')     # clockwise, seen from the front
CLOCKWISE=('left','top','right','bottom')                          # the side that starts at each of those corners
DEPTH=0.2          # how far in from the edge to look, as a share of the screen height
VIVID=1.35         # averages look washed out on a wall
PUNCHY=2.6         # and this much at full punch,
LIFT=0.35          # when a dim color is also raised toward full strength: the power of its strongest channel, 1 leaves it
DARK,LIT=16,56     # an LED shows a faint tint as a clear color: off up to DARK (strongest channel of 255), in full from LIT
RED=(255,0,0)
PULSE_HZ=1.5       # flashes a second. The accessibility limit for flashing is 3; keep this well under it.
DIM=0.15
SIDE_COLORS={'left':(255,0,0),'top':(0,255,0),'right':(0,0,255),'bottom':(255,255,255)}


def path(layout,corner,clockwise):
    """[(side, clockwise)] in the order the light runs, from its first segment."""
    if layout in STRIPS:return [(layout,clockwise)]
    if layout=='bars':
        order=('left','right') if 'left' in corner else ('right','left');up='bottom' in corner
        return [(side,(side=='left')==up) for side in order]
    if layout=='three':corner='bottom left' if clockwise else 'bottom right'
    i=CORNERS.index(corner)
    sides=[(CLOCKWISE[(i+k)%4],True) for k in range(4)] if clockwise else [(CLOCKWISE[(i-1-k)%4],False) for k in range(4)]
    return [s for s in sides if layout!='three' or s[0]!='bottom']


def _length(side,w,h):return h if side in ('left','right') else w


def _along(side,forward,x,y):
    """How far along its side a point is, 0 to 1."""
    u={'left':1-y,'top':x,'right':y,'bottom':1-x}[side]
    return u if forward else 1-u


def point(side,forward,u):
    u=u if forward else 1-u
    return {'left':(0,1-u),'top':(u,0),'right':(1,u),'bottom':(1-u,1)}[side]


def at(route,w,h,t):
    """(side, forward, share of that side) at t, 0 to 1, along the whole light."""
    left=t*sum(_length(s,w,h) for s,_ in route)
    for side,forward in route:
        size=_length(side,w,h)
        if left<=size:return side,forward,left/size
        left-=size
    return route[-1][0],route[-1][1],1.0


def sides(route,count,w,h):return [at(route,w,h,(i+0.5)/count)[0] for i in range(count)]


def pattern(route,count,w,h):
    """The test colours: one per side, or for a strip its left half red and its right half blue, so that its direction shows too."""
    if len(route)>1:return [SIDE_COLORS[s] for s in sides(route,count,w,h)]
    return [SIDE_COLORS['left' if point(*at(route,w,h,(i+0.5)/count))[0]<0.5 else 'right'] for i in range(count)]


WARNING={'yellow':(255,170,0),'red':(255,0,0)}


def warning(percent,yellow,red):
    """'yellow', 'red' or None for a reading of so many percent."""
    return 'red' if percent<red else 'yellow' if percent<yellow else None


def level(route,count,w,h,value,color):
    """A level bar, 0 to 1: a strip fills from its left end, anything with sides from the bottom up. The lowest section stays lit."""
    spots=[point(*at(route,w,h,(i+0.5)/count)) for i in range(count)]
    height=[x if len(route)==1 else 1-y for x,y in spots];least=min(height)
    return [color if v<=max(value,least) else (0,0,0) for v in height]


def zones(route,count,w,h):
    """For every segment the byte positions of its pixels."""
    total=sum(_length(s,w,h) for s,_ in route);starts={};at=0
    for side,forward in route:starts[side]=(at,forward);at+=_length(side,w,h)
    out=[[] for _ in range(count)];depth=max(1.0,h*DEPTH)
    for y in range(h):
        for x in range(w):
            cx,cy=x+0.5,y+0.5;far={'left':cx,'right':w-cx,'top':cy,'bottom':h-cy}
            side=min(starts,key=lambda s:far[s])
            if far[side]>depth:continue
            start,forward=starts[side];t=(start+_along(side,forward,cx/w,cy/h)*_length(side,w,h))/total
            out[min(count-1,int(t*count))].append((y*w+x)*4)
    for i,found in enumerate(out):
        if not found:
            px,py=point(*at(route,w,h,(i+0.5)/count));found.append((min(h-1,int(py*h))*w+min(w-1,int(px*w)))*4)
    return out


def vivid(r,g,b,amount=VIVID):
    grey=(r+g+b)/3
    return tuple(max(0.0,min(255.0,grey+(v-grey)*amount)) for v in (r,g,b))


def shade(r,g,b,punch=0.0):
    """The light's color for an average of the screen. Near black it fades out, and its tint is not strengthened.

    punch, 0 to 1, makes colors stronger and dim ones brighter.
    """
    top=max(r,g,b);k=max(0.0,min(1.0,(top-DARK)/(LIT-DARK)))
    color=vivid(r,g,b,1+(VIVID+(PUNCHY-VIVID)*punch-1)*k);top=max(color)
    if punch and top>0:
        raised=255*(top/255)**(1-(1-LIFT)*punch)/top;color=tuple(v*raised for v in color)
    return tuple(v*k for v in color)


def averages(data,places,punch=0.0):
    out=[]
    for spots in places:
        n=len(spots);out.append(shade(sum(data[i+2] for i in spots)/n,sum(data[i+1] for i in spots)/n,sum(data[i] for i in spots)/n,punch))
    return out


def glide(old,new,share):
    if old is None or len(old)!=len(new):return list(new)
    return [tuple(a+(b-a)*share for a,b in zip(x,y)) for x,y in zip(old,new)]


def alarm(age,steady=False):
    """The red of a missile warning: bright at once, then a soft pulse. Steady with reduced motion."""
    k=1.0 if steady else DIM+(1-DIM)*(0.5+0.5*math.cos(2*math.pi*PULSE_HZ*age))
    return tuple(v*k for v in RED)


def finished(colors,brightness):
    return [tuple(max(0,min(255,round(v*brightness/100))) for v in c) for c in colors]
