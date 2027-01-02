"""The PC's own lighting, in the files the PC engine (ClosedRGB) reads. Dreamview only writes them; the engine drives the hardware.

The engine applies its `Startup` profile within a second of the file changing, and re-reads the cooler screen's mode and the reconnect request, so
nothing here needs administrator rights. The formats are ClosedRGB's own (its `Profile.cpp` and `Config.cpp`), so its window reads what is written here.
"""
import os
import shutil
import time
from dataclasses import dataclass,replace
from pathlib import Path

STARTUP='Startup'
BEFORE='Before Dreamview'          # the startup lighting as Dreamview first found it
LIMIT=256*1024
# The engine's names for the devices, which its files are keyed by.
DEVICES={'X870E AORUS PRO X3D ICE':'Motherboard headers','X870E onboard LEDs (chipset)':'Motherboard onboard LEDs',
         'ENE DRAM (0x70)':'RAM stick 1','ENE DRAM (0x71)':'RAM stick 2','ENE DRAM (0x72)':'RAM stick 3','ENE DRAM (0x73)':'RAM stick 4',
         'Corsair Commander Core XT':'Commander Core XT (pump and fans)'}
SCREEN_DEVICE='ASUS Ryujin LCD'          # takes no color
SCREENS={'off':'Left to other programs','text':'Text page','stream':'Live screen: CPU temperature, speed and load'}
PURPLE,WHITE,TURQUOISE=(128,0,255),(255,255,255),(64,224,208)
# name: color, speed, palette; as the engine has them built in.
EFFECTS={'Static':((114,140,217),1.0,()),'Breathing':(WHITE,1.0,()),'Color Cycle':((255,0,0),0.5,()),'Starlight':(WHITE,1.5,()),
         'Raindrops':((100,180,255),1.2,()),'Wave':((114,140,217),0.8,()),'Spectrum':(WHITE,0.6,()),
         'Color Fade':(WHITE,1.0,(WHITE,PURPLE,TURQUOISE)),'Pattern':(PURPLE,1.0,(PURPLE,WHITE,TURQUOISE)),'Spin':(PURPLE,1.0,(PURPLE,WHITE,TURQUOISE)),
         'Glitch':((0,240,255),1.0,((0,240,255),(255,43,214),PURPLE)),'Solid Glitch':(WHITE,1.0,(WHITE,PURPLE,(0,240,255))),'Off':((0,0,0),0.0,())}
PICKS={'Purple':PURPLE,'White':WHITE,'Baby blue':(137,207,240),'Turquoise':TURQUOISE}
MOST_COLORS=8


@dataclass(frozen=True)
class Look:
    effect:str='Static'
    color:tuple=(114,140,217)
    speed:float=1.0
    brightness:float=1.0
    hue:float=0.0
    saturation:float=1.0
    reverse:bool=False
    palette:tuple=()


def look(effect):
    """A newly chosen effect, as the engine starts it."""
    color,speed,palette=EFFECTS[effect]
    return Look(effect,color,speed,0.0 if effect=='Off' else 1.0,0.0,0.0 if effect=='Off' else 1.0,False,palette)


def folder():
    base=os.environ.get('CLOSEDRGB_CONFIG_DIR')
    if base:return Path(base)
    return Path(os.environ.get('APPDATA') or Path.home()/'AppData'/'Roaming')/'ClosedRGB'


def safe_name(name):
    return 0<len(name)<=64 and name[0]!='.' and name==name.strip() and all(c.isascii() and (c.isalnum() or c in ' -_.') for c in name)


def escape(text):return text.replace('%','%25').replace(',','%2C').replace('\n','%0A').replace('\r','%0D')


def unescape(text):
    parts=text.split('%');out=parts[0]
    for p in parts[1:]:
        code=p[:2].upper();known={'25':'%','2C':',','0A':'\n','0D':'\r'}.get(code)
        out+=known+p[2:] if known else '%'+p
    return out


def hexed(color):return '%02x%02x%02x'%tuple(color)


def rgb(fields):
    out=tuple(int(f) for f in fields)
    if len(out)!=3 or not all(0<=c<=255 for c in out):raise ValueError('color')
    return out


def parse(text):
    """{device: Look} from a profile of any of the engine's three formats, or its defaults.cfg. A damaged line is skipped, as the engine does."""
    form=1;out={}
    for line in text.split('\n'):
        line=line.rstrip('\r')
        if line.startswith('# format: '):
            form=int(line[10:]) if line[10:].isdigit() else form
        if not line or line.startswith('#'):continue
        f=line.split(',');tail=13 if form>=3 else 12 if form==2 else 4
        if len(f)<tail+1:continue
        base=len(f)-tail
        try:
            color=rgb(f[base:base+3]);name=unescape(f[base+3]);effect=next((e for e in EFFECTS if e.lower()==name.lower()),'Static')
            if form==1:made=replace(look(effect),color=color)
            else:
                speed,brightness,hue,saturation=(float(x) for x in f[base+4:base+8])
                palette=[]
                for item in (f[base+12].split(';') if form>=3 else ()):
                    if len(item.lstrip('#'))==6:palette.append(tuple(bytes.fromhex(item.lstrip('#'))))
                made=Look(effect,rgb(f[base+9:base+12]),max(0.0,min(100.0,speed)),max(0.0,min(1.0,brightness)),max(0.0,min(1.0,hue)),
                          max(0.0,min(1.0,saturation)),int(f[base+8])==1,tuple(palette))
        except ValueError:continue
        out[unescape(','.join(f[:base]))]=made
    return out


