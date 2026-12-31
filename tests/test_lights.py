"""The messages, the colours and the light thread's steps. No light, no network."""
import base64
import json
import unittest

from dreamview import govee_lan as g
from dreamview import screen_colors as c
from dreamview.light_sync import HOLD,IDLE,Config,Sync


def body(message):
    data=json.loads(message)['msg'];return base64.b64decode(data['data']['pt']) if data['cmd']=='razer' else data


class Messages(unittest.TestCase):
    def test_stream_switch_matches_the_published_bytes(self):
        self.assertEqual(body(g.stream(True)),bytes.fromhex('bb0001b1010a'));self.assertEqual(body(g.stream(False)),bytes.fromhex('bb0001b1000b'))

    def test_frame(self):
        raw=body(g.frame([(1,2,3)]*10));self.assertEqual(raw[:6],bytes((0xbb,0,32,0xb0,0,10)));self.assertEqual(len(raw),37)
        check=0
        for b in raw:check^=b
        self.assertEqual(check,0)
        for bad in ([],[(0,0,0)]*(g.MOST+1)):self.assertRaises(ValueError,g.frame,bad)

    def test_only_home_addresses(self):
        self.assertEqual(g.private(' 192.168.1.50 '),'192.168.1.50')
        for bad in ('8.8.8.8','127.0.0.1','224.0.0.1','169.254.1.1','','light.example','172.32.0.1','::1'):self.assertEqual(g.private(bad),'',bad)
        self.assertRaises(ValueError,g.Light,'8.8.8.8')

    def test_answers_are_checked(self):
        said=lambda **d:json.dumps({'msg':{'cmd':'scan','data':d}}).encode()
        self.assertEqual(g.answered(said(ip='8.8.8.8',sku='H6609'),'192.168.1.9'),('192.168.1.9','H6609'))
        self.assertEqual(g.answered(said(sku='<b>'),'192.168.1.9'),('192.168.1.9',''));self.assertIsNone(g.answered(said(sku='H6609'),'8.8.8.8'))
        for bad in (b'\xff',b'[]',b'{"msg":1}',b'{"msg":{"cmd":"scan","data":1}}',b'['*5000):self.assertIsNone(g.answered(bad,'192.168.1.9'))


class Places(unittest.TestCase):
    def test_paths(self):
        names=lambda *a:[s for s,_ in c.path(*a)]
        self.assertEqual(names('around','bottom left',True),['left','top','right','bottom']);self.assertEqual(names('around','bottom left',False),['bottom','right','top','left'])
        self.assertEqual(names('three','top left',True),['left','top','right']);self.assertEqual(names('three','top left',False),['right','top','left'])
        self.assertEqual(c.path('bars','bottom left',True),[('left',True),('right',False)]);self.assertEqual(c.path('bars','top right',True),[('right',True),('left',False)])

    def test_the_path_is_one_line_from_the_chosen_corner(self):
        spot={'bottom left':(0,1),'top left':(0,0),'top right':(1,0),'bottom right':(1,1)}
        for corner in c.CORNERS:
            for way in (True,False):
                at=spot[corner]
                for side,forward in c.path('around',corner,way):
                    self.assertEqual(c.point(side,forward,0),at,(corner,way,side));at=c.point(side,forward,1)
                self.assertEqual(at,spot[corner])

    def test_a_colour_lands_on_its_own_side(self):
        w,h=80,34;data=bytearray(w*h*4)
        for y in range(h):
            for x in range(w-7,w):data[(y*w+x)*4:(y*w+x)*4+4]=b'\0\0\xff\0'
        for layout in c.LAYOUTS:
            for corner in c.CORNERS:
                for way in (True,False):
                    route=c.path(layout,corner,way);got=c.averages(data,c.zones(route,20,w,h));named=c.sides(route,20,w,h)
                    red=[s for s,v in zip(named,got) if v[0]>200];self.assertTrue(red);self.assertEqual(set(red),{'right'})
                    self.assertTrue(all(v[1]==v[2]==0 for v in got))

    def test_every_section_has_pixels(self):
        for n in (1,6,10,75):self.assertTrue(all(c.zones(c.path('around','top left',True),n,80,33)))

    def test_red_pulse_stays_under_three_flashes_a_second(self):
        levels=[c.alarm(i/200)[0] for i in range(2000)];peaks=sum(a<b>=d for a,b,d in zip(levels,levels[1:],levels[2:]))
        self.assertEqual(levels[0],255);self.assertLessEqual(peaks/10,2);self.assertEqual({c.alarm(i/50,True) for i in range(50)},{(255,0,0)})


