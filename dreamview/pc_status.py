"""What the PC engine reads off the PC: temperatures, fan speeds and the picture of the live cooler screen.

A read-only block of memory made by the engine (ClosedRGB's include/StatusLink.h has the layout). The engine fills it only while Dreamview holds
the "looking" mutex, so nothing is gathered with the window closed. Nothing is written to it from here.
"""
import os
import struct

from .pc_link import ticks

NAME='Local\\ClosedRGB_Status'
LOOKING='Local\\DreamviewWatching'
TEXT_AT,FRAME_AT=28,4096
WIDTH,HEIGHT=320,240
SIZE=FRAME_AT+WIDTH*HEIGHT*3
STALE=3000          # milliseconds


def parse(block,now):
    """({key: value}, picture bytes or None), or None if the block is not a fresh, whole one."""
    if len(block)<SIZE or block[:4]!=b'CRST':return None
    version,written,sequence,length,picture=struct.unpack_from('<IQIII',block,4)
    if version!=1 or sequence%2 or not -STALE<=now-written<=STALE or length>FRAME_AT-TEXT_AT:return None
    lines=bytes(block[TEXT_AT:TEXT_AT+length]).decode('utf-8','replace').split('\n')
    return dict(line.split('=',1) for line in lines if '=' in line),bytes(block[FRAME_AT:SIZE]) if picture else None


def words(values):
    """The readings as lines to show."""
    out=[]
    temps=[f'{name} {values[key]} °C' for key,name in (('cpu','CPU'),('gpu','GPU')) if key in values]
    if temps:out.append(', '.join(temps))
    probes=[f'probe {k[6:]} {v} °C' for k,v in values.items() if k.startswith('probe.')]
    if probes:out.append('Water '+', '.join(probes))
    fans=[f'port {k[4:]} {v} RPM' for k,v in values.items() if k.startswith('fan.')]
    if fans:out.append('Fans and pump: '+', '.join(fans))
    if values.get('commander.safety')=='1':out.append('Safety stop: a fan stopped. The Commander is back in charge of itself.')
    elif values.get('commander.live')=='1':out.append('Pump and fan ports fixed at 100%.' if values.get('commander.max')=='1' else 'Fan ports are not confirmed at 100%.')
    if values.get('commander.error'):out.append('Commander: '+values['commander.error'])
    return '\n'.join(out)


class Reader:
    """Safe to use without Windows: it then never has anything."""
    def __init__(self):self.mutex=None

    def look(self,yes):
        if os.name!='nt' or yes==(self.mutex is not None):return
        import ctypes
        from ctypes import wintypes as w
        k=ctypes.WinDLL('kernel32')
        k.CreateMutexW.restype=w.HANDLE;k.CreateMutexW.argtypes=(ctypes.c_void_p,w.BOOL,w.LPCWSTR);k.CloseHandle.argtypes=(w.HANDLE,)
        if yes:self.mutex=k.CreateMutexW(None,False,LOOKING) or None
        else:k.CloseHandle(self.mutex);self.mutex=None

    def read(self):
        if os.name!='nt':return None
        import ctypes
        from ctypes import wintypes as w
        k=ctypes.WinDLL('kernel32')
        k.OpenFileMappingW.restype=w.HANDLE;k.OpenFileMappingW.argtypes=(w.DWORD,w.BOOL,w.LPCWSTR);k.CloseHandle.argtypes=(w.HANDLE,)
        k.MapViewOfFile.restype=ctypes.c_void_p;k.MapViewOfFile.argtypes=(w.HANDLE,w.DWORD,w.DWORD,w.DWORD,ctypes.c_size_t);k.UnmapViewOfFile.argtypes=(ctypes.c_void_p,)
        handle=k.OpenFileMappingW(4,False,NAME)          # read only
        if not handle:return None
        try:
            view=k.MapViewOfFile(handle,4,0,0,SIZE)
            if not view:return None
            try:
                for _ in range(3):
                    block=ctypes.string_at(view,SIZE)
                    if block[16:20]==ctypes.string_at(view+16,4) and (out:=parse(block,ticks())):return out
                return None
            finally:k.UnmapViewOfFile(view)
        finally:k.CloseHandle(handle)
