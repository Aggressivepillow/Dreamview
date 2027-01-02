"""The PC engine's files, and the cards that write them. No engine: a temporary folder stands in for %APPDATA%\\ClosedRGB."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication

from dreamview import pc_lighting as p
from dreamview.window import Window

APP=QApplication.instance() or QApplication([])
BOARD,CHIPSET,RAM='X870E AORUS PRO X3D ICE','X870E onboard LEDs (chipset)','ENE DRAM (0x70)'
# As ClosedRGB's ProfileManager::Save writes it.
SAVED=f'''# ClosedRGB Profile: Startup
# format: 3
{BOARD},128,0,255,Spin,1.5,0.6,0.25,0.9,1,128,0,255,#8000ff;ffffff;40e0d0
{RAM},1,2,3,Static,1,1,0,1,0,1,2,3,
ASUS Ryujin LCD,114,140,217,Static,1,1,0,1,0,114,140,217,
'''


class Files(unittest.TestCase):
    def setUp(self):
        self.dir=Path(tempfile.mkdtemp());self.store=p.Store(self.dir)

    def start(self):return (self.dir/'Startup.profile').read_text()

    def test_reads_what_the_engine_writes(self):
        x=p.parse(SAVED)[BOARD]
        self.assertEqual(x,p.Look('Spin',(128,0,255),1.5,0.6,0.25,0.9,True,((128,0,255),(255,255,255),(64,224,208))))
        self.assertEqual(p.parse(p.render('Startup',p.parse(SAVED))),p.parse(SAVED))

    def test_older_formats_damage_and_odd_names(self):
        self.assertEqual(p.parse('a,10,20,30,breathing\nshort,1\nb,999,0,0,Static\n'),{'a':p.Look('Breathing',(10,20,30),1.0,1.0,0.0,1.0,False,())})
        two=p.parse('# format: 2\nx%2C y,1,2,3,Wave,0.5,1,0,1,0,4,5,6\nz,1,2,3,Nonsense,oops,1,0,1,0,4,5,6\n')
        self.assertEqual(list(two),['x, y']);self.assertEqual((two['x, y'].effect,two['x, y'].color),('Wave',(4,5,6)))
        self.assertIn('x%2C y,',p.render('n',two))

    def test_changes_one_device_and_keeps_the_rest(self):
        (self.dir/'Startup.profile').write_text(SAVED)
        self.store.apply([RAM],p.Look(color=(0,0,255)))
        after=self.store.saved();self.assertEqual(after[RAM].color,(0,0,255));self.assertEqual(after[BOARD],p.parse(SAVED)[BOARD]);self.assertIn('ASUS Ryujin LCD',after)
        self.assertEqual((self.dir/'Before Dreamview.profile').read_text(),SAVED)
        self.store.apply([RAM],p.look('Off'));self.assertEqual((self.dir/'Before Dreamview.profile').read_text(),SAVED)          # the first one stays
        self.assertEqual(list(self.dir.glob('*.partial')),[])

    def test_default_colors_are_not_lost(self):
        (self.dir/'defaults.cfg').write_text(f'{CHIPSET},9,8,7,Static\n')
        self.store.apply([RAM],p.look('Static'));self.assertEqual(self.store.saved()[CHIPSET].color,(9,8,7))

    def test_profiles(self):
        self.assertRaises(ValueError,self.store.save_profile,'Empty')
        self.store.apply([RAM],p.Look(color=(1,1,1)));self.store.save_profile('Night');self.store.apply([RAM],p.Look(color=(2,2,2)));self.store.apply([BOARD],p.Look(color=(3,3,3)))
        self.assertEqual(self.store.profiles(),['Before Dreamview','Night']);self.store.load_profile('Night')
        self.assertEqual((self.store.saved()[RAM].color,self.store.saved()[BOARD].color),((1,1,1),(3,3,3)))
        for bad in ('Startup','startup','../x','.hidden','a/b',''):self.assertRaises(ValueError,self.store.save_profile,bad)
        self.assertRaises(ValueError,self.store.load_profile,'Missing')

    def test_screen_reconnect_and_backup(self):
        self.assertEqual(self.store.screen(),'off');self.store.set_screen('stream');self.assertEqual((self.dir/'ryujin-lcd.txt').read_bytes(),b'stream\n')
        self.store.reconnect();self.assertRegex((self.dir/'reconnect.request').read_text(),r'^\d+\n$')
        self.assertEqual(self.store.restore(),0);self.store.apply([RAM],p.Look(color=(5,5,5)));self.assertEqual(self.store.back_up(),2)
        self.store.apply([RAM],p.Look(color=(6,6,6)));self.store.set_screen('off');self.store.restore()
        self.assertEqual((self.store.saved()[RAM].color,self.store.screen()),((5,5,5),'stream'))


class Engine:
    folder=None
    def installed(self):return self.folder
    def has_window(self):return False


class Cards(unittest.TestCase):
    def setUp(self):
        self.dir=Path(tempfile.mkdtemp());self.pc=self.dir/'ClosedRGB'
        patched=patch.dict(os.environ,CLOSEDRGB_CONFIG_DIR=str(self.pc));patched.start();self.addCleanup(patched.stop)
        self.engine=Engine();self.w=Window(self.dir,find=lambda:[],engine=self.engine);self.addCleanup(self.w.close);self.panel=self.w.lighting

    def shown(self,form):return not form.parentWidget().isHidden()

    def install(self):self.engine.folder=self.dir;self.w.tick()

    def test_hidden_until_the_engine_is_installed(self):
        self.assertFalse(self.shown(self.panel.form));self.install()
        for form in (self.panel.form,self.panel.cooler,self.panel.keeping):self.assertTrue(self.shown(form))
        self.assertEqual(self.panel.which.count(),8);self.assertFalse(self.pc.exists())          # looking writes nothing

    def test_apply_writes_all_devices_and_one(self):
        self.install();x=self.panel;x.effect.setCurrentIndex(x.effect.findData('Color Fade'));x.choose_effect();x.speed.setValue(25);x.more.click();x.apply_.click()
        saved=x.store.saved();self.assertEqual(set(saved),set(p.DEVICES));self.assertEqual((saved[RAM].effect,saved[RAM].speed,len(saved[RAM].palette)),('Color Fade',2.5,4))
        self.assertIn('not listening',x.note.text())
        x.which.setCurrentIndex(x.which.findData(RAM));x.quick['Turquoise'].click()
        self.assertEqual(x.store.saved()[RAM],p.Look(color=p.TURQUOISE));self.assertEqual(x.store.saved()[BOARD].effect,'Color Fade')
        x.quick['Off'].click();self.assertEqual(x.store.saved()[RAM],p.look('Off'))

    def test_reads_again_what_closedrgb_saved(self):
        self.install();self.pc.mkdir();(self.pc/'Startup.profile').write_text(SAVED);self.w.tick()
        self.panel.which.setCurrentIndex(self.panel.which.findData(BOARD));self.panel.show_look()
        self.assertEqual((self.panel.effect.currentData(),self.panel.speed.value(),self.panel.reverse.isChecked()),('Spin',15,True))

    def test_profiles_screen_and_restore_asks_first(self):
        self.install();x=self.panel;x.quick['White'].click();x.profile.setEditText('Day');x.save_.click();self.assertEqual(x.kept.text(),'Saved profile Day.')
        x.quick['Purple'].click();x.profile.setEditText('Day');x.load.click();self.assertEqual(x.store.saved()[RAM].color,p.WHITE)
        x.screen.setCurrentIndex(x.screen.findData('text'));x.set_screen();self.assertEqual(x.store.screen(),'text')
        x.backup.click();x.quick['Purple'].click()
        with patch.object(x,'sure',lambda:False):x.restore.click()
        self.assertEqual(x.store.saved()[RAM].color,p.PURPLE)
        with patch.object(x,'sure',lambda:True):x.restore.click()
        self.assertEqual(x.store.saved()[RAM].color,p.WHITE)
        x.profile.setEditText('no/good');x.save_.click();self.assertIn('Use a name',x.kept.text())


if __name__=='__main__':unittest.main()