class FakeLight:
    def __init__(self,address):self.sent=[];self.fail=False
    def send(self,data):
        if self.fail:raise OSError
        self.sent.append(data)
    def close(self):pass


class FakeScreen:
    def __init__(self,color=(0,0,200,0)):self.data=bytes(color)*(8*4);self.closed=False;self.broken=False
    def picture(self):
        if self.broken:raise OSError('gone')
        return 8,4,self.data
    def close(self):self.closed=True


class Steps(unittest.TestCase):
    def make(self,filled=True,screens=None,**kw):
        self.now=100.0;self.full=filled;self.screens=screens if screens is not None else [FakeScreen()];left=list(self.screens)
        def screen(_):
            if not left:raise OSError('none')
            return left.pop(0)
        return Sync(Config('192.168.1.9',segments=4,**kw),light=FakeLight,screen=screen,filled=lambda _:self.full,clock=lambda:self.now)

    def go(self,sync,seconds):
        for _ in range(round(seconds*20)):sync.step(self.now);self.now+=0.05

    def test_follows_the_screen_then_gives_the_light_back(self):
        s=self.make();self.go(s,2);sent=s.light.sent
        self.assertEqual(sent[:2],[g.turn(True),g.stream(True)]);self.assertEqual(sent.count(g.stream(True)),2);last=body(sent[-1])
        self.assertGreater(last[6],150);self.assertEqual(last[7],0)
        self.full=False;self.go(s,1.1);self.assertEqual(sent[-1],g.stream(False));self.assertTrue(self.screens[0].closed);self.assertFalse(s.on)
        count=len(sent);self.assertEqual(s.step(self.now),IDLE);self.assertEqual(len(sent),count)

    def test_a_still_picture_is_sent_rarely(self):
        s=self.make();self.go(s,3);before=len(s.light.sent);self.go(s,2);self.assertLessEqual(len(s.light.sent)-before,5)

    def test_missile_without_a_game_on_the_screen_takes_no_picture(self):
        s=self.make(filled=False);self.go(s,1);self.assertEqual(s.light.sent,[]);s.warn();self.go(s,0.35)
        frame=body(s.light.sent[-1]);self.assertGreater(frame[6],0);self.assertEqual(frame[7:9],b'\0\0');self.assertIsNone(s.screen)
        self.go(s,HOLD);self.assertEqual(s.light.sent[-1],g.stream(False))

    def test_missile_beats_the_screen_and_can_be_off(self):
        blue=[FakeScreen((200,0,0,0))];s=self.make(screens=blue);self.go(s,1);s.warn();s.step(self.now);self.assertEqual(s.shown[0],(255,0,0))
        s=self.make(screens=[FakeScreen((200,0,0,0))],missile=False);self.go(s,1);s.warn();s.step(self.now);self.assertEqual(s.shown[0][0],0)

    def test_a_lost_screen_comes_back_and_a_missing_one_frees_the_light(self):
        first,second=FakeScreen(),FakeScreen();s=self.make(screens=[first,second]);self.go(s,1);first.broken=True;self.go(s,2)
        self.assertTrue(first.closed);self.assertIs(s.screen,second);self.assertEqual(s.status,'Matching the screen.')
        second.broken=True;self.go(s,2);self.assertFalse(s.on);self.assertIn('No picture',s.status);s.warn();self.go(s,0.5);self.assertTrue(s.on)

    def test_one_colour_lights(self):
        s=self.make(streams=False);self.go(s,2);kinds=[json.loads(m)['msg']['cmd'] for m in s.light.sent];self.assertNotIn('razer',kinds)
        self.assertLessEqual(kinds.count('colorwc'),9);self.full=False;self.go(s,1.1);self.assertEqual(s.light.sent[-1],g.whole((255,190,120)))

    def test_no_network_is_said_and_tried_again(self):
        s=self.make();s.light.fail=True;s.step(self.now);self.assertIn('Could not send',s.status);s.light.fail=False;self.now+=3;self.go(s,1);self.assertEqual(s.status,'Matching the screen.')

    def test_thread_ends_and_frees_the_light(self):
        s=Sync(Config('192.168.1.9',segments=4),light=FakeLight,screen=lambda _:FakeScreen(),filled=lambda _:True);s.start()
        import time
        time.sleep(0.5);s.stop();self.assertTrue(s.ended());self.assertEqual(s.light.sent[-1],g.stream(False))


if __name__=='__main__':unittest.main()