def render(name,looks):
    lines=['# ClosedRGB Profile: '+name,'# format: 3']
    for device,x in looks.items():
        shown=x.palette[0] if x.palette else x.color
        lines.append(','.join([escape(device),*map(str,shown),escape(x.effect),*(f'{v:g}' for v in (x.speed,x.brightness,x.hue,x.saturation)),
                               '1' if x.reverse else '0',*map(str,x.color),';'.join(map(hexed,x.palette))]))
    return '\n'.join(lines)+'\n'


def write(path,text):
    """Whole file or nothing, so the engine never reads half of one. Raises OSError."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);part=path.with_name(path.name+'.partial')
    try:
        part.write_text(text,encoding='utf-8',newline='\n')
        for attempt in range(20):          # the engine may have the old one open for a moment
            try:os.replace(part,path);return
            except PermissionError:
                if attempt==19:raise
                time.sleep(0.05)
    finally:part.unlink(missing_ok=True)


def read(path):
    try:
        with Path(path).open('rb') as f:raw=f.read(LIMIT+1)
    except OSError:return ''
    return raw.decode('utf-8','replace') if len(raw)<=LIMIT else ''


class Store:
    def __init__(self,where=None):self.folder=Path(where or folder())

    def path(self,name):
        if not safe_name(name):raise ValueError('name')
        return self.folder/(name+'.profile')

    def saved(self):
        """The lighting the engine starts with: the Startup profile, else its older default colors."""
        return parse(read(self.path(STARTUP))) or parse(read(self.folder/'defaults.cfg'))

    def changed(self):
        try:return self.path(STARTUP).stat().st_mtime_ns
        except OSError:return 0

    def devices(self):
        """Every device that can be given a color: the known ones and any other the engine has saved."""
        return [*DEVICES,*(d for d in self.saved() if d not in DEVICES and d!=SCREEN_DEVICE)]

    def keep(self,looks):
        """Make these the startup lighting; devices not named stay as they are."""
        start=self.path(STARTUP);old=self.path(BEFORE)
        if start.is_file() and not old.exists():write(old,read(start))
        write(start,render(STARTUP,{**self.saved(),**looks}))

    def apply(self,devices,chosen):self.keep({d:chosen for d in devices})

    def profiles(self):
        try:return sorted((p.stem for p in self.folder.glob('*.profile') if safe_name(p.stem) and p.stem.lower()!=STARTUP.lower()),key=str.lower)
        except OSError:return []

    def save_profile(self,name):
        if name.lower()==STARTUP.lower():raise ValueError('name')
        path=self.path(name);looks={**parse(read(path)),**self.saved()}
        if not looks:raise ValueError('empty')
        write(path,render(name,looks));write(self.folder/'last_profile.txt',name)

    def load_profile(self,name):
        looks=parse(read(self.path(name)))
        if not looks:raise ValueError('empty')
        self.keep(looks);write(self.folder/'last_profile.txt',name)

    def screen(self):
        word=read(self.folder/'ryujin-lcd.txt').split('\n')[0].strip().lower()
        return word if word in SCREENS else 'off'

    def set_screen(self,mode):
        if mode not in SCREENS:raise ValueError('mode')
        write(self.folder/'ryujin-lcd.txt',mode+'\n')

    def preset_path(self,name):
        if not safe_name(name):raise ValueError('name')
        return self.folder/'presets'/'effects'/(name+'.epreset')

    def presets(self):
        try:return sorted((p.stem for p in (self.folder/'presets'/'effects').glob('*.epreset') if safe_name(p.stem)),key=str.lower)
        except OSError:return []

    def save_preset(self,name,x):
        """One effect and its settings, in the engine's own preset file (which has no place for an effect's color list)."""
        write(self.preset_path(name),'\n'.join([name,x.effect,*(f'{v:g}' for v in (x.brightness,x.hue,x.saturation,x.speed)),'1' if x.reverse else '0',
                                                ' '.join(map(str,x.color))])+'\n')

    def load_preset(self,name):
        lines=read(self.preset_path(name)).split('\n')
        if len(lines)<7:raise ValueError('preset')
        effect=next((e for e in EFFECTS if e.lower()==lines[1].strip().lower()),'Static')
        brightness,hue,saturation,speed=(float(v) for v in lines[2:6]);made=look(effect)
        color=rgb(lines[7].split()) if len(lines)>7 and len(lines[7].split())==3 else made.color
        return replace(made,color=color,brightness=max(0.0,min(1.0,brightness)),hue=max(0.0,min(1.0,hue)),saturation=max(0.0,min(1.0,saturation)),
                       speed=max(0.0,min(100.0,speed)),reverse=lines[6].strip()=='1')

    def log(self,lines=200):
        """The end of the engine's own log."""
        try:
            with (self.folder/'background.log').open('rb') as f:
                f.seek(0,2);f.seek(max(0,f.tell()-64*1024));raw=f.read()
        except OSError:return ''
        return '\n'.join(raw.decode('utf-8','replace').splitlines()[-lines:])

    def reconnect(self):write(self.folder/'reconnect.request',f'{time.time_ns()//1000}\n')

    def copy(self,source,target):
        """The settings files the engine's own backup takes, so either program can restore the other's. How many."""
        found=[*source.glob('*.profile'),*(source/n for n in ('defaults.cfg','last_profile.txt','gui.txt','ryujin-lcd.txt')),
               *source.glob('presets/effects/*.epreset'),*source.glob('presets/screens/*.spreset')]
        count=0
        for path in found:
            if not path.is_file():continue
            to=target/path.relative_to(source);to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,to);count+=1
        return count

    def back_up(self):return self.copy(self.folder,self.folder/'backup')

    def restore(self):return self.copy(self.folder/'backup',self.folder)
