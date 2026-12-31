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
DESKTOP=('Progman','WorkerW')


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


def filled(left,top):
    """True when one program covers that whole screen, taskbar included: a game, not the desktop or an ordinary window."""
    if os.name!='nt':return False
    user=ctypes.WinDLL('user32')
    user.MonitorFromPoint.argtypes=[Point,c_uint32];user.MonitorFromPoint.restype=c_void_p
    user.GetMonitorInfoW.argtypes=[c_void_p,c_void_p];user.WindowFromPoint.argtypes=[Point];user.WindowFromPoint.restype=c_void_p
    user.GetAncestor.argtypes=[c_void_p,c_uint32];user.GetAncestor.restype=c_void_p
    user.GetWindowRect.argtypes=[c_void_p,c_void_p];user.GetClassNameW.argtypes=[c_void_p,ctypes.c_wchar_p,c_int32]
    info=(c_uint32*10)();info[0]=40           # MONITORINFO: size, monitor, work area, flags
    if not user.GetMonitorInfoW(user.MonitorFromPoint(Point(left,top),2),info):return False
    screen=Rect.from_buffer(info,4)
    window=user.GetAncestor(user.WindowFromPoint(Point((screen.left+screen.right)//2,(screen.top+screen.bottom)//2)),2)
    at=Rect();name=ctypes.create_unicode_buffer(64)
    if not window or not user.GetWindowRect(window,byref(at)):return False
    user.GetClassNameW(window,name,64)
    return name.value not in DESKTOP and at.left<=screen.left and at.top<=screen.top and at.right>=screen.right and at.bottom>=screen.bottom
