"""The saved choices, in %LOCALAPPDATA%\\Dreamview. The passphrase is not among them (passphrase_store.py)."""
import json
import os
from pathlib import Path

from .effects import EFFECTS,HEX
from .game_telemetry import READINGS
from .govee_lan import DEVICE,MODEL,MOST,private
from .screen_colors import CORNERS,LAYOUTS

FILE='settings.json'
LIMIT=64*1024
MANY=16             # lights
DEFAULTS=dict(on=False,match=True,missile=True,games_only=True,steady=False,brightness=80,punch=50,autostart=True,close_to_tray=True,pc_lights=True,pc_colors=True,pc_only_sc=True,pc_shields=True,pc_turned=False,lights=[])
LIGHT=dict(name='',address='',model='',device='',segments=10,layout='around',corner='bottom left',clockwise=True,screen='',streams=True,
           linked=True,effect='static',color='#9b00ff',color2='#38b6ff',speed=30,rest=True,rest_color='#00e5c8',
           warns='hull',yellow=75,red=40,bar=False,bar_color='#0050ff')


def folder():
    base=os.environ.get('DREAMVIEW_DATA')
    if base:return Path(base)
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')/'Dreamview'


def allowed(key,value):
    if key=='address':return value==private(value)
    if key=='model':return not value or bool(MODEL.match(value))
    if key=='device':return not value or bool(DEVICE.match(value))
    if key=='segments':return 1<=value<=MOST
    if key=='brightness':return 5<=value<=100
    if key=='punch':return 0<=value<=100
    if key=='speed':return 1<=value<=100
    if key=='warns':return not value or value in READINGS
    if key in ('yellow','red'):return 1<=value<=100
    if key=='effect':return value in EFFECTS
    if key in ('color','color2','rest_color','bar_color'):return bool(HEX.match(value))
    if key=='layout':return value in LAYOUTS
    if key=='corner':return value in CORNERS
    return len(value)<=(40 if key=='name' else 200) if key in ('name','screen') else True


def cleaned(raw,defaults):
    return {k:raw[k] if type(raw.get(k)) is type(d) and allowed(k,raw[k]) else d for k,d in defaults.items()}


def light(raw):
    out=cleaned(raw,LIGHT)
    if 'warns' not in raw and not out['linked']:out['warns']=''          # unlinked before warnings: the game still changes nothing
    if 'rest_color' not in raw and out['color']=='#8f6bff':out['color']=LIGHT['color']         # 0.4.0's default, never chosen
    return out


def checked(raw):
    raw=raw if isinstance(raw,dict) else {};out=cleaned(raw,DEFAULTS)
    lights=out['lights'] if 'lights' in raw else [raw] if raw.get('address') else []         # 0.1.0 kept its one light at the top level
    out['lights']=[x for x in (light(l) for l in lights[:MANY] if isinstance(l,dict)) if x['address']];return out


def load(data):
    """Saved choices, with defaults for anything missing or damaged."""
    try:
        with (Path(data)/FILE).open('rb') as f:raw=f.read(LIMIT+1)
        return checked(json.loads(raw.decode('utf-8'))) if len(raw)<=LIMIT else checked(None)
    except (OSError,ValueError,RecursionError):return checked(None)


def save(data,values):
    """Whole file or nothing: a crash leaves the old one. Raises OSError."""
    path=Path(data)/FILE;path.parent.mkdir(parents=True,exist_ok=True);part=path.with_name(FILE+'.partial')
    try:part.write_text(json.dumps(checked(values),indent=1),encoding='utf-8');os.replace(part,path)
    finally:part.unlink(missing_ok=True)
