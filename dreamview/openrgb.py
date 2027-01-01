"""Flashes the PC's own lights red on a missile warning, through OpenRGB's SDK server, and then puts them back as they were.

Only OpenRGB on this PC (127.0.0.1:6742). It connects when a warning starts, reads what every device shows, pulses them red for as long as the
warning lasts, restores their mode and colors and disconnects. Nothing is saved to a device. The protocol is OpenRGB's, written here from its
documentation; version 3 is asked for, which newer servers still speak.
"""
import socket
import struct
import threading
import time
from dataclasses import dataclass

from . import screen_colors as colors
from .light_sync import HOLD

ADDRESS=('127.0.0.1',6742)
VERSION=3
COUNT,DATA,PROTOCOL,NAME,UPDATE_LEDS,CUSTOM,UPDATE_MODE=0,1,40,50,1050,1100,1101
PER_LED=1<<5
RATE=12                 # updates a second: memory and motherboard lights are slow to take them
TEST=3.0
TIMEOUT=2.0
BIGGEST=4*1024*1024
MOST=64                 # devices
CLOSED='OpenRGB did not answer. Open OpenRGB and start its SDK Server.'


@dataclass(frozen=True)
class Device:
    index:int
    name:str
    mode:int
    mode_data:bytes      # the active mode exactly as the server sent it, to send back
    per_led:bool
    colors:bytes         # four bytes a light: red, green, blue, unused


class Reader:
    def __init__(self,data):self.data=data;self.at=0
    def take(self,n):
        if n<0 or self.at+n>len(self.data):raise ValueError('Short answer.')
        part=self.data[self.at:self.at+n];self.at+=n;return part
    def number(self,kind='<I'):return struct.unpack(kind,self.take(struct.calcsize(kind)))[0]
    def text(self):return self.take(self.number('<H')).rstrip(b'\0').decode('utf-8','replace')


def device(index,data,version):
    """What is needed from one device's description."""
    r=Reader(data);r.number();r.number();name=r.text()
    for _ in range(5 if version>=1 else 4):r.text()
    modes,active=r.number('<H'),r.number('<i');mode_data=b'';per_led=False
    for i in range(modes):
        start=r.at;r.text();r.number();flags=r.number();r.take(4*(9 if version>=3 else 6));r.take(4*r.number('<H'))
        if i==active:mode_data=data[start:r.at];per_led=bool(flags&PER_LED)
    for _ in range(r.number('<H')):          # zones
        r.text();r.take(16);r.take(r.number('<H'))
    for _ in range(r.number('<H')):r.text();r.take(4)          # the lights' names
    return Device(index,name,active,mode_data,per_led,r.take(4*r.number('<H')))


class Server:
    def __init__(self,address=ADDRESS):
        self.socket=socket.create_connection(address,timeout=TIMEOUT)
        try:
            self.send(0,PROTOCOL,struct.pack('<I',VERSION));self.version=min(VERSION,struct.unpack('<I',self.answer(PROTOCOL)[:4])[0])
            self.send(0,NAME,b'Dreamview\0')
        except BaseException:self.close();raise

    def send(self,index,kind,data=b''):self.socket.sendall(b'ORGB'+struct.pack('<III',index,kind,len(data))+data)

    def exactly(self,n):
        out=bytearray()
        while len(out)<n:
            part=self.socket.recv(n-len(out))
            if not part:raise OSError('OpenRGB closed the connection.')
            out+=part
        return bytes(out)

    def answer(self,kind):
        for _ in range(32):          # it may speak up by itself, for example when its device list changed
            magic,_,got,size=struct.unpack('<4sIII',self.exactly(16))
            if magic!=b'ORGB' or size>BIGGEST:raise ValueError('Not an OpenRGB server.')
            data=self.exactly(size)
            if got==kind:return data
        raise ValueError('OpenRGB did not answer the question.')

    def devices(self):
        self.send(0,COUNT);count=min(MOST,struct.unpack('<I',self.answer(COUNT)[:4])[0]);out=[]
        for i in range(count):
            self.send(i,DATA,struct.pack('<I',self.version) if self.version else b'')
            found=device(i,self.answer(DATA),self.version)
            if found.colors:out.append(found)
        return out

    def take(self,d):self.send(d.index,CUSTOM)

    def paint(self,d,data):
        body=struct.pack('<H',len(data)//4)+data;self.send(d.index,UPDATE_LEDS,struct.pack('<I',len(body)+4)+body)

    def restore(self,d):
        if d.mode_data:
            body=struct.pack('<i',d.mode)+d.mode_data;self.send(d.index,UPDATE_MODE,struct.pack('<I',len(body)+4)+body)
        if d.per_led:self.paint(d,d.colors)          # other modes make their own colors

    def close(self):self.socket.close()


class Flasher:
    """One thread that sleeps until a warning. warn() and test() are safe from any thread and never wait."""
    def __init__(self,brightness=100,steady=False,*,server=Server,clock=time.monotonic):
        self.brightness,self.steady=brightness,steady;self.make=server;self.clock=clock;self.until=0.0;self.status=''
        self.wake=threading.Event();self.ending=False;self.thread=None

    def start(self):self.thread=threading.Thread(target=self.run,name='dreamview-openrgb',daemon=True);self.thread.start()

    def warn(self,seconds=HOLD):self.until=max(self.until,self.clock()+seconds);self.wake.set()

    def test(self):self.warn(TEST)

    def cancel(self):self.until=0.0          # a flash that is running ends and puts the lights back

    def stop(self,wait=3.0):
        self.ending=True;self.wake.set()
        if self.thread is not None:self.thread.join(wait)

    def run(self):
        while not self.ending:
            self.wake.wait();self.wake.clear()
            if not self.ending and self.clock()<self.until:
                self.flash()

    def flash(self):
        """One warning, from taking the devices to giving them back."""
        server=None;taken=[]
        try:
            server=self.make();devices=server.devices()
            if not devices:self.status='OpenRGB has no lights to flash.';return
            for d in devices:taken.append(d);server.take(d)
            began=self.clock();self.status=f'Flashing {len(devices)} devices through OpenRGB.'
            while not self.ending and self.clock()<self.until:
                red=colors.finished([colors.alarm(self.clock()-began,self.steady)],self.brightness)[0]
                for d in devices:server.paint(d,bytes((*red,0))*(len(d.colors)//4))
                time.sleep(1/RATE)
            self.status=f'Last warning flashed {len(devices)} devices and put them back.'
        except (OSError,ValueError,struct.error) as exc:
            # Nothing listening shows as refused or, on Windows, sometimes as timed out.
            closed=server is None and isinstance(exc,(ConnectionError,TimeoutError))
            self.status=CLOSED if closed else 'OpenRGB did not work ('+type(exc).__name__+'). '+CLOSED;self.until=0.0
        finally:
            if server is not None:
                for d in taken:
                    try:server.restore(d)
                    except OSError:break
                server.close()
