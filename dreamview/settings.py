"""The saved choices, in %LOCALAPPDATA%\\Dreamview. The passphrase is not among them (passphrase_store.py)."""
import json
import os
from pathlib import Path

from .govee_lan import MODEL,MOST,private
from .screen_colors import CORNERS,LAYOUTS

FILE='settings.json'
LIMIT=64*1024
DEFAULTS=dict(on=False,address='',model='',segments=10,layout='around',corner='bottom left',clockwise=True,screen='',match=True,
              missile=True,games_only=True,streams=True,steady=False,brightness=80)


def folder():
    base=os.environ.get('DREAMVIEW_DATA')
    if base:return Path(base)
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')/'Dreamview'


def checked(raw):
    out=dict(DEFAULTS)
    if not isinstance(raw,dict):return out
    for key,default in DEFAULTS.items():
        value=raw.get(key)
        if type(value) is not type(default):continue
        if key=='address' and value!=private(value) or key=='model' and value and not MODEL.match(value):continue
        if key=='segments' and not 1<=value<=MOST or key=='brightness' and not 5<=value<=100:continue
        if key=='layout' and value not in LAYOUTS or key=='corner' and value not in CORNERS or key=='screen' and len(value)>200:continue
        out[key]=value
    return out


def load(data):
    """Saved choices, with defaults for anything missing or damaged."""
    try:
        with (Path(data)/FILE).open('rb') as f:raw=f.read(LIMIT+1)
        return checked(json.loads(raw.decode('utf-8'))) if len(raw)<=LIMIT else dict(DEFAULTS)
    except (OSError,ValueError,RecursionError):return dict(DEFAULTS)


def save(data,values):
    """Whole file or nothing: a crash leaves the old one. Raises OSError."""
    path=Path(data)/FILE;path.parent.mkdir(parents=True,exist_ok=True);part=path.with_name(FILE+'.partial')
    try:part.write_text(json.dumps(checked(values),indent=1),encoding='utf-8');os.replace(part,path)
    finally:part.unlink(missing_ok=True)
