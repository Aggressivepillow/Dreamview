"""The messages, the colours and the light thread's steps. No light, no network."""
import base64
import json
import time
import unittest

from dreamview import effects as e
from dreamview import govee_lan as g
from dreamview import screen_colors as c
from dreamview.light_sync import HOLD,IDLE,Config,Rig,Sync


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
        self.assertEqual(g.answered(said(ip='8.8.8.8',sku='H6609',device='1F:80:C5:32'),'192.168.1.9'),('192.168.1.9','H6609','1F:80:C5:32'))
        self.assertEqual(g.answered(said(sku='<b>',device='<b>'),'192.168.1.9'),('192.168.1.9','',''));self.assertIsNone(g.answered(said(sku='H6609'),'8.8.8.8'))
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
        for layout in set(c.LAYOUTS)-set(c.STRIPS):
            for corner in c.CORNERS:
                for way in (True,False):
                    route=c.path(layout,corner,way);got=c.averages(data,c.zones(route,20,w,h));named=c.sides(route,20,w,h)
                    red=[s for s,v in zip(named,got) if v[0]>200];self.assertTrue(red);self.assertEqual(set(red),{'right'})
                    self.assertTrue(all(v[1]==v[2]==0 for v in got))

    def test_a_strip_follows_its_edge_in_its_direction(self):
        w,h=80,34;data=bytearray(w*h*4)
        for x in range(40):data[((h-1)*w+x)*4:((h-1)*w+x)*4+4]=b'\0\0\xff\0'          # red at the left of the bottom row
        right_to_left=[v[0]>0 for v in c.averages(data,c.zones(c.path('bottom','top left',True),4,w,h))];self.assertEqual(right_to_left,[False,False,True,True])
        self.assertEqual([v[0]>0 for v in c.averages(data,c.zones(c.path('bottom','top left',False),4,w,h))],[True,True,False,False])
        self.assertFalse(any(v[0] for v in c.averages(data,c.zones(c.path('top','top left',True),4,w,h))))
        red,blue=c.SIDE_COLORS['left'],c.SIDE_COLORS['right'];self.assertEqual(c.pattern(c.path('top','top left',True),4,w,h),[red,red,blue,blue])
        self.assertEqual(c.pattern(c.path('bottom','top left',True),4,w,h),[blue,blue,red,red])

    def test_effects(self):
        red,blue=(255,0,0),(0,0,255);at=lambda effect,t,n=8:e.shown(effect,n,t,red,blue,100);half=e.FASTEST/2
        self.assertEqual(at('static',3),[red]*8);self.assertEqual(at('fade',0),[red]*8);self.assertAlmostEqual(at('fade',half)[0][2],255);self.assertAlmostEqual(at('breathe',half)[0][0],25.5)
        self.assertAlmostEqual(at('flow',half)[4][0],255);self.assertEqual(len(set(at('rainbow',0))),8);self.assertEqual((e.period(1),e.period(100)),(20,2))
        for effect in e.EFFECTS:
            for i in range(50):
                for color in at(effect,i*0.13,3):self.assertTrue(all(-1e-6<=v<=255+1e-6 for v in color))

    def test_dark_parts_of_the_screen_fade_out(self):
        for tint in ((0,0,0),(12,8,16),(16,10,16)):self.assertEqual(c.shade(*tint),(0,0,0),tint)
        self.assertLess(max(c.shade(22,16,30)),12);self.assertEqual(c.shade(150,180,230),c.vivid(150,180,230))
        levels=[c.shade(v,v,v)[0] for v in range(256)];self.assertEqual(levels,sorted(levels));self.assertEqual(levels[-1],255)

    def test_punch_makes_colors_stronger_and_dim_ones_brighter(self):
        plain,punched=c.shade(90,60,60),c.shade(90,60,60,1.0)
        self.assertGreater(max(punched),max(plain)*1.5);self.assertLess(punched[1]/punched[0],plain[1]/plain[0])
        self.assertEqual(c.shade(10,8,12,1.0),(0,0,0));self.assertEqual(c.shade(150,180,230,0.0),c.shade(150,180,230))
        for level in (0.0,0.5,1.0):
            greys=[c.shade(v,v,v,level)[0] for v in range(256)];self.assertEqual(greys,sorted(greys));self.assertAlmostEqual(greys[-1],255)

    def test_every_section_has_pixels(self):
        for n in (1,6,10,75):self.assertTrue(all(c.zones(c.path('around','top left',True),n,80,33)))

    def test_red_pulse_stays_under_three_flashes_a_second(self):
        levels=[c.alarm(i/200)[0] for i in range(2000)];peaks=sum(a<b>=d for a,b,d in zip(levels,levels[1:],levels[2:]))
        self.assertEqual(levels[0],255);self.assertLessEqual(peaks/10,2);self.assertEqual({c.alarm(i/50,True) for i in range(50)},{(255,0,0)})


