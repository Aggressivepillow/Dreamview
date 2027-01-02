"""A tiny picture of one screen, for the lights only. Windows only.

Windows' own Desktop Duplication hands over the finished picture on the graphics card; the card shrinks it, and only a few dozen
pixels across ever reach the processor. Nothing is put inside the game, its memory is not read, the picture is not saved or sent, and it is
too small to read anything in. Use a Screen from one thread only.
"""
import ctypes
import os
from ctypes import POINTER,byref,c_int32,c_int64,c_long,c_ubyte,c_uint32,c_void_p,c_wchar

WIDE=80                  # the shrunk picture is at most this wide
BGRA=87                  # DXGI_FORMAT_B8G8R8A8_UNORM
NO_NEW_PICTURE=0x887A0027
LOST=0x887A0026          # the game changed the display mode, or the lock screen came up
DESKTOP=('Progman','WorkerW','Shell_TrayWnd','Shell_SecondaryTrayWnd')
UNLIKE_A_GAME=0x80000|0x8000000|0x80|0x20          # layered, never active, tool window, click-through: overlays
SLACK=4                  # some games stop a pixel short of the edge in windowed full screen


class CaptureError(OSError):pass


class Guid(ctypes.Structure):
    _fields_=[('a',c_uint32),('b',ctypes.c_uint16),('c',ctypes.c_uint16),('d',c_ubyte*8)]
    @classmethod
    def of(cls,text):
        import uuid
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class Rect(ctypes.Structure):_fields_=[(n,c_long) for n in ('left','top','right','bottom')]
class Point(ctypes.Structure):_fields_=[('x',c_long),('y',c_long)]
class OutputDesc(ctypes.Structure):_fields_=[('name',c_wchar*32),('at',Rect),('attached',c_int32),('rotation',c_uint32),('monitor',c_void_p)]
class DuplicationDesc(ctypes.Structure):_fields_=[(n,c_uint32) for n in ('width','height','hz','per','format','order','scaling','rotation')]+[('in_memory',c_int32)]
class FrameInfo(ctypes.Structure):
    _fields_=[('presented',c_int64),('mouse',c_int64),('frames',c_uint32),('merged',c_int32),('masked',c_int32),
              ('pointer',Point),('pointer_shown',c_int32),('metadata',c_uint32),('shape',c_uint32)]
class TextureDesc(ctypes.Structure):
    _fields_=[(n,c_uint32) for n in ('width','height','mips','layers','format','samples','quality','usage','bind','cpu','misc')]
class Mapped(ctypes.Structure):_fields_=[('data',c_void_p),('row',c_uint32),('depth',c_uint32)]


def call(obj,index,*args,types=(),result=c_int32,ok=()):
    """One COM method by its place in the interface's table. A failure raises with its code."""
    table=ctypes.cast(obj,POINTER(POINTER(c_void_p))).contents
    value=ctypes.WINFUNCTYPE(result,c_void_p,*types)(table[index])(obj,*args)
    if result is c_int32 and value<0 and value&0xffffffff not in ok:
        error=CaptureError(f'Windows refused the screen picture ({value&0xffffffff:#010x}).');error.code=value&0xffffffff;raise error
    return value


def release(obj):
    if obj:call(obj,2,result=c_uint32)


def ask(obj,guid):
    out=c_void_p();call(obj,0,byref(Guid.of(guid)),byref(out),types=(c_void_p,c_void_p));return out


def device(adapter,kind=0):
    """(device, context). kind 0 is the given graphics card, 5 is Windows' software one (tests)."""
    d3d=ctypes.WinDLL('d3d11');dev,ctx=c_void_p(),c_void_p()
    d3d.D3D11CreateDevice.argtypes=[c_void_p,c_uint32,c_void_p,c_uint32,c_void_p,c_uint32,c_uint32,c_void_p,c_void_p,c_void_p];d3d.D3D11CreateDevice.restype=c_int32
    code=d3d.D3D11CreateDevice(adapter,kind,None,0,None,0,7,byref(dev),None,byref(ctx))
    if code<0:raise CaptureError(f'No Direct3D device ({code&0xffffffff:#010x}).')
    return dev,ctx


def level(width):
    n=0
    while width>>n>WIDE:n+=1
    return n


