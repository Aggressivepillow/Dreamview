"""Lights that follow the game: the colours at the edges of the screen, red on a missile warning, and yellow or red when what a light watches runs low.

One background thread for all lights (Rig), which runs only while the switch is on; a Sync is one light and its next step. The red comes from the game's missile warning light in telemetry; the game
does not tell a lock from a missile in the air. Works without the screen: the red alone never takes a picture.
"""
import threading
import time
from dataclasses import dataclass

from . import effects,govee_lan,settings
from .game_telemetry import READINGS
from . import screen_colors as colors

FPS=20
WHOLE_FPS=4            # the ordinary colour command is not made for streaming
IDLE=0.25
LOOK=1.0               # how often to see whether a game fills the screen
RETRY=3.0
HOLD=1.5               # the red stays this long after the last warning, so a blinking light does not restart it
REPEAT=0.5             # a still picture is sent again this often
TEST=8.0
GLIDE=0.4
SETTLE=30.0            # a still color is repeated this long, then left alone so that the phone app or a voice assistant can change it
STAR_CITIZEN='starcitizen.exe'
RESTING=(255,190,120)  # a light that can't stream does not go back to its own colour by itself; leave it a warm white


@dataclass(frozen=True)
class Config:
    address:str
    segments:int=10
    layout:str='around'
    corner:str='bottom left'
    clockwise:bool=True
    screen:tuple=(0,0)
    match:bool=True
    missile:bool=True
    games_only:bool=True
    streams:bool=True
    brightness:int=80
    steady:bool=False
    effect:str=''               # '' is linked: the game decides. Otherwise one of effects.EFFECTS, and the game changes nothing.
    color:tuple=(255,255,255)
    color2:tuple=(255,255,255)
    speed:int=30
    rest:tuple|None=None        # the color of a linked light while there is no game; None gives it back to its own
    warns:str=''                # one of READINGS, or '' for none. Also on an unlinked light.
    yellow:int=75               # percent: below this the light is yellow,
    red:int=40                  # and below this red
    bar:bool=False              # a level bar in bar_color while there is a reading, not only a color when it is low
    bar_color:tuple=(0,80,255)
    punch:int=0                 # 0 to 100: how much stronger and brighter than the screen's own colors


def windows_screen(at):
    from .screen_capture import Screen
    return Screen(*at)


def windows_filled(at):
    from .screen_capture import filled
    return filled(*at)


def windows_program(at):
    from .screen_capture import program
    return program(*at)


class Screens:
    """Shares one Screen between the lights that follow it: Windows gives a program only one per screen. One picture per round."""
    def __init__(self,make):self.make=make;self.open_ones={};self.round=0
    def open(self,at):
        real=self.open_ones.get(at)
        if real is None:real=self.open_ones[at]=_Real(self.make(at))
        real.users+=1;return _Handle(self,at,real)


class _Real:
    def __init__(self,screen):self.screen=screen;self.users=0;self.round=None;self.last=None


class _Handle:
    def __init__(self,pool,at,real):self.pool,self.at,self.real=pool,at,real;self.held=True
    def picture(self):
        real=self.real
        if self.pool.open_ones.get(self.at) is not real:raise OSError('It was lost. Trying again.')
        if real.round!=self.pool.round:
            try:real.last=real.screen.picture();real.round=self.pool.round
            except Exception:self.end();raise
        return real.last
    def end(self):
        if self.pool.open_ones.get(self.at) is self.real:del self.pool.open_ones[self.at];self.real.screen.close()
    def close(self):
        if not self.held:return
        self.held=False;self.real.users-=1
        if not self.real.users:self.end()