class Games(unittest.TestCase):
    def test_what_counts_as_a_game(self):
        from dreamview.screen_capture import Rect,judge,filling
        screen=Rect(0,0,5120,2160);game=(Rect(0,0,5120,2160),'waApplication Window','World of Warcraft',7);desktop=(Rect(0,0,5120,2160),'Progman','Program Manager',1)
        chat=(Rect(100,100,1300,900),'Chrome_WidgetWin_1','Chat',8);browser=(Rect(-8,-8,5128,2120),'Chrome_WidgetWin_1','Browser',9);short=(Rect(0,0,5120,2159),'x','Game',7)
        for found in ([game,desktop],[chat,game],[short,desktop],[(Rect(0,0,5000,2000),'Qt','Dreamview',5),game]):self.assertEqual(judge(screen,found,5),(True,''))
        for found in ([desktop],[chat,desktop],[browser,game],[(Rect(5120,0,7680,1440),'x','Other screen',7),desktop]):self.assertFalse(judge(screen,found,5)[0])
        self.assertEqual((filling(screen,[desktop,chat,game],5),filling(screen,[desktop,chat],5)),(7,None))
        self.assertIn('Browser (5136 x 2128 on a 5120 x 2160 screen)',judge(screen,[browser],5)[1])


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
        return Sync(Config('192.168.1.9',segments=4,**kw),light=FakeLight,screen=screen,filled=lambda _:(self.full,''),clock=lambda:self.now)

    def go(self,sync,seconds):
        for _ in range(round(seconds*20)):sync.step(self.now);self.now+=0.05

    def test_follows_the_screen_then_gives_the_light_back(self):
        s=self.make();self.go(s,2);sent=s.light.sent
        self.assertEqual(sent[:2],[g.turn(True),g.stream(True)]);self.assertEqual(sent.count(g.stream(True)),2);last=body(sent[-1])
        self.assertGreater(last[6],150);self.assertEqual(last[7],0)
        self.full=False;self.go(s,1.1);self.assertEqual(sent[-1],g.stream(False));self.assertTrue(self.screens[0].closed);self.assertFalse(s.on)
        count=len(sent);self.assertEqual(s.step(self.now),IDLE);self.assertEqual(len(sent),count)

    def test_remembers_what_it_sent_and_where_it_came_from(self):
        s=self.make(brightness=100);self.go(s,2);self.assertEqual(s.source,'screen');self.assertEqual(body(s.light.sent[-1])[6:9],bytes(s.out[0]))
        self.full=False;self.go(s,1.1);self.assertIsNone(s.out)

    def test_a_still_picture_is_sent_rarely(self):
        s=self.make();self.go(s,3);before=len(s.light.sent);self.go(s,2);self.assertLessEqual(len(s.light.sent)-before,5)

    def test_missile_without_a_game_on_the_screen_takes_no_picture(self):
        s=self.make(filled=False);self.go(s,1);self.assertEqual(s.light.sent,[]);s.warn();self.go(s,0.35)
        frame=body(s.light.sent[-1]);self.assertGreater(frame[6],0);self.assertEqual(frame[7:9],b'\0\0');self.assertIsNone(s.screen)
        self.go(s,HOLD);self.assertEqual(s.light.sent[-1],g.stream(False))

    def test_missile_beats_the_screen_and_can_be_off(self):
        blue=[FakeScreen((200,0,0,0))];s=self.make(screens=blue);self.go(s,1);s.warn();s.step(self.now);self.assertEqual(s.shown[0],(255,0,0))
        s=self.make(screens=[FakeScreen((200,0,0,0))],missile=False);self.go(s,1);s.warn();s.step(self.now);self.assertEqual(s.shown[0][0],0)

    def test_low_shields_are_yellow_then_red_and_the_missile_still_wins(self):
        s=self.make(screens=[FakeScreen(),FakeScreen()],warns='shields',yellow=60,red=20,brightness=100);self.go(s,1)
        def at(**readings):s.ship(readings);s.step(self.now);self.now+=0.05
        at(shields=0.6,hull=0.1);self.assertEqual(s.source,'screen')
        at(shields=0.59);self.assertEqual((s.shown,s.source,s.status),([(255,170,0)]*4,'gauge','Shields low: yellow.'))
        at(shields=0.19);self.assertEqual(s.shown,[(255,0,0)]*4)
        s.warn();at(shields=0.59);self.assertEqual(s.source,'missile')
        self.go(s,HOLD+0.5);self.assertEqual(s.source,'screen')          # the game stopped saying anything

    def test_a_level_bar_drops_from_the_top_and_turns_red(self):
        blue=(0,80,255);off=(0,0,0);s=self.make(screens=[FakeScreen()],warns='shields',bar=True,brightness=100);self.go(s,1)
        def at(value):s.ship({'shields':value});s.step(self.now);self.now+=0.05;return s.shown
        self.assertEqual(at(1.0),[blue]*4);self.assertEqual(s.status,'Shields 100%.')
        half=at(0.8);self.assertIn(off,half);self.assertIn(blue,half)
        self.assertEqual(set(at(0.0)),{(255,0,0),off})
        s=self.make(filled=False,warns='shields',bar=True,streams=False);s.ship({'shields':1.0});s.step(self.now);self.assertEqual(s.source,'rest' if s.config.rest else '')

    def test_level_fills_a_strip_from_the_left_whichever_way_it_runs(self):
        from dreamview import screen_colors as c
        c1,o=(1,2,3),(0,0,0)
        self.assertEqual(c.level(c.path('top','',True),4,160,68,0.5,c1),[c1,c1,o,o]);self.assertEqual(c.level(c.path('top','',False),4,160,68,0.5,c1),[o,o,c1,c1])
        self.assertEqual(c.level(c.path('bars','bottom left',True),4,160,68,0.5,c1),[c1,o,c1,o])

    def test_a_warning_without_a_game_on_the_screen(self):
        s=self.make(filled=False,warns='hull');s.ship({'hull':0.1});self.go(s,0.5);self.assertEqual(s.source,'gauge');self.assertIsNone(s.screen)
        s.ship({});self.go(s,0.1);self.assertFalse(s.on);self.assertEqual(s.light.sent[-1],g.stream(False))

    def test_an_unlinked_light_warns_then_returns_to_its_own_color(self):
        own=(10,20,30);s=self.make(effect='static',color=own,warns='hull',brightness=100);self.go(s,1)
        for _ in range(20):s.ship({'hull':0.1});self.go(s,0.05)
        self.assertEqual(s.shown,[(255,0,0)]*4);self.assertIn(g.stream(True),s.light.sent)
        s.ship({'hull':1.0});self.go(s,1);self.assertEqual(s.light.sent[-1],g.whole(own));self.assertEqual(s.source,'own')

    def test_a_lost_screen_comes_back_and_a_missing_one_frees_the_light(self):
        first,second=FakeScreen(),FakeScreen();s=self.make(screens=[first,second]);self.go(s,1);first.broken=True;self.go(s,2)
        self.assertTrue(first.closed);self.assertIs(s.screen,second);self.assertEqual(s.status,'Matching the screen.')
        second.broken=True;self.go(s,2);self.assertFalse(s.on);self.assertIn('No picture',s.status);s.warn();self.go(s,0.5);self.assertTrue(s.on)

    def test_one_colour_lights(self):
        s=self.make(streams=False);self.go(s,2);kinds=[json.loads(m)['msg']['cmd'] for m in s.light.sent];self.assertNotIn('razer',kinds)
        self.assertLessEqual(kinds.count('colorwc'),9);self.full=False;self.go(s,1.1);self.assertEqual(s.light.sent[-1],g.whole((255,190,120)))

    def test_an_unlinked_still_color_ignores_the_game_and_stays(self):
        s=self.make(effect='static',color=(10,20,30),brightness=100);self.go(s,1);s.warn();self.go(s,5);sent=s.light.sent
        self.assertEqual(sent[:2],[g.turn(True),g.whole((10,20,30))]);self.assertLessEqual(len(sent),6);self.assertEqual({body(m)['cmd'] for m in sent},{'turn','colorwc'})
        self.assertIsNone(s.screen);self.assertEqual(s.status,'Unlinked: one color.')
        s.test();self.go(s,2);self.assertIn(g.stream(True),sent);self.go(s,7);self.assertIn(g.stream(False),sent);self.assertEqual(sent[-1],g.whole((10,20,30)))
        count=len(sent);s.let_go();self.assertEqual(len(sent),count)

    def test_an_unlinked_animation_moves_without_a_game(self):
        s=self.make(filled=False,effect='rainbow',speed=100);self.go(s,2);frames={m for m in s.light.sent if b'razer' in m};self.assertGreater(len(frames),20)
        before=s.shown;s.warn();s.step(self.now);self.assertNotEqual(s.shown,[(255,0,0)]*4);self.assertNotEqual(before,s.shown);s.let_go();self.assertEqual(s.light.sent[-1],g.stream(False))
        s=self.make(filled=False,effect='breathe',streams=False);self.go(s,2);self.assertEqual({body(m)['cmd'] for m in s.light.sent},{'turn','colorwc'})

    def test_a_resting_color_without_a_game(self):
        rest=(0,229,200);s=self.make(filled=False,rest=rest,brightness=100);sent=s.light.sent;self.go(s,1)
        self.assertEqual(sent[:2],[g.turn(True),g.whole(rest)]);self.assertEqual(s.shown,[rest]*4);self.assertIn('Waiting for a game',s.status);self.assertIsNone(s.screen)
        self.go(s,32);count=len(sent);self.go(s,30);self.assertEqual(len(sent),count)          # left alone after a while
        self.full=True;self.go(s,2);self.assertIn(g.stream(True),sent);self.assertEqual(s.status,'Matching the screen.');self.assertGreater(body(sent[-1])[6],150)
        at=len(sent);self.full=False;self.go(s,2);after=sent[at:];self.assertIn(g.stream(False),after);self.assertEqual(after[-1],g.whole(rest));self.assertNotIn(g.whole((255,190,120)),after)
        at=len(sent);s.warn();self.go(s,0.5);frame=body(sent[-1]);self.assertGreater(frame[6],0);self.assertEqual(frame[7:9],b'\0\0');self.go(s,HOLD+0.5);self.assertEqual(sent[-1],g.whole(rest))
        count=len(sent);s.finish();self.assertEqual(len(sent),count)

    def test_a_resting_color_on_a_light_that_cannot_stream(self):
        s=self.make(screens=[FakeScreen(),FakeScreen()],streams=False,rest=(0,229,200),brightness=100);self.go(s,2);self.full=False;self.go(s,2);self.assertEqual(s.light.sent[-1],g.whole((0,229,200)))
        self.full=True;self.go(s,3);self.assertNotEqual(s.light.sent[-1],g.whole((0,229,200)));self.assertNotIn(g.whole((255,190,120)),s.light.sent)

    def test_no_network_is_said_and_tried_again(self):
        s=self.make();s.light.fail=True;s.step(self.now);self.assertIn('Could not send',s.status);s.light.fail=False;self.now+=3;self.go(s,1);self.assertEqual(s.status,'Matching the screen.')

    def test_starting_without_a_network_still_starts_the_stream(self):
        s=self.make();s.light.fail=True;self.go(s,0.1);self.assertFalse(s.on);s.light.fail=False;self.go(s,1);self.assertEqual(s.light.sent[:2],[g.turn(True),g.stream(True)])

    def test_thread_ends_and_frees_the_light(self):
        r=Rig([Config('192.168.1.8',segments=4),Config('192.168.1.9',segments=4)],light=FakeLight,screen=lambda _:FakeScreen(),filled=lambda _:(True,''));r.start()
        time.sleep(0.5);r.stop();self.assertTrue(r.ended())
        for lamp in r.lamps:self.assertIn(g.stream(True),lamp.light.sent);self.assertEqual(lamp.light.sent[-1],g.stream(False))