class Shrinker:
    """Copies a texture on the graphics card, lets the card halve it again and again, and reads only the small one."""
    def __init__(self,dev,ctx,width,height):
        self.dev,self.ctx=dev,ctx;self.level=level(width);self.size=(max(1,width>>self.level),max(1,height>>self.level))
        self.big=self.small=self.view=None
        try:
            self.big=self.texture(width,height,self.level+1,0,0x28,0,1);self.small=self.texture(*self.size,1,3,0,0x20000,0)
            self.view=c_void_p();call(dev,7,self.big,None,byref(self.view),types=(c_void_p,c_void_p,c_void_p))
        except OSError:self.close();raise

    def texture(self,width,height,mips,usage,bind,cpu,misc):
        out=c_void_p();call(self.dev,5,byref(TextureDesc(width,height,mips,1,BGRA,1,0,usage,bind,cpu,misc)),None,byref(out),types=(c_void_p,)*3);return out

    def picture(self,texture):
        copy=(c_void_p,c_uint32,c_uint32,c_uint32,c_uint32,c_void_p,c_uint32,c_void_p)
        call(self.ctx,46,self.big,0,0,0,0,texture,0,None,types=copy,result=None)
        call(self.ctx,54,self.view,types=(c_void_p,),result=None)
        call(self.ctx,46,self.small,0,0,0,0,self.big,self.level,None,types=copy,result=None)
        got=Mapped();call(self.ctx,14,self.small,0,1,0,byref(got),types=(c_void_p,c_uint32,c_uint32,c_uint32,c_void_p))
        try:
            w,h=self.size
            return w,h,b''.join(ctypes.string_at(got.data+y*got.row,w*4) for y in range(h))
        finally:call(self.ctx,15,self.small,0,types=(c_void_p,c_uint32),result=None)

    def close(self):
        for name in ('view','small','big'):release(getattr(self,name));setattr(self,name,None)


def outputs():
    """Yields (adapter, output, OutputDesc) for every screen; both are released after each turn."""
    dxgi=ctypes.WinDLL('dxgi');factory=c_void_p();dxgi.CreateDXGIFactory1.argtypes=[c_void_p,c_void_p];dxgi.CreateDXGIFactory1.restype=c_int32
    if dxgi.CreateDXGIFactory1(byref(Guid.of('770aae78-f26f-4dba-a829-253c83d1b387')),byref(factory))<0:raise CaptureError('No DXGI.')
    try:
        for a in range(16):
            adapter=c_void_p()
            if call(factory,7,a,byref(adapter),types=(c_uint32,c_void_p),ok=(0x887A0002,)):break
            try:
                for o in range(16):
                    out=c_void_p()
                    if call(adapter,7,o,byref(out),types=(c_uint32,c_void_p),ok=(0x887A0002,)):break
                    try:
                        desc=OutputDesc();call(out,7,byref(desc),types=(c_void_p,));yield adapter,out,desc
                    finally:release(out)
            finally:release(adapter)
    finally:release(factory)


class Screen:
    """The screen whose top left corner is at (left, top) in Windows' coordinates."""
    def __init__(self,left,top):
        if os.name!='nt':raise CaptureError('Matching the screen needs Windows.')
        self.dev=self.ctx=self.copy=self.shrinker=None;self.held=False;self.last=None
        try:self.open(left,top)
        except BaseException:self.close();raise

    def open(self,left,top):
        for adapter,out,desc in outputs():
            if not desc.attached or (desc.at.left,desc.at.top)!=(left,top):continue
            self.dev,self.ctx=device(adapter);one=ask(out,'00cddea8-939b-4b83-a340-a685226666cc')
            try:
                self.copy=c_void_p();call(one,22,self.dev,byref(self.copy),types=(c_void_p,c_void_p))
            finally:release(one)
            about=DuplicationDesc();call(self.copy,7,byref(about),types=(c_void_p,),result=None)
            if about.rotation>1:raise CaptureError('A turned screen is not supported.')
            return
        raise CaptureError('That screen is not connected.')

    def picture(self):
        """The newest small picture, or the last one again when nothing on the screen moved. None before the first one."""
        self.let_go();info,resource=FrameInfo(),c_void_p()
        if call(self.copy,8,0,byref(info),byref(resource),types=(c_uint32,c_void_p,c_void_p),ok=(NO_NEW_PICTURE,)):return self.last
        self.held=True
        try:
            if not info.presented:return self.last         # only the mouse moved
            texture=ask(resource,'6f15aaf2-d208-4e89-9ab4-489535d34f9c')
            try:
                about=TextureDesc();call(texture,10,byref(about),types=(c_void_p,),result=None)
                if about.format!=BGRA:raise CaptureError('Unknown picture format.')
                if self.shrinker is None:self.shrinker=Shrinker(self.dev,self.ctx,about.width,about.height)
                self.last=self.shrinker.picture(texture)
            finally:release(texture)
        finally:release(resource);self.let_go()
        return self.last

    def let_go(self):
        if self.held:self.held=False;call(self.copy,14,ok=(LOST,0x887A0001))

    def close(self):
        if self.shrinker is not None:self.shrinker.close();self.shrinker=None
        for name in ('copy','ctx','dev'):release(getattr(self,name,None));setattr(self,name,None)


