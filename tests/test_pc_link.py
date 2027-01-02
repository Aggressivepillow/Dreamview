"""The block of memory that ClosedRGB reads, with a stand-in for the memory itself, and what the lights' thread puts into it."""
import struct
import unittest

from dreamview import pc_link as p
from dreamview.light_sync import Config,HOLD,Rig
from tests.test_lights import FakeLight,FakeScreen


class Memory:
    def __init__(self):self.data=bytearray(p.SIZE);self.closed=False
    def write(self,at,data):assert at+len(data)<=p.SIZE;self.data[at:at+len(data)]=data
    def close(self):self.closed=True
    def read(self):
        """(color, warning) as ClosedRGB would see it, or None."""
        if not self.flags()&p.HAS_COLOR:return None
        if not struct.unpack_from('<Q',self.data,p.TICK)[0]:return None
        assert self.data[:8]==p.HEADER
        return tuple(self.data[p.COLOR:p.COLOR+3]),bool(self.flags()&p.WARNING)
    def flags(self):return self.data[p.COLOR+3] if struct.unpack_from('<Q',self.data,p.TICK)[0] else 0
    def bar(self):return (tuple(self.data[20:23]),self.data[23]) if self.flags()&p.HAS_BAR else None


class Links(unittest.TestCase):
    def setUp(self):self.now=50.0;self.memory=Memory();self.link=p.Link(memory=lambda:self.memory,tick=lambda:int(self.now*1000),clock=lambda:self.now,listening=lambda:True)

    def test_layout_show_and_clear(self):
        self.link.show((1,2,3));self.assertEqual(bytes(self.memory.data),b'DVPC'+struct.pack('<IQ',1,50000)+bytes((1,2,3,p.HAS_COLOR,0,0,0,0)))
        self.link.show((9,0,0),True);self.assertEqual(self.memory.read(),((9,0,0),True));self.link.clear();self.assertIsNone(self.memory.read())
        self.link.close();self.assertTrue(self.memory.closed)

    def test_a_test_pulses_red_goes_first_and_ends(self):
        self.link.test(50,True);self.assertEqual(self.memory.read(),((128,0,0),True))
        self.link.show((0,0,255));self.link.clear();self.now+=1;self.link.step();self.assertEqual(self.memory.read(),((128,0,0),True))
        self.now+=p.TEST;self.link.step();self.assertIsNone(self.memory.read());self.link.show((0,0,255));self.assertEqual(self.memory.read(),((0,0,255),False))

    def test_the_bar_alone_and_its_test_draining(self):
        self.link.show(bar=((0,0,9),0.5),turned=True);self.assertEqual((self.memory.read(),self.memory.bar()),(None,((0,0,9),128)));self.assertTrue(self.memory.flags()&p.TURNED)
        self.link.test_bar((1,2,3),False);self.assertEqual(self.memory.bar(),((1,2,3),255));self.now+=p.BAR_TEST/2;self.link.step();self.assertEqual(self.memory.bar()[1],128)
        self.now+=p.BAR_TEST;self.link.step();self.assertIsNone(self.memory.bar())

    def test_windows_saying_no_is_said_not_raised(self):
        def refuse():raise OSError('no')
        link=p.Link(memory=refuse);link.show((1,1,1));link.clear();link.close();self.assertEqual(link.problem,'no')


class Feeding(unittest.TestCase):
    """What the PC is told while the lights' thread runs."""
    def make(self,warning=True,follow=True,filled=True,**kw):
        self.now=100.0;self.full=filled;self.memory=Memory()
        rig=Rig([Config('192.168.1.9',segments=4,brightness=100,steady=True,**kw)],light=FakeLight,screen=lambda _:FakeScreen(),filled=lambda _:(self.full,''),clock=lambda:self.now)
        rig.pc=p.Link(memory=lambda:self.memory,tick=lambda:int(self.now*1000),clock=lambda:self.now);rig.pc_warning,rig.pc_colors=warning,follow;return rig

    def go(self,rig,seconds):
        for _ in range(round(seconds*20)):self.pause=rig.round(self.now,rig.wake.is_set());rig.wake.clear();self.now+=0.05

    def test_game_color_while_a_game_runs_and_nothing_after(self):
        rig=self.make();self.go(rig,2);color,warning=self.memory.read();self.assertFalse(warning);self.assertGreater(color[0],150);self.assertEqual(color[2],0)
        self.assertEqual(color,rig.lamps[0].out[0]);self.full=False;self.go(rig,1.5);self.assertIsNone(self.memory.read())

    def test_only_star_citizen_when_asked(self):
        rig=self.make();rig.pc_only_sc=True;front=['wow.exe'];rig.program=lambda at:front[0];self.go(rig,2);self.assertIsNone(self.memory.read());self.assertTrue(rig.lamps[0].out)
        front[0]='starcitizen.exe';self.go(rig,1.5);self.assertIsNotNone(self.memory.read())
        front[0]='';self.go(rig,1.5);self.assertIsNone(self.memory.read())
        rig.warn();self.go(rig,0.1);self.assertTrue(self.memory.read()[1])          # the warning comes from the game itself

    def test_warning_over_the_game_color_then_back(self):
        rig=self.make();self.go(rig,2);before=self.memory.read();rig.warn();self.go(rig,0.2);self.assertEqual(self.memory.read(),((255,0,0),True))
        self.go(rig,HOLD+0.5);self.assertEqual(self.memory.read()[1],False);self.assertEqual(self.memory.read()[0][2],before[0][2])

    def test_each_switch_works_alone(self):
        rig=self.make(follow=False);self.go(rig,1);self.assertIsNone(self.memory.read());rig.warn();self.go(rig,0.1);self.assertTrue(self.memory.read()[1])
        rig=self.make(warning=False);self.go(rig,2);before=self.memory.read();rig.warn();self.go(rig,0.5);self.assertEqual(self.memory.read(),before)          # the game color stays

    def test_shields_as_a_bar_blue_then_yellow_then_red(self):
        rig=self.make(filled=False);rig.pc_shields=True
        for value,color in ((1.0,(0,80,255)),(0.6,(255,170,0)),(0.2,(255,0,0))):
            rig.ship({'shields':value});self.go(rig,0.3);self.assertEqual((self.memory.read(),self.memory.bar()),(None,(color,round(value*255))))
        rig.warn();self.go(rig,0.1);self.assertIsNone(self.memory.bar());self.assertTrue(self.memory.read()[1])          # a missile takes everything
        self.go(rig,HOLD);self.assertIsNone(self.memory.bar())                              # no news from the game: no bar
        rig.pc_shields=False;rig.ship({'shields':1.0});self.go(rig,0.3);self.assertIsNone(self.memory.bar())

    def test_a_warning_without_a_game_and_often_enough(self):
        rig=self.make(filled=False);self.go(rig,1);self.assertIsNone(self.memory.read());self.assertLess(self.pause,p.TEST)
        rig.warn();self.go(rig,0.1);self.assertTrue(self.memory.read()[1]);self.assertLessEqual(self.pause,0.05)
        self.go(rig,HOLD);self.assertIsNone(self.memory.read())


if __name__=='__main__':unittest.main()
