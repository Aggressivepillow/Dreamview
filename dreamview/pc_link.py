"""Tells ClosedRGB, on this PC, which colour its lights should show for the moment.

A small named block of memory that ClosedRGB's tray program reads (its include/GameLink.h has the layout). Nothing goes over a network and
nothing is saved on a device. While the block is fresh ClosedRGB shows its colour; after clear(), or a couple of seconds after Dreamview
stops, however it stops, the saved ClosedRGB lighting is back.
"""
import os
import struct
import threading
import time

from . import screen_colors as colors

NAME='Local\\DreamviewPcLights'
LISTENER='Local\\ClosedRGB_GameLink'          # made by a ClosedRGB that reads the block
SIZE=20
HEADER=struct.pack('<4sI',b'DVPC',1)
TICK,COLOR=8,16
TEST=3.0


def _kernel():
    import ctypes
    from ctypes import wintypes as w
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    for name,result,args in (('CreateFileMappingW',w.HANDLE,(w.HANDLE,ctypes.c_void_p,w.DWORD,w.DWORD,w.DWORD,w.LPCWSTR)),
                             ('MapViewOfFile',ctypes.c_void_p,(w.HANDLE,w.DWORD,w.DWORD,w.DWORD,ctypes.c_size_t)),
                             ('UnmapViewOfFile',w.BOOL,(ctypes.c_void_p,)),('CloseHandle',w.BOOL,(w.HANDLE,)),
                             ('OpenMutexW',w.HANDLE,(w.DWORD,w.BOOL,w.LPCWSTR)),('GetTickCount64',ctypes.c_uint64,())):
        f=getattr(k,name);f.restype=result;f.argtypes=args
    return ctypes,k


class Memory:
    """The shared block. Raises OSError when Windows refuses."""
    def __init__(self):
        if os.name!='nt':raise OSError('Only on Windows.')
        self.ctypes,self.k=_kernel();self.view=None
        self.handle=self.k.CreateFileMappingW(self.ctypes.c_void_p(-1),None,4,0,SIZE,NAME)          # no file behind it; read and write
        if self.handle:self.view=self.k.MapViewOfFile(self.handle,2,0,0,SIZE)
        if not self.view:self.close();raise OSError('Windows did not give the shared memory.')
    def write(self,at,data):self.ctypes.memmove(self.view+at,data,len(data))
    def close(self):
        if self.view:self.k.UnmapViewOfFile(self.view);self.view=None
        if self.handle:self.k.CloseHandle(self.handle);self.handle=None


def ticks():return _kernel()[1].GetTickCount64()


def listening():
    """Whether a ClosedRGB that follows Dreamview is running."""
    if os.name!='nt':return False
    ctypes,k=_kernel();handle=k.OpenMutexW(0x00100000,False,LISTENER)
    if not handle:return ctypes.get_last_error()==5          # access denied: it is there, run as administrator
    k.CloseHandle(handle);return True


class Link:
    """Safe from any thread. Failures leave the PC lights alone and are said in `problem`."""
    def __init__(self,*,memory=Memory,tick=ticks,clock=time.monotonic,listening=listening):
        self.make,self.tick,self.clock,self.listening=memory,tick,clock,listening
        self.memory=None;self.problem='';self.lock=threading.Lock();self.test_until=self.began=0.0;self.brightness=80;self.steady=False;self.testing=False

    def show(self,color,warning=False):
        """A game's colour, or the red of a warning. Call often while it should stay. A running test goes first."""
        with self.lock:
            if not self.testing:self._write(color,warning)

    def clear(self):
        with self.lock:
            if not self.testing:self._empty()

    def test(self,brightness,steady):
        with self.lock:self.brightness,self.steady=brightness,steady;self.began=self.clock();self.test_until=self.began+TEST;self.testing=True
        self.step()

    def step(self):
        """Keeps a test going and ends it. The window calls this on its timer."""
        with self.lock:
            if not self.testing:return
            now=self.clock()
            if now<self.test_until:self._write(colors.finished([colors.alarm(now-self.began,self.steady)],self.brightness)[0],True)
            else:self.testing=False;self._empty()

    def close(self):
        with self.lock:
            self.testing=False;self._empty()
            if self.memory is not None:self.memory.close();self.memory=None

    def _write(self,color,warning):
        try:
            if self.memory is None:self.memory=self.make();self.memory.write(0,HEADER)
            self.memory.write(COLOR,bytes((*color,1 if warning else 0)))
            self.memory.write(TICK,struct.pack('<Q',self.tick()))          # last, so that a reader sees the color with it
            self.problem=''
        except OSError as exc:self.problem=str(exc)

    def _empty(self):
        if self.memory is not None:self.memory.write(TICK,bytes(8))
