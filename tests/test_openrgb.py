"""Against a stand-in OpenRGB server on a loopback port that speaks the documented protocol."""
import socket
import struct
import threading
import time
import unittest

from dreamview import openrgb as o


def text(s):return struct.pack('<H',len(s)+1)+s.encode()+b'\0'


def mode(name,flags,colors=0):return text(name)+struct.pack('<iI',0,flags)+struct.pack('<9I',*range(9))+struct.pack('<H',colors)+bytes(4*colors)


def description(leds,active,version=3):
    body=struct.pack('<i',1)+text('Stand-in')+b''.join(text(x) for x in ('maker','what','1','s','here'))
    body+=struct.pack('<Hi',2,active)+mode('Direct',o.PER_LED)+mode('Rainbow',1,2)
    body+=struct.pack('<H',1)+text('zone')+struct.pack('<iIII',1,leds,leds,leds)+struct.pack('<H',8+4)+bytes(12)
    body+=struct.pack('<H',leds)+b''.join(text('led')+bytes(4) for _ in range(leds))
    body+=struct.pack('<H',leds)+b''.join(bytes((10+i,20,30,0)) for i in range(leds))
    return struct.pack('<I',len(body)+4)+body


class Stand:
    def __init__(self,devices):
        self.devices=devices;self.got=[];self.socket=socket.create_server(('127.0.0.1',0));self.address=self.socket.getsockname()
        threading.Thread(target=self.serve,daemon=True).start()
    def serve(self):
        while True:
            try:c,_=self.socket.accept()
            except OSError:return
            with c,c.makefile('rb') as f:
                while head:=f.read(16):
                    _,index,kind,size=struct.unpack('<4sIII',head);data=f.read(size);self.got.append((index,kind,data))
                    reply=None
                    if kind==o.PROTOCOL:reply=struct.pack('<I',5)
                    if kind==o.COUNT:
                        c.sendall(b'ORGB'+struct.pack('<III',0,100,0));reply=struct.pack('<I',len(self.devices))          # also speaks up unasked
                    if kind==o.DATA:reply=self.devices[index]
                    if reply is not None:c.sendall(b'ORGB'+struct.pack('<III',index,kind,len(reply))+reply)
    def close(self):self.socket.close()


def paints(stand,index):return [d[6:] for i,k,d in stand.got if k==o.UPDATE_LEDS and i==index]


class OpenRGB(unittest.TestCase):
    def stand(self,*devices):
        s=Stand(list(devices));self.addCleanup(s.close);return s

    def flasher(self,stand,**kw):
        f=o.Flasher(server=lambda:o.Server(stand.address),**kw);f.start();self.addCleanup(f.stop);return f

    def wait(self,check):
        end=time.monotonic()+5
        while not check() and time.monotonic()<end:time.sleep(0.02)
        self.assertTrue(check())

    def test_flashes_red_then_puts_everything_back(self):
        s=self.stand(description(3,0),description(2,1),description(0,0));f=self.flasher(s,steady=True,brightness=50);f.warn(0.3)
        self.wait(lambda:f.status.startswith('Last warning flashed 2'));f.stop()
        self.assertEqual([k for i,k,_ in s.got if i==0][:3],[o.PROTOCOL,o.NAME,o.COUNT])
        self.assertEqual([i for i,k,_ in s.got if k==o.CUSTOM],[0,1])                      # the one without lights is left alone
        red=bytes((128,0,0,0));self.assertEqual(paints(s,0)[0],red*3);self.assertEqual(paints(s,1)[-1],red*2)
        self.assertEqual(paints(s,0)[-1],b''.join(bytes((10+i,20,30,0)) for i in range(3)))          # per-light mode: its colors come back
        restored={i:d for i,k,d in s.got if k==o.UPDATE_MODE}
        self.assertEqual(restored[0][4:],struct.pack('<i',0)+mode('Direct',o.PER_LED));self.assertEqual(restored[1][4:],struct.pack('<i',1)+mode('Rainbow',1,2))
        for d in restored.values():self.assertEqual(struct.unpack('<I',d[:4])[0],len(d))

    def test_a_warning_that_goes_on_is_one_flash_and_stop_puts_back(self):
        s=self.stand(description(2,0));f=self.flasher(s)
        for _ in range(5):f.warn(5);time.sleep(0.1)
        self.wait(lambda:len(paints(s,0))>3);f.stop();self.wait(lambda:any(k==o.UPDATE_MODE for _,k,_ in s.got));self.assertEqual([k for _,k,_ in s.got].count(o.CUSTOM),1)
        self.assertGreater(len({p[:1] for p in paints(s,0)[:-1]}),1)          # it pulses

    def test_says_when_openrgb_is_not_there_or_talks_nonsense(self):
        closed=socket.create_server(('127.0.0.1',0));address=closed.getsockname();closed.close()
        f=o.Flasher(server=lambda:o.Server(address));f.until=f.clock()+1;f.flash();self.assertEqual(f.status,o.CLOSED)
        for kind in (TimeoutError,ConnectionRefusedError):
            def absent(k=kind):raise k
            f=o.Flasher(server=absent);f.until=f.clock()+1;f.flash();self.assertEqual(f.status,o.CLOSED)
        s=self.stand(b'\x01\x02');f=o.Flasher(server=lambda:o.Server(s.address));f.until=f.clock()+1;f.flash();self.assertIn('ValueError',f.status)

    def test_only_this_pc(self):self.assertEqual(o.ADDRESS,('127.0.0.1',6742))


if __name__=='__main__':unittest.main()
