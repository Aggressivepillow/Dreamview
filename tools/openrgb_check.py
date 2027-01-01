"""Flashes a real OpenRGB server's devices and checks that they come back as they were. For CI, where the device is a virtual one."""
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).parent.parent))
from dreamview import openrgb as o  # noqa: E402


def read():
    server=o.Server()
    try:return server.devices()
    finally:server.close()


for _ in range(60):
    try:
        if read():break
    except (OSError,ValueError):pass
    time.sleep(1)
server=o.Server();first=server.devices();assert first,'OpenRGB shows no device.'
for d in first:           # something to restore that is not what a flash leaves behind
    server.take(d);server.paint(d,bytes((10,200,30,0))*(len(d.colors)//4))
time.sleep(1);server.close()
before=read();print('read:',[(d.name,d.mode,d.per_led,len(d.colors)//4) for d in before])
assert all(d.colors[:3]==bytes((10,200,30)) for d in before),'The colors did not take.'
seen=set()


class Watched(o.Server):
    def paint(self,d,data):
        seen.add(data[:3]);super().paint(d,data)


f=o.Flasher(server=Watched);f.until=f.clock()+2;f.flash();print(f.status);time.sleep(1)
after=read()
assert any(c[0]>200 and c[1:]==b'\0\0' for c in seen),'No red was sent.'
assert [(d.mode,d.mode_data,d.colors) for d in after]==[(d.mode,d.mode_data,d.colors) for d in before],'Not put back as before.'
print('ok: flashed and restored',len(after))