class Sync:
    def __init__(self,config,*,light=govee_lan.Light,screen=windows_screen,filled=windows_filled,clock=time.monotonic):
        self.config=config;self.make_screen=screen;self.filled=filled;self.clock=clock;self.light=light(config.address)
        self.route=colors.path(config.layout,config.corner,config.clockwise);self.places=None;self.shape=None
        self.screen=None;self.retry=0.0;self.looked=None;self.game=False;self.why='';self.on=False;self.due=[];self.ready=0.0
        self.shown=None;self.sent=None;self.sent_at=0.0;self.warned=self.began=None;self.test_until=0.0
        self.status='Starting.';self.problem='';self.next=self.still_since=0.0;self.failed=self.streaming=self.still=False
        self.readings={};self.read_at=0.0
        self.out=None;self.source=''          # what the light was last told to show, and where that came from: for the window

    def warn(self):self.warned=self.clock()

    def ship(self,readings):
        """The game's gauges as of now. True when that changes what this light shows."""
        before=self.gauge(self.clock());self.readings=readings;self.read_at=self.clock();return self.gauge(self.read_at)!=before

    def gauge(self,now):
        """(percent, 'yellow', 'red' or None) when the reading decides this light's color, else None.
        News that stopped coming, as when the game closes, counts for nothing."""
        c=self.config;value=self.readings.get(c.warns)
        if value is None or now-self.read_at>=HOLD:return None
        percent=round(value*100);low=colors.warning(percent,c.yellow,c.red)
        bar=c.bar and c.streams         # a light with one color at a time can't draw a bar
        return (percent if bar else None,low) if bar or low else None

    def filled_up(self,percent,low):
        """The warning's sections: all of them, or for a level bar those up to its height."""
        c=self.config;color=colors.WARNING.get(low,c.bar_color)
        if percent is None:return [color]*c.segments
        w,h=self.shape or (160,68)
        return colors.level(self.route,c.segments,w,h,percent/100,color)

    def test(self):self.test_until=self.clock()+TEST

    def finish(self):
        """Give the light and the screen back, whatever state they are in."""
        try:self.let_go()
        except OSError:pass
        self.drop_screen()

    def step(self,now):
        """One frame. Returns how long to wait for the next."""
        begun=self.clock();c=self.config;testing=now<self.test_until;warned=self.warned
        alarm=c.missile and not c.effect and warned is not None and now-warned<HOLD
        if not alarm:self.began=None
        elif self.began is None:self.began=now
        gauge=self.gauge(now)
        if self.looked is None or now-self.looked>=LOOK:
            self.looked=now;self.game,self.why=(c.match and not c.effect,'') if not (c.match and c.games_only and not c.effect) else self.filled(c.screen)
        if not self.game:self.drop_screen()
        resting=not (alarm or testing or gauge or self.game or c.effect)
        if resting:
            self.status=('Waiting for a game that fills the screen. '+self.why).strip() if c.match else 'Waiting for a missile warning.'
            if c.rest is None:
                if self.on:self.let_go()
                return IDLE
        still=resting or c.effect=='static' and not (testing or gauge)        # one still color needs no stream, and stays when Dreamview closes
        streams=c.streams and not still
        try:
            if self.on and (self.streaming,self.still)!=(streams,still):self.change()
            self.still=still
            self.source='missile' if alarm else 'test' if testing else 'gauge' if gauge else 'rest' if resting else 'own' if c.effect else 'screen'
            if alarm:wanted=[colors.alarm(now-self.began,c.steady)]*c.segments;self.shown=wanted;self.status='Missile warning.'
            elif testing:wanted=self.pattern();self.shown=wanted;self.status='Test: left red, right blue.' if len(self.route)==1 else 'Test: left red, top green, right blue, bottom white.'
            elif gauge:
                percent,low=gauge;wanted=self.shown=self.filled_up(percent,low)
                self.status=f'{READINGS[c.warns]} low: {low}.' if percent is None else f'{READINGS[c.warns]} {percent}%.'
            elif resting:wanted=self.shown=[c.rest]*c.segments
            elif c.effect:wanted=self.own(now);self.shown=wanted;self.status='Unlinked: '+effects.EFFECTS[c.effect].lower()+'.'
            else:
                wanted=self.seen(now)
                if wanted is None:
                    if self.problem and self.on:self.let_go()       # don't leave the last colours standing
                    return IDLE if self.problem else 1/FPS
                wanted=self.shown=colors.glide(self.shown,wanted,GLIDE);self.status='Matching the screen.'
            if not self.on:self.take(now,streams)
            self.show(colors.finished(wanted,c.brightness),now)
        except OSError as exc:self.out=None;self.status='Could not send to the lights ('+type(exc).__name__+'). Check the address and your network.';return RETRY
        if still:return IDLE
        return max(0.001,1/FPS-(self.clock()-begun))

    def own(self,now):
        c=self.config;count=c.segments if c.streams else 1
        return effects.shown(c.effect,count,now,c.color,c.color2,c.speed)

    def pattern(self):
        w,h=self.shape or (160,68)
        return colors.pattern(self.route,self.config.segments,w,h)

    def seen(self,now):
        """The colours of the screen, or None when there is no picture (yet)."""
        if self.screen is None:
            if now<self.retry:return None
            self.retry=now+RETRY
            try:self.screen=self.make_screen(self.config.screen)
            except OSError as exc:self.problem=self.status='No picture of the screen: '+str(exc);return None
        try:picture=self.screen.picture()
        except OSError as exc:
            self.drop_screen();self.problem=self.status='No picture of the screen: '+str(exc);self.retry=now+0.5;return None
        self.problem=''
        if picture is None:return None
        w,h,data=picture
        if self.shape!=(w,h) or self.places is None:self.shape=(w,h);self.places=colors.zones(self.route,self.config.segments,w,h)
        return colors.averages(data,self.places,self.config.punch/100)

    def take(self,now,streams):
        """Switch the light on and into streaming. Commands sent back to back get lost, and so does a single start at times."""
        self.light.send(govee_lan.turn(True))          # raises without a network, as just after Windows starts: then all of this is tried again
        self.on=True;self.streaming=streams;self.sent=None;self.still_since=now
        self.due=[(now+0.2,govee_lan.stream(True)),(now+0.7,govee_lan.stream(True))] if streams else []
        self.ready=now+(0.25 if streams else 0.2)

    def show(self,wanted,now):
        while self.due and self.due[0][0]<=now:self.light.send(self.due.pop(0)[1])
        if now<self.ready:return
        if not self.streaming:
            one=tuple(round(sum(c[i] for c in wanted)/len(wanted)) for i in range(3))
            if (one!=self.sent or now-self.sent_at>=2 and not (self.still and now-self.still_since>SETTLE)) and now-self.sent_at>=1/WHOLE_FPS:self.light.send(govee_lan.whole(one));self.sent=one;self.sent_at=now;self.out=[one]
        elif wanted!=self.sent or now-self.sent_at>=REPEAT:self.light.send(govee_lan.frame(wanted));self.sent=wanted;self.sent_at=now;self.out=wanted

    def change(self):
        """Between streaming and a still color: start afresh, without a moment of other colors."""
        self.on=False;self.out=None;self.due=[]
        if self.streaming:self.light.send(govee_lan.stream(False))

    def let_go(self):
        """Give the light back to its own colours. A still color is left on."""
        if not self.on:return
        self.on=False;self.shown=self.out=None;self.due=[]
        if self.streaming:self.light.send(govee_lan.stream(False))
        elif not self.still:self.light.send(govee_lan.whole(RESTING))

    def drop_screen(self):
        if self.screen is not None:self.screen.close();self.screen=None
        self.retry=0.0