class Together(unittest.TestCase):
    def make(self,*places,filled=lambda at:(True,'')):
        self.now=100.0;self.made=[]
        def screen(at):
            s=FakeScreen();s.at=at;s.taken=0;whole=s.picture
            def picture():s.taken+=1;return whole()
            s.picture=picture;self.assertFalse([x for x in self.made if x.at==at and not x.closed],'opened twice');self.made.append(s);return s
        return Rig([Config(f'192.168.1.{i+1}',segments=4,screen=at) for i,at in enumerate(places)],light=FakeLight,screen=screen,filled=filled,clock=lambda:self.now)

    def go(self,rig,seconds):
        for _ in range(round(seconds*20)):rig.round(self.now,rig.wake.is_set());rig.wake.clear();self.now+=0.05

    def test_lights_on_one_screen_share_its_picture(self):
        r=self.make((0,0),(0,-1080),(0,0));self.go(r,2);self.assertEqual([s.at for s in self.made],[(0,0),(0,-1080)]);self.assertEqual({s.taken for s in self.made},{40})
        for lamp in r.lamps:self.assertEqual(lamp.status,'Matching the screen.');self.assertGreater(body(lamp.light.sent[-1])[6],150)

    def test_a_lost_screen_comes_back_for_all(self):
        r=self.make((0,0),(0,0));self.go(r,1);self.made[0].broken=True;self.go(r,1.5);self.assertTrue(self.made[0].closed);self.assertEqual(len(self.made),2)
        self.assertEqual({x.status for x in r.lamps},{'Matching the screen.'})

    def test_only_the_screen_with_the_game(self):
        r=self.make((0,0),(0,-1080),filled=lambda at:(at==(0,0),''));self.go(r,1);self.assertEqual([x.on for x in r.lamps],[True,False])
        r.warn();self.go(r,0.4);self.assertTrue(all(x.on for x in r.lamps));self.assertEqual(r.lamps[0].began,r.lamps[1].began)

    def test_one_failing_light_leaves_the_rest(self):
        r=self.make((0,0),(0,0),(0,0));self.go(r,1);r.lamps[0].light.fail=True
        def broken(*_):raise RuntimeError
        r.lamps[1].show=broken;self.go(r,1);self.assertIn('Could not send',r.lamps[0].status);self.assertIn('Stopped',r.lamps[1].status);self.assertEqual(r.lamps[2].status,'Matching the screen.')

    def test_the_test_is_for_one_light(self):
        r=self.make((0,0),(0,0),filled=lambda at:(False,''));r.test('192.168.1.2');self.go(r,1);self.assertEqual([x.on for x in r.lamps],[False,True])


if __name__=='__main__':unittest.main()
