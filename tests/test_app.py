"""Telemetry against a stand-in game server, the saved choices, and the window (offscreen, no light)."""
import os
import tempfile
import threading
import time
import unittest
from concurrent import futures
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import grpc
from PySide6.QtWidgets import QApplication

from dreamview import game_telemetry as t
from dreamview import passphrase_store,settings,startup,updates
from dreamview.window import Window

APP=QApplication.instance() or QApplication([])


def frame(number,light=None):
    f=t.messages()[1]();f.header.sequence=number
    if light is not None:f.vehicle.state.annunciators.misl=light
    return f


class Game(grpc.GenericRpcHandler):
    def __init__(self,frames):self.frames=frames
    def service(self,details):
        if details.method!=t.METHOD:return None
        def stream(request,context):
            if dict(context.invocation_metadata()).get('authorization')!='Bearer right':context.abort(grpc.StatusCode.UNAUTHENTICATED,'')
            yield from self.frames
            while context.is_active():time.sleep(0.02)
        request,answer=t.messages();return grpc.unary_stream_rpc_method_handler(stream,request.FromString,answer.SerializeToString)


class Telemetry(unittest.TestCase):
    def test_light(self):
        self.assertFalse(t.missile(frame(1)))
        for value,want in ((0,False),(1,False),(2,False),(3,True),(4,True),(5,True),(6,True)):self.assertEqual(t.missile(frame(1,value)),want,value)

    def test_readings(self):
        self.assertEqual(t.readings(frame(1)),{})
        f=frame(1,1);s=f.vehicle.state;self.assertEqual(t.readings(f),{})
        s.health=0.5;s.shields.level=0.25;s.flight.instruments.hydrogen_fuel=0.75;f.actor.vitals.health.current=30;f.actor.vitals.health.max=120
        self.assertEqual(t.readings(f),{'hull':0.5,'shields':0.25,'fuel':0.75,'pilot':0.25})
        s.flight.instruments.quantum_fuel=0;s.power.shield_generators=False;got=t.readings(f);self.assertEqual(got['quantum'],0);self.assertNotIn('shields',got)
        s.health=0;self.assertEqual(t.readings(f)['hull'],0)

    def watch(self,secret,frames):
        server=grpc.server(futures.ThreadPoolExecutor(2));server.add_generic_rpc_handlers((Game(frames),));port=server.add_insecure_port('127.0.0.1:0');server.start()
        self.addCleanup(server.stop,0);seen=threading.Semaphore(0)
        w=t.Watch(secret,seen.release,channel=lambda:grpc.insecure_channel(f'127.0.0.1:{port}',options=[('grpc.enable_http_proxy',0)]));w.start();self.addCleanup(w.stop);return w,seen

    def test_stream(self):
        w,seen=self.watch('right',[frame(1,2),frame(2,5),frame(2,5),frame(3,1),frame(4,6)])
        self.assertTrue(seen.acquire(timeout=5) and seen.acquire(timeout=5));self.assertFalse(seen.acquire(timeout=0.3));self.assertEqual(w.status,t.CONNECTED)
        w.stop(3);self.assertFalse(w.thread.is_alive())

    def test_wrong_passphrase_stops(self):
        w,_=self.watch('wrong',[]);w.thread.join(5);self.assertFalse(w.thread.is_alive());self.assertEqual(w.status,t.REJECTED);self.assertNotIn('wrong',w.status)

    def test_passphrase_rules(self):
        for bad in ('',None,'a'*129,'é','a\nb'):self.assertFalse(t.valid_passphrase(bad))


class Saved(unittest.TestCase):
    def test_round_trip_and_damage(self):
        with tempfile.TemporaryDirectory() as d:
            settings.save(d,dict(settings.DEFAULTS,lights=[dict(settings.LIGHT,address='192.168.1.9',segments=20)]));self.assertEqual(settings.load(d)['lights'][0]['segments'],20)
            for raw in ('{','[]','{"lights":[1,{"address":"8.8.8.8"},{}]}','{"lights":5}','{"lights":[{"color":"red","effect":"x"}]}','{"segments":true,"address":"8.8.8.8","layout":"x","brightness":900}','['*9000):
                (Path(d)/settings.FILE).write_text(raw);self.assertEqual(settings.load(d),settings.DEFAULTS)


    def test_the_one_light_of_the_first_version_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/settings.FILE).write_text('{"on":true,"address":"192.168.1.9","model":"H6609","segments":12,"corner":"top left","brightness":40}');got=settings.load(d)
            self.assertEqual((got['on'],got['brightness']),(True,40));self.assertEqual(got['lights'],[dict(settings.LIGHT,address='192.168.1.9',model='H6609',segments=12,corner='top left')])


