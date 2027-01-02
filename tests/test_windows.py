"""The Windows calls, on a real Windows: a drawn picture shrunk by Direct3D, and the live screen where the machine allows it."""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
import unittest
from ctypes import byref,c_uint32,c_void_p
from pathlib import Path

from dreamview import passphrase_store
from dreamview import screen_capture as s


@unittest.skipUnless(os.name=='nt','n/a on this platform')
class WindowsTests(unittest.TestCase):
    def test_shrinks_a_picture_on_the_graphics_side(self):
        dev,ctx=s.device(None,5);self.addCleanup(s.release,dev);self.addCleanup(s.release,ctx);w,h=1920,1080
        small=s.Shrinker(dev,ctx,w,h);self.addCleanup(small.close);source=small.texture(w,h,1,0,0x8,0,0);self.addCleanup(s.release,source)
        data=(b'\xff\0\0\xff'*(w//2)+b'\0\0\xff\xff'*(w//2))*h;pixels=ctypes.create_string_buffer(data,len(data))      # left blue, right red
        s.call(ctx,48,source,0,None,pixels,w*4,0,types=(c_void_p,c_uint32,c_void_p,c_void_p,c_uint32,c_uint32),result=None)
        for _ in range(3):sw,sh,got=small.picture(source)
        self.assertEqual((sw,sh),(60,33));self.assertEqual(len(got),sw*sh*4);row=sw*4*(sh//2)
        self.assertEqual(got[row:row+3],b'\xff\0\0');self.assertEqual(got[row+(sw-1)*4:row+(sw-1)*4+3],b'\0\0\xff')

    def test_live_screen(self):
        self.assertIsInstance(s.filled(0,0)[0],bool)
        found=[(d.at.left,d.at.top) for _,_,d in s.outputs() if d.attached]
        if not found:print('\nNo screen on this machine: live capture not checked.');return
        try:screen=s.Screen(*found[0])
        except s.CaptureError as exc:print('\nLive capture not possible here, not checked:',exc);return
        try:
            end=time.monotonic()+3;got=None
            while got is None and time.monotonic()<end:got=screen.picture();time.sleep(0.05)
            if got is None:print('\nThe screen never changed: live capture opened, no picture.');return
            w,h,data=got;self.assertEqual(len(data),w*h*4);self.assertLessEqual(w,s.WIDE);print('\nLive capture gave a picture of',w,'x',h)
            started=time.process_time()
            for _ in range(40):screen.picture();time.sleep(0.05)
            print('Processor time for 2 s of capture:',round(time.process_time()-started,3),'s')
        finally:screen.close()

    def test_two_lights_share_one_live_screen(self):
        from dreamview.light_sync import Screens
        found=[(d.at.left,d.at.top) for _,_,d in s.outputs() if d.attached]
        if not found:print('\nNo screen on this machine: sharing not checked.');return
        pool=Screens(lambda at:s.Screen(*at))
        try:one=pool.open(found[0])
        except s.CaptureError as exc:print('\nLive capture not possible here, sharing not checked:',exc);return
        two=pool.open(found[0]);self.addCleanup(two.close);self.addCleanup(one.close);end=time.monotonic()+3;got=None
        while got is None and time.monotonic()<end:pool.round+=1;got=one.picture();self.assertIs(two.picture(),got);time.sleep(0.05)
        print('\nTwo lights shared one live screen, picture:',got is not None)

    def test_names_a_running_program(self):
        self.assertEqual(s.program_name(os.getpid()),Path(sys.executable).name.lower());self.assertEqual(s.program_name(0xfffffffe),'')
        self.assertIsInstance(s.program(0,0),str)

    def test_a_borderless_game_counts(self):
        user=ctypes.WinDLL('user32');user.CreateWindowExW.restype=c_void_p
        user.CreateWindowExW.argtypes=[c_uint32,ctypes.c_wchar_p,ctypes.c_wchar_p,c_uint32]+[ctypes.c_int32]*4+[c_void_p]*4;user.DestroyWindow.argtypes=[c_void_p]
        wide,high=user.GetSystemMetrics(0),user.GetSystemMetrics(1)
        def window(w,h,style=0):
            made=user.CreateWindowExW(8|style,'STATIC','Stand-in',0x90000000,0,0,w,h,None,None,None,None);self.assertTrue(made);return made        # always on top, no border
        def check(*sizes):
            made=[window(*size) for size in sizes]
            try:return s.filled(0,0,own=0)
            finally:
                for x in made:user.DestroyWindow(x)
        self.assertEqual(check((wide,high)),(True,''));self.assertEqual(check((wide,high-1)),(True,''));self.assertEqual(check((wide,high),(wide//3,high//3)),(True,''))
        for sizes in (((wide,high-48),),((wide,high),(wide,high-48))):got=check(*sizes);self.assertFalse(got[0]);self.assertIn('Stand-in',got[1])
        self.assertEqual(check((wide,high),(wide,high-48,0x20)),(True,''))         # a click-through overlay in front

    def test_start_with_windows(self):
        import winreg as reg

        from dreamview import startup
        name='Dreamview-test'
        def value():
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER,startup.RUN) as k:return reg.QueryValueEx(k,name)[0]
            except FileNotFoundError:return None
        self.addCleanup(startup.switch,False,name);startup.switch(True,name);self.assertEqual(value(),startup.command());self.assertFalse(startup.blocked(name))
        with reg.CreateKeyEx(reg.HKEY_CURRENT_USER,startup.APPROVED,0,reg.KEY_SET_VALUE) as k:reg.SetValueEx(k,name,0,reg.REG_BINARY,b'\x03'+bytes(11))
        self.assertTrue(startup.blocked(name));startup.switch(True,name);self.assertFalse(startup.blocked(name));startup.switch(False,name);self.assertIsNone(value());startup.switch(False,name)

    def test_a_second_start_rings_the_first(self):
        from dreamview.startup import Doorbell
        first,second=Doorbell('Dreamview-test'),Doorbell('Dreamview-test');self.addCleanup(first.close);self.addCleanup(second.close)
        self.assertFalse(first.rang());self.assertTrue(second.ring());self.assertTrue(first.rang());self.assertFalse(first.rang())

    def test_the_window_fits_across(self):
        """With Windows' own fonts: a page wider than the window would push the buttons at the top out of sight."""
        code=("import pathlib,tempfile\nfrom PySide6.QtWidgets import QApplication\nfrom dreamview.window import Window\napp=QApplication([])\n"
              "class E:\n def installed(self):return pathlib.Path('.')\n def has_window(self):return False\n"
              "w=Window(pathlib.Path(tempfile.mkdtemp()),engine=E())\nw.tick();x=w.lighting;x.effect.setCurrentIndex(x.effect.findData('Color Fade'));x.choose_effect()\nfor _ in range(5):x.more.click()\nprint(w.seek_update.parentWidget().minimumSizeHint().width())\nw.close()\n")
        done=subprocess.run([sys.executable,'-c',code],env=dict(os.environ,QT_QPA_PLATFORM='windows'),cwd=Path(__file__).parents[1],capture_output=True,text=True,timeout=60)
        self.assertEqual(done.returncode,0,done.stderr);width=int(done.stdout.split()[-1]);print('\nThe page needs',width,'of the window\'s 720 across');self.assertLessEqual(width,690)

    def test_a_missing_screen_is_said(self):self.assertRaises(s.CaptureError,s.Screen,-99999,-99999)

    def test_passphrase_is_encrypted(self):
        with tempfile.TemporaryDirectory() as d:
            passphrase_store.save(Path(d),'synthetic-secret');self.assertNotIn(b'synthetic',passphrase_store.store_path(Path(d)).read_bytes())
            self.assertEqual(passphrase_store.load(Path(d)),'synthetic-secret');passphrase_store.forget(Path(d));self.assertIsNone(passphrase_store.load(Path(d)))


@unittest.skipUnless(os.name=='nt','n/a on this platform')
class PcLinkTests(unittest.TestCase):
    def test_another_reader_sees_the_block_while_dreamview_holds_it(self):
        from dreamview import pc_link
        link=pc_link.Link();self.addCleanup(link.close);link.show((10,20,30));self.assertEqual(link.problem,'')
        k=ctypes.WinDLL('kernel32');k.OpenFileMappingW.restype=c_void_p;k.MapViewOfFile.restype=c_void_p
        k.MapViewOfFile.argtypes=[c_void_p,c_uint32,c_uint32,c_uint32,ctypes.c_size_t]
        handle=k.OpenFileMappingW(4,False,ctypes.c_wchar_p(pc_link.NAME));self.assertTrue(handle);self.addCleanup(k.CloseHandle,c_void_p(handle))
        view=k.MapViewOfFile(handle,4,0,0,pc_link.SIZE);self.assertTrue(view);self.addCleanup(k.UnmapViewOfFile,c_void_p(view))
        got=ctypes.string_at(view,pc_link.SIZE);self.assertEqual((got[:8],got[16:24]),(pc_link.HEADER,bytes((10,20,30,pc_link.HAS_COLOR,0,0,0,0))))
        written=int.from_bytes(got[8:16],'little');self.assertLess(pc_link.ticks()-written,2000)
        link.clear();self.assertEqual(ctypes.string_at(view,pc_link.SIZE)[8:16],bytes(8))
        self.assertIsInstance(pc_link.listening(),bool)


if __name__=='__main__':unittest.main()
