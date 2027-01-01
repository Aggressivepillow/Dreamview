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


def show_open_one():
    """Bring the Dreamview that is already open to the front. False when its window is not found."""
    if os.name!='nt':return False
    import ctypes
    user=ctypes.WinDLL('user32');ptr=ctypes.c_void_p;user.FindWindowExW.argtypes=[ptr,ptr,ctypes.c_wchar_p,ctypes.c_wchar_p];user.FindWindowExW.restype=ptr
    user.GetClassNameW.argtypes=[ptr,ctypes.c_wchar_p,ctypes.c_int32];user.ShowWindow.argtypes=[ptr,ctypes.c_int32];user.SetForegroundWindow.argtypes=[ptr];user.IsIconic.argtypes=[ptr]
    window=None;kind=ctypes.create_unicode_buffer(64)
    for _ in range(50):
        window=user.FindWindowExW(None,window,None,NAME)
        if not window:return False
        user.GetClassNameW(window,kind,64)
        if kind.value.startswith('Qt'):           # not a folder window with the same name
            if user.IsIconic(window):user.ShowWindow(window,9)
            user.SetForegroundWindow(window);return True
    return False