def windows():
    """[(Rect, class name, title, process)] of the ordinary windows, front to back. Overlays, tool windows and hidden ones are left out."""
    user=ctypes.WinDLL('user32');dwm=ctypes.WinDLL('dwmapi');out=[];visit=ctypes.WINFUNCTYPE(c_int32,c_void_p,c_void_p)
    user.EnumWindows.argtypes=[visit,c_void_p]
    for name in ('IsWindowVisible','IsIconic'):getattr(user,name).argtypes=[c_void_p]
    user.GetWindowLongW.argtypes=[c_void_p,c_int32];user.GetWindowRect.argtypes=[c_void_p,c_void_p];user.GetWindowThreadProcessId.argtypes=[c_void_p,c_void_p]
    for name in ('GetClassNameW','GetWindowTextW'):getattr(user,name).argtypes=[c_void_p,ctypes.c_wchar_p,c_int32]
    dwm.DwmGetWindowAttribute.argtypes=[c_void_p,c_uint32,c_void_p,c_uint32]
    def one(window,_):
        if not user.IsWindowVisible(window) or user.IsIconic(window) or user.GetWindowLongW(window,-20)&UNLIKE_A_GAME:return 1
        cloaked=c_uint32()
        if dwm.DwmGetWindowAttribute(window,14,byref(cloaked),4)==0 and cloaked.value:return 1        # on another desktop, or a sleeping store app
        at=Rect();kind,title=ctypes.create_unicode_buffer(64),ctypes.create_unicode_buffer(80);process=c_uint32()
        if user.GetWindowRect(window,byref(at)):
            user.GetClassNameW(window,kind,64);user.GetWindowTextW(window,title,80);user.GetWindowThreadProcessId(window,byref(process))
            out.append((at,kind.value,title.value,process.value))
        return 1
    user.EnumWindows(visit(one),None);return out


def covers(at,screen):return at.left<=screen.left+SLACK and at.top<=screen.top+SLACK and at.right>=screen.right-SLACK and at.bottom>=screen.bottom-SLACK


def filling(screen,found,own=0):
    """The process of the front window that fills the screen, else None."""
    return next((process for at,kind,_,process in found if kind not in DESKTOP and process!=own and covers(at,screen)),None)


def judge(screen,found,own=0):
    """(whether a game fills the screen, what is there instead). Small windows in front of the game do not matter, a big one does."""
    wide,high=screen.right-screen.left,screen.bottom-screen.top
    for at,kind,title,process in found:
        if kind in DESKTOP or process==own:continue
        if covers(at,screen):return True,''
        w,h=min(at.right,screen.right)-max(at.left,screen.left),min(at.bottom,screen.bottom)-max(at.top,screen.top)
        if w>0 and h>0 and w*h>wide*high/2:return False,f'In front: {title or kind} ({at.right-at.left} x {at.bottom-at.top} on a {wide} x {high} screen).'
    return False,f'Only the desktop or small windows are on that {wide} x {high} screen.'


def monitor(left,top):
    """The Rect of the screen at that place, or None."""
    if os.name!='nt':return None
    user=ctypes.WinDLL('user32');user.MonitorFromPoint.argtypes=[Point,c_uint32];user.MonitorFromPoint.restype=c_void_p;user.GetMonitorInfoW.argtypes=[c_void_p,c_void_p]
    info=(c_uint32*10)();info[0]=40           # MONITORINFO: size, monitor, work area, flags
    if not user.GetMonitorInfoW(user.MonitorFromPoint(Point(left,top),2),info):return None
    return Rect.from_buffer_copy(info,4)


def filled(left,top,own=None):
    """judge() for the screen at that place: a game in full screen, or in a window without borders that covers the taskbar too."""
    at=monitor(left,top)
    return (False,'') if at is None else judge(at,windows(),os.getpid() if own is None else own)


class ProcessEntry(ctypes.Structure):
    _fields_=[('size',c_uint32),('usage',c_uint32),('process',c_uint32),('heap',ctypes.c_size_t),('module',c_uint32),('threads',c_uint32),
              ('parent',c_uint32),('priority',c_long),('flags',c_uint32),('name',c_wchar*260)]


def program_name(process):
    """The file name of a running program, in lower case, or ''. Read from Windows' list of processes: the program itself is not opened."""
    k=ctypes.WinDLL('kernel32');k.CreateToolhelp32Snapshot.restype=c_void_p;k.CreateToolhelp32Snapshot.argtypes=[c_uint32,c_uint32]
    k.Process32FirstW.argtypes=k.Process32NextW.argtypes=[c_void_p,c_void_p];k.CloseHandle.argtypes=[c_void_p]
    list_=k.CreateToolhelp32Snapshot(2,0)
    if list_ in (None,c_void_p(-1).value):return ''
    try:
        entry=ProcessEntry();entry.size=ctypes.sizeof(entry);more=k.Process32FirstW(list_,byref(entry))
        while more:
            if entry.process==process:return entry.name.lower()
            more=k.Process32NextW(list_,byref(entry))
        return ''
    finally:k.CloseHandle(list_)


def program(left,top):
    """The file name of the program that fills the screen at that place, or ''."""
    at=monitor(left,top);process=None if at is None else filling(at,windows(),os.getpid())
    return '' if process is None else program_name(process)