class Rig:
    """All the lights, on one thread. A light that fails does not stop the others."""
    def __init__(self,configs,*,light=govee_lan.Light,screen=windows_screen,filled=windows_filled,clock=time.monotonic,program=windows_program):
        self.configs=list(configs);self.clock=clock;self.screens=Screens(screen);self.lamps=[];self.wake=threading.Event();self.readings={};self.read_at=0.0;self.ending=False;self.thread=None
        self.pc=None;self.pc_warning=self.pc_colors=self.pc_shields=self.pc_turned=False;self.warned=self.began=self.game_color=None          # the PC's own lights (pc_link.py)
        self.pc_only_sc=False;self.program=program;self.playing={}          # screen: (when looked, whether Star Citizen fills it)
        try:
            for c in self.configs:self.lamps.append(Sync(c,light=light,screen=self.screens.open,filled=filled,clock=clock))
        except BaseException:
            for lamp in self.lamps:lamp.light.close()
            raise

    # Called from the window --------------------------------------------------------------------------------------
    def start(self):self.thread=threading.Thread(target=self.run,name='dreamview-lights',daemon=True);self.thread.start()

    def ended(self):return self.thread is not None and not self.thread.is_alive()

    def lamp(self,address):return next((x for x in self.lamps if x.config.address==address),None)

    def warn(self):
        """The missile light is on now. Call again while it stays on. Safe from any thread."""
        now=self.clock();fresh=self.pc is not None and (self.warned is None or now-self.warned>=HOLD);self.warned=now
        for lamp in self.lamps:fresh|=lamp.warned is None or now-lamp.warned>=HOLD;lamp.warned=now
        if fresh:self.wake.set()         # once per warning: a light that can't be reached keeps its longer wait

    def ship(self,readings):
        """The game's gauges from the latest frame. Safe from any thread. Kept, with the time, in readings and read_at."""
        self.readings=readings;self.read_at=self.clock();changed=False
        for lamp in self.lamps:changed|=lamp.ship(readings)
        if changed:self.wake.set()

    def test(self,address):
        lamp=self.lamp(address)
        if lamp is not None:lamp.test();self.wake.set()

    def stop(self,wait=1.0):
        self.ending=True;self.wake.set()
        if self.thread is not None:self.thread.join(wait)

    # The thread --------------------------------------------------------------------------------------------------
    def run(self):
        try:
            while not self.ending:
                urgent=self.wake.is_set();self.wake.clear();pause=self.round(self.clock(),urgent)
                if not self.ending:self.wake.wait(pause) if pause>1/FPS else time.sleep(pause)
        finally:
            for lamp in self.lamps:lamp.finish();lamp.light.close()
            if self.pc is not None:self.pc.clear()

    def round(self,now,urgent=False):
        """One step for every light that is due, all with the same time so that the red pulses together. Returns how long to wait."""
        self.screens.round+=1
        for lamp in self.lamps:
            if lamp.failed or not urgent and lamp.next>now+0.5/FPS:continue
            try:lamp.next=lamp.step(now)+self.clock()
            except Exception as exc:lamp.failed=True;lamp.finish();lamp.status='Stopped ('+type(exc).__name__+'). Turn the lights off and on again.'
        pause=max(0.001,min((x.next for x in self.lamps if not x.failed),default=now+IDLE)-self.clock())
        if self.pc is None:return pause
        return min(pause,1/FPS if self.feed(now) else IDLE)          # the PC goes back to its own lighting if not told for a while

    def star_citizen(self,at,now):
        looked,yes=self.playing.get(at,(None,False))
        if looked is None or now-looked>=LOOK:
            yes=self.program(at)==STAR_CITIZEN;self.playing[at]=now,yes
        return yes

    def shields(self,now):
        """(color, 0 to 1) for the RAM's bar: blue, then yellow and red as a light's bar would be. None when not flying."""
        value=self.readings.get('shields')
        if not self.pc_shields or value is None or now-self.read_at>=HOLD or not self.configs:return None
        usual=settings.LIGHT;low=colors.warning(round(value*100),usual['yellow'],usual['red'])
        return colors.finished([colors.WARNING.get(low) or effects.rgb(usual['bar_color'])],self.configs[0].brightness)[0],value

    def feed(self,now):
        """What the PC's lights should show now: the warning, else the colour of the screen, else nothing. True during a warning."""
        red=self.pc_warning and self.warned is not None and now-self.warned<HOLD and bool(self.configs)
        if not red:self.began=None
        elif self.began is None:self.began=now
        if red:
            c=self.configs[0];self.pc.show(colors.finished([colors.alarm(now-self.began,c.steady)],c.brightness)[0],True);return True
        matching=[x for x in self.lamps if x.source=='screen' and x.out]
        if matching:
            seen=[c for x in matching if not self.pc_only_sc or self.star_citizen(x.config.screen,now) for c in x.out]
            self.game_color=tuple(round(sum(c[i] for c in seen)/len(seen)) for i in range(3)) if seen else None
        elif not any(x.source in ('missile','gauge') and x.out for x in self.lamps):self.game_color=None          # a warning on the other lights only is not the end of the game
        color=self.game_color if self.pc_colors else None;bar=self.shields(now)
        if color is None and bar is None:self.pc.clear()
        else:self.pc.show(color,False,bar,self.pc_turned)
        return False
