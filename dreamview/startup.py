"""Starting with Windows: one value under the current user's Run key, no administrator. Only the packaged program uses it."""
import os
import sys

NAME='Dreamview'
RUN=r'Software\Microsoft\Windows\CurrentVersion\Run'
APPROVED=r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'     # where Task Manager keeps its own off switch
MINIMIZED='--minimized'


def command():return f'"{sys.executable}" {MINIMIZED}'


def _drop(reg,key,name):
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,key,0,reg.KEY_SET_VALUE) as k:reg.DeleteValue(k,name)
    except FileNotFoundError:pass


def switch(on,name=NAME):
    """Raises OSError when Windows refuses. Switching on also lifts a block set in Task Manager."""
    if os.name!='nt':raise OSError('Starting with Windows needs Windows.')
    import winreg as reg
    _drop(reg,APPROVED,name)
    if not on:_drop(reg,RUN,name);return
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,RUN,0,reg.KEY_SET_VALUE) as k:reg.SetValueEx(k,name,0,reg.REG_SZ,command())


def blocked(name=NAME):
    """True when the player switched it off in Task Manager or Windows' settings."""
    if os.name!='nt':return False
    import winreg as reg
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,APPROVED) as k:value=reg.QueryValueEx(k,name)[0]
    except OSError:return False
    return isinstance(value,bytes) and bool(value) and bool(value[0]&1)


class Doorbell:
    """How a second start asks the Dreamview that is already open, perhaps only in the tray, to show its window."""
    def __init__(self,name='Dreamview-show'):
        self.name=name;self.event=None;self.win=None
        if os.name!='nt':return
        import ctypes
        self.win=ctypes.WinDLL('kernel32');ptr=ctypes.c_void_p;self.win.CreateEventW.argtypes=[ptr,ctypes.c_int32,ctypes.c_int32,ctypes.c_wchar_p];self.win.CreateEventW.restype=ptr
        self.win.WaitForSingleObject.argtypes=[ptr,ctypes.c_uint32];self.win.SetEvent.argtypes=[ptr];self.win.CloseHandle.argtypes=[ptr]
        self.event=self.win.CreateEventW(None,0,0,name)
    def ring(self):
        """True when Windows passed it on."""
        if not self.event:return False
        import ctypes
        ctypes.WinDLL('user32').AllowSetForegroundWindow(0xFFFFFFFF)          # let the open one come to the front
        return bool(self.win.SetEvent(self.event))
    def rang(self):return bool(self.event) and self.win.WaitForSingleObject(self.event,0)==0
    def close(self):
        if self.event:self.win.CloseHandle(self.event);self.event=None
