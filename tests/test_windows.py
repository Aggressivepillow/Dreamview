"""The Windows calls, on a real Windows: a drawn picture shrunk by Direct3D, and the live screen where the machine allows it."""
import ctypes
import os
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
        self.assertIsInstance(s.filled(0,0),bool)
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

    def test_a_missing_screen_is_said(self):self.assertRaises(s.CaptureError,s.Screen,-99999,-99999)

    def test_passphrase_is_encrypted(self):
        with tempfile.TemporaryDirectory() as d:
            passphrase_store.save(Path(d),'synthetic-secret');self.assertNotIn(b'synthetic',passphrase_store.store_path(Path(d)).read_bytes())
            self.assertEqual(passphrase_store.load(Path(d)),'synthetic-secret');passphrase_store.forget(Path(d));self.assertIsNone(passphrase_store.load(Path(d)))


if __name__=='__main__':unittest.main()