class FakeLamp:
    def __init__(self,config):self.config=config;self.status='ok';self.on=False;self.shown=None;self.route=();self.out=None;self.source=''


class FakeSync:
    made=[]
    def __init__(self,configs):self.configs=configs;self.lamps=[FakeLamp(c) for c in configs];self.warnings=0;self.tests=[];self.stopped=False;self.made.append(self)
    def start(self):pass
    def stop(self):self.stopped=True
    def ended(self):return False
    def warn(self):self.warnings+=1
    def ship(self,readings):self.readings=readings
    def test(self,address):self.tests.append(address)


class FakeWatch:
    def __init__(self,secret,lit,*,ship=None):self.secret=secret;self.lit=lit;self.ship=ship;self.readings={};self.status='watching';self.stopped=False
    def start(self):pass
    def stop(self):self.stopped=True


class Windowed(unittest.TestCase):
    def setUp(self):
        FakeSync.made=[];d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.dir=Path(d.name);self.w=self.open()
    def open(self,find=lambda:[]):
        w=Window(self.dir,sync=FakeSync,watch=FakeWatch,find=find);self.addCleanup(w.close);return w

    def test_needs_a_light_then_runs_and_is_remembered(self):
        w=self.w;w.power.click();self.assertIn('Find your light',w.status.text());self.assertEqual(FakeSync.made,[])
        w.found([('192.168.1.9','H6609','')],'');self.assertEqual((w.saved['lights'][0]['address'],w.segments.value()),('192.168.1.9',10));self.assertEqual(len(FakeSync.made),1)
        w.brightness.setValue(40);w.apply();self.assertTrue(FakeSync.made[0].stopped);self.assertEqual(FakeSync.made[1].configs[0].brightness,40)
        w.close();self.assertTrue(FakeSync.made[1].stopped);again=self.open();self.assertEqual(FakeSync.made[-1].configs[0].address,'192.168.1.9');self.assertTrue(again.power.isChecked())
        again.power.click();self.assertIsNone(again.sync);self.assertFalse(settings.load(self.dir)['on'])

    def test_bars_and_test_button(self):
        w=self.w;w.found([('192.168.1.9','H6056','')],'');self.assertEqual(w.saved['lights'][0]['layout'],'bars');self.assertEqual(w.segments.value(),6);w.test.click();self.assertEqual(FakeSync.made[-1].tests,['192.168.1.9'])

    def test_nothing_found_and_port_taken(self):
        self.w.found([],'');self.assertIn('No light answered',self.w.light_note.text());self.w.found([],'OSError');self.assertIn('Could not search',self.w.light_note.text())

    def test_public_address_is_never_used(self):
        self.w.address.setText('8.8.8.8');self.w.power.click();self.assertEqual(self.w.saved['lights'],[]);self.assertEqual(FakeSync.made,[])

    def test_missile_reaches_the_lights(self):
        w=self.w;w.found([('192.168.1.9','H6609','')],'')
        with patch.object(passphrase_store,'load',lambda _:'right'):w.power.click();w.watch.lit();self.assertEqual(w.sync.warnings,1)
        watch=w.watch;w.missile.click();w.warns.setCurrentIndex(0);w.pc_shields.click();w.apply();self.assertTrue(watch.stopped);self.assertIsNone(w.watch)

    def test_each_light_warns_about_its_own_thing(self):
        w=self.w;w.found([('192.168.1.7','H6609','AA:01:02:03'),('192.168.1.8','H61D5','AA:01:02:04')],'');self.assertEqual(w.warns.currentData(),'hull')
        w.choose(1);w.warns.setCurrentIndex(w.warns.findData('shields'));w.yellow.setValue(60);w.red.setValue(20)
        with patch.object(passphrase_store,'load',lambda _:'right'):w.power.click();w.apply()
        one,two=w.sync.configs;self.assertEqual((one.warns,one.yellow,one.red),('hull',75,40));self.assertEqual((two.warns,two.yellow,two.red),('shields',60,20))
        w.watch.ship({'hull':0.5});self.assertEqual(w.sync.readings,{'hull':0.5});w.watch.readings={'shields':0.5};w.tick();self.assertIn('Shields 50%',w.game_note.text())
        # Only the warnings want the game: the connection stays with the missile switch off, and ends when no light warns.
        w.missile.click();w.apply();watch=w.watch;self.assertIsNotNone(watch)
        for i in (0,1):w.choose(i);w.warns.setCurrentIndex(0)
        w.pc_shields.click();w.apply();self.assertTrue(watch.stopped);self.assertIsNone(w.watch)

    def test_a_light_unlinked_before_warnings_stays_as_it_was(self):
        (self.dir/settings.FILE).write_text('{"lights":[{"address":"192.168.1.7"},{"address":"192.168.1.8","linked":false}]}')
        self.assertEqual([x['warns'] for x in settings.load(self.dir)['lights']],['hull',''])

    def test_search_thread(self):
        w=self.open(find=lambda:[('192.168.1.7','H6609','')]);w.seek.click();end=time.monotonic()+5
        while w.searching and time.monotonic()<end:APP.processEvents();time.sleep(0.01)
        self.assertEqual(w.saved['lights'][0]['address'],'192.168.1.7')

    def test_three_lights_keep_their_own_choices(self):
        w=self.w;rows=[('192.168.1.7','H6609','AA:01:02:03'),('192.168.1.8','H6609','AA:01:02:04'),('192.168.1.9','H6168','AA:01:02:05')];w.found(rows,'')
        self.assertEqual(w.which.count(),3);w.choose(2);w.name.setText('Under desk');w.change();w.layout_.setCurrentIndex(w.layout_.findData('bottom'))
        w.direction.setCurrentIndex(w.direction.findText('Left to right'));w.choose(0);self.assertEqual(w.layout_.currentData(),'around');self.assertEqual(w.direction.currentText(),'Clockwise')
        w.power.click();got=FakeSync.made[-1].configs;self.assertEqual([(c.segments,c.layout,c.clockwise) for c in got],[(10,'around',True),(10,'around',True),(20,'bottom',False)])
        self.assertIn('Under desk: ok',w.status.text());w.choose(1);w.test.click();self.assertEqual(FakeSync.made[-1].tests,['192.168.1.8'])
        # The router swapped two addresses: each light keeps its name and layout.
        w.found([('192.168.1.9','H6609','AA:01:02:03'),('192.168.1.7','H6168','AA:01:02:05')],'');self.assertEqual([x['address'] for x in w.lights],['192.168.1.9','192.168.1.8','192.168.1.7'])
        self.assertEqual(w.lights[2]['name'],'Under desk');w.close();again=self.open();self.assertEqual(again.lights,w.lights)
        again.choose(2);again.remove.click();self.assertEqual([x['address'] for x in again.saved['lights']],['192.168.1.9','192.168.1.8'])

    def test_unlinking_one_light(self):
        from PySide6.QtGui import QColor
        w=self.w;w.found([('192.168.1.7','H6609',''),('192.168.1.9','H6168','')],'');w.power.click();w.choose(1);self.assertTrue(w.show_form.isRowVisible(w.linked));self.assertFalse(w.show_form.isRowVisible(w.effect))
        w.linked.click();self.assertTrue(w.show_form.isRowVisible(w.color));self.assertFalse(w.show_form.isRowVisible(w.speed))
        with patch('dreamview.window.QColorDialog.getColor',lambda *a:QColor(1,2,3)):w.color.click()
        w.apply();got=FakeSync.made[-1].configs;self.assertEqual([(c.effect,c.color) for c in got],[('',(0x9b,0,0xff)),('static',(1,2,3))]);self.assertEqual(got[0].rest,(0,0xe5,0xc8))
        w.effect.setCurrentIndex(w.effect.findData('flow'));w.speed.setValue(70);self.assertTrue(w.show_form.isRowVisible(w.color2));w.choose(0);self.assertTrue(w.linked.isChecked());w.close()
        w=self.open();self.assertEqual([(c.effect,c.speed) for c in FakeSync.made[-1].configs],[('',30),('flow',70)]);w.choose(1);w.linked.click();w.apply()
        self.assertEqual(FakeSync.made[-1].configs[1].effect,'');self.assertEqual(w.lights[1]['color'],'#010203')

    def test_color_punch_reaches_the_lights(self):
        w=self.w;w.found([('192.168.1.7','H6609','')],'');w.power.click();self.assertEqual(FakeSync.made[-1].configs[0].punch,50)
        w.punch.setValue(90);w.apply();self.assertEqual(FakeSync.made[-1].configs[0].punch,90);self.assertEqual(settings.load(self.dir)['punch'],90)

    def test_the_color_without_a_game(self):
        w=self.w;w.found([('192.168.1.7','H6609','')],'');w.power.click();self.assertTrue(w.show_form.isRowVisible(w.rest_color));w.rest.click();self.assertFalse(w.show_form.isRowVisible(w.rest_color))
        w.apply();self.assertIsNone(FakeSync.made[-1].configs[0].rest);w.close();self.assertFalse(self.open().rest.isChecked())

    def test_colors_from_the_version_before(self):
        said='{"lights":[{"address":"192.168.1.7","color":"#8f6bff"},{"address":"192.168.1.8","color":"#123456","linked":false}]}';(self.dir/settings.FILE).write_text(said)
        one,two=settings.load(self.dir)['lights'];self.assertEqual((one['color'],one['rest'],one['rest_color']),('#9b00ff',True,'#00e5c8'));self.assertEqual((two['color'],two['linked']),('#123456',False))

    def test_start_with_windows(self):
        w=self.w;done=[];self.assertTrue(w.autostart.isChecked());w.autostart.click();self.assertFalse(settings.load(self.dir)['autostart']);w.autostart.click()
        with patch.object(updates,'packaged',lambda:True),patch.object(startup,'switch',done.append):
            w.settle_startup();self.assertEqual(done,[True]);w.autostart.click();self.assertEqual(done,[True,False]);w.settle_startup();self.assertEqual(done[2:],[False])
            w.autostart.click()
            with patch.object(startup,'blocked',lambda:True):w.settle_startup()
            self.assertFalse(w.autostart.isChecked());self.assertEqual(done[-1],False)
            def refuse(_):raise PermissionError
            with patch.object(startup,'switch',refuse):w.autostart.click()
            self.assertIn('did not accept',w.start_note.text())

    def test_closing_hides_in_the_tray_until_quit(self):
        w=self.w;w.show();w.use_tray();APP.processEvents();gone=[];w.closed.connect(lambda:gone.append(1));said=[]
        with patch.object(type(w.tray),'isVisible',lambda _:True),patch.object(type(w.tray),'showMessage',lambda *a:said.append(a[1])):
            w.close();self.assertTrue(w.isHidden());self.assertEqual(gone,[]);self.assertTrue(w.timer.isActive())
            w.bring_back();w.close();self.assertEqual(said,['Dreamview is still running'])
            next(a for a in w.menu.actions() if a.text()=='Quit').trigger();self.assertEqual(gone,[1]);self.assertFalse(w.timer.isActive())

    def test_closing_can_be_set_to_end_dreamview(self):
        w=self.w;w.show();w.use_tray();gone=[];w.closed.connect(lambda:gone.append(1));w.close_to_tray.setChecked(False)
        self.assertFalse(settings.load(w.data)['close_to_tray'])
        with patch.object(type(w.tray),'isVisible',lambda _:True):w.close();self.assertEqual(gone,[1])

    def test_minimizing_goes_to_the_tray_and_back(self):
        w=self.w;w.show();w.use_tray();APP.processEvents();gone=[];w.closed.connect(lambda:gone.append(1))
        with patch.object(type(w.tray),'isVisible',lambda _:True):w.showMinimized();APP.processEvents();APP.processEvents()
        self.assertFalse(w.isVisible())
        class Bell:
            def rang(self):return True
        w.doorbell=Bell();w.tick();self.assertTrue(w.isVisible());self.assertFalse(w.isMinimized());w.doorbell=None
        lights=w.menu.actions()[1];lights.trigger();self.assertTrue(w.power.isChecked());w.power.click();self.assertFalse(lights.isChecked())
        w.hide();new=updates.Update('9.0.0','u','0'*64,1);said=[]
        with patch.object(type(w.tray),'showMessage',lambda *a:said.append(a[1])):w.looked(new,'');w.looked(new,'')
        self.assertEqual(said,['Dreamview 9.0.0 is ready']);w.menu.actions()[-1].trigger();self.assertEqual(gone,[1]);self.assertTrue(w.closing)

    def test_pc_lights_have_a_switch_each_and_a_test(self):
        w=self.w;w.found([('192.168.1.9','H6609','')],'');self.assertTrue(w.pc_lights.isChecked() and w.pc_colors.isChecked());w.power.click()
        said=lambda:(w.sync.pc is w.pc,w.sync.pc_warning,w.sync.pc_colors);self.assertEqual(said(),(True,True,True));running=w.sync
        w.pc_lights.click();w.apply();self.assertEqual(said(),(True,False,True));w.pc_colors.click();w.apply();self.assertEqual(said(),(True,False,False))
        self.assertIs(w.sync,running);w.warned();self.assertEqual(running.warnings,1)
        saved=settings.load(self.dir);self.assertEqual((saved['pc_lights'],saved['pc_colors']),(False,False))
        self.assertTrue(running.pc_only_sc);w.pc_only_sc.setEnabled(True);w.pc_only_sc.click();w.apply();self.assertFalse(running.pc_only_sc);self.assertFalse(settings.load(self.dir)['pc_only_sc'])
        self.assertTrue(running.pc_shields);w.pc_shields.click();w.apply();self.assertFalse(running.pc_shields);self.assertFalse(settings.load(self.dir)['pc_shields'])
        done=[]
        with patch.object(w.pc,'test_bar',lambda *a:done.append(a)):w.bar_test.click()
        self.assertEqual(done,[((0,64,204),False)]);done.clear()
        with patch.object(w.pc,'test',lambda *a:done.append(a)):w.pc_test.click()
        self.assertEqual(done,[(w.brightness.value(),False)])
        with patch.object(w.pc,'listening',lambda:False):w.tick();self.assertIn('not installed',w.pc_note.text());self.assertEqual(w.add_engine.text(),'Add PC lights')
        with patch.object(w.pc,'listening',lambda:True):w.tick();self.assertIn('engine is listening.',w.pc_note.text())

    def test_the_pc_engine_is_fetched_started_and_opened(self):
        done=[]
        class Engine:
            WINDOW='w.exe';folder=None
            def installed(self):return self.folder
            def fetch(self,data,**kw):return data/'install.bat'
            def has_window(self):return self.folder is not None
            def start(self,path):done.append(path.name)
        w=Window(self.dir,sync=FakeSync,watch=FakeWatch,find=lambda:[],engine=Engine());self.addCleanup(w.close)
        def wait():
            end=time.monotonic()+5
            while w.fetching and time.monotonic()<end:APP.processEvents();time.sleep(0.01)
        w.add_engine.click();wait();self.assertEqual(done,['install.bat']);self.assertIn('black window',w.engine_note.text())
        w.engine.folder=self.dir;w.tick();self.assertIn('own window and tray icon',w.pc_note.text());self.assertTrue(w.add_engine.text().startswith('Update'))
        def refuse(data,**kw):raise updates.UpdateError('Not published yet.')
        w.engine.fetch=refuse;w.add_engine.click();wait();self.assertEqual((w.engine_note.text(),len(done)),('Not published yet.',1))

    def test_check_for_updates_is_in_sight_without_scrolling(self):
        w=self.w;page=w.seek_update.parentWidget();w.resize(max(720,page.minimumSizeHint().width()+20),500)     # offscreen Windows has a very wide stand-in font; test_windows.py checks real widths
        w.show();APP.processEvents();self.assertTrue(w.update_note.isHidden())
        at=w.seek_update.mapTo(w,w.seek_update.rect().bottomRight());self.assertTrue(w.rect().contains(at));self.assertFalse(w.seek_update.visibleRegion().isEmpty())
        w.looked(None,'');self.assertTrue(w.update_note.isVisible());APP.processEvents();self.assertFalse(w.update_note.visibleRegion().isEmpty())

    def test_shows_what_each_light_is_sent_and_where_from(self):
        w=self.w;w.show();w.lights=[dict(settings.LIGHT,name='Top',address='192.168.1.20',layout='top',clockwise=False),dict(settings.LIGHT,name='Bottom',address='192.168.1.20')]
        w.show_light();w.power.setChecked(True);w.apply();lamp=w.sync.lamps[0];lamp.out=[(255,0,0),(0,0,255)];lamp.source='screen';w.tick()
        (words,strip),(other,empty)=w.sends[:2]
        self.assertIn('from the top edge of',words.text());self.assertIn('left to right',words.text());self.assertEqual(strip.colors,((0,0,255),(255,0,0)))
        self.assertIn('same IP address as Top',other.text());self.assertEqual(empty.colors,())
        lamp.source='rest';w.tick();self.assertIn('no game is running',words.text())
        w.power.setChecked(False);w.tick();self.assertIn('Dreamview is off',words.text());self.assertEqual(strip.colors,())
        self.assertTrue(w.sends[2][0].isHidden())

    def test_adding_by_address(self):
        w=self.w;w.found([('192.168.1.7','H6609','')],'');w.add.click();self.assertEqual(w.address.text(),'');w.address.setText('192.168.1.7');w.power.click()
        self.assertEqual(len(FakeSync.made[-1].configs),1);w.address.setText('192.168.1.8');w.apply();self.assertEqual(len(FakeSync.made[-1].configs),2)
        w.add.click();w.found([('192.168.1.7','H6609','')],'');self.assertEqual(len(w.lights),2)

    def test_the_passphrase_is_kept_encrypted_until_forgotten(self):
        # Windows' own encryption where there is one, a stand-in elsewhere.
        if os.name!='nt':
            flip=lambda b:bytes(v^0x5a for v in b)
            for name in ('protect','unprotect'):p=patch.object(passphrase_store,name,flip);p.start();self.addCleanup(p.stop)
        path=passphrase_store.store_path(self.dir)
        for way,secret in ((lambda w:w.secret.returnPressed.emit() or w.secret.editingFinished.emit(),'by-enter'),(lambda w:w.keep.click(),'by-button'),(lambda w:None,'by-closing')):
            w=self.open();w.secret.setText(secret);way(w);w.close();self.assertNotIn(secret.encode(),path.read_bytes())
            again=self.open();self.assertEqual(passphrase_store.load(self.dir),secret);self.assertIn('Passphrase saved',again.game_note.text());again.close()
        # A settings file from 0.1.0 is taken over, and the passphrase next to it still works.
        (self.dir/settings.FILE).write_text('{"on":true,"address":"192.168.1.9"}');w=self.open();self.assertIsNotNone(w.watch);self.assertEqual(w.watch.secret,'by-closing')
        w.keep.click();self.assertEqual(passphrase_store.load(self.dir),'by-closing')
        for file in self.dir.iterdir():self.assertNotIn(b'by-closing',file.read_bytes())
        w.forget.click();self.assertFalse(path.exists())

    def test_update_in_one_click(self):
        w=self.w;self.assertTrue(w.offer.isHidden());w.looked(None,'');self.assertIn('is the newest',w.update_note.text());self.assertTrue(w.offer.isHidden())
        new=updates.Update('9.0.0','u','0'*64,1);ran=[]
        def wait():
            end=time.monotonic()+5
            while w.updating and not w.closing and time.monotonic()<end:APP.processEvents();time.sleep(0.01)
        with patch.object(updates,'look',lambda:new):
            w.look_for_update();end=time.monotonic()+5
            while w.update_ready is None and time.monotonic()<end:APP.processEvents();time.sleep(0.01)
        self.assertFalse(w.offer.isHidden());self.assertEqual(w.offer.text(),'Update to 9.0.0')
        def broken(*a,**k):raise updates.UpdateError('The download stopped. Try again.')
        with patch.object(updates,'download',broken),patch.object(updates,'install',ran.append):
            w.offer.click();wait();self.assertEqual(ran,[]);self.assertIn('download stopped',w.update_note.text());self.assertTrue(w.offer.isEnabled())
        with patch.object(updates,'download',lambda *a,**k:'setup'),patch.object(updates,'install',ran.append):w.offer.click();wait()
        self.assertEqual(ran,['setup']);self.assertTrue(w.closing)

    def test_a_bad_passphrase_is_not_kept(self):
        self.w.secret.setText('é');self.w.keep.click();self.assertIn('not a passphrase',self.w.game_note.text());self.assertEqual(self.w.secret.text(),'')


if __name__=='__main__':unittest.main()
