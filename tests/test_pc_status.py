"""The block the PC engine fills, and what the cards make of it. The block is a stand-in: no engine and no Windows."""
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication

from dreamview import pc_status as s
from dreamview.pc_lighting import Look,Store
from dreamview.window import Window

APP=QApplication.instance() or QApplication([])


def block(text,*,now=10000,sequence=2,picture=1,version=1):
    head=b'CRST'+struct.pack('<IQIII',version,now,sequence,len(text),picture)+text.encode()
    return head.ljust(s.FRAME_AT,b'\0')+bytes([200,0,0])*(s.WIDTH*s.HEIGHT)


class Block(unittest.TestCase):
    def test_reads_a_fresh_block_only(self):
        values,frame=s.parse(block('cpu=54.0\nfan.1=1200\n'),10500)
        self.assertEqual(values,{'cpu':'54.0','fan.1':'1200'});self.assertEqual(len(frame),s.WIDTH*s.HEIGHT*3)
        self.assertIsNone(s.parse(block('a=1'),20000));self.assertIsNone(s.parse(block('a=1',sequence=3),10000));self.assertIsNone(s.parse(block('a=1',version=2),10000))
        self.assertIsNone(s.parse(b'CRST',10000));self.assertIsNone(s.parse(block('a=1',picture=0),10000)[1])

    def test_words(self):
        text=s.words({'cpu':'54.0','probe.1':'31.5','fan.1':'1200','commander.live':'1','commander.max':'1'})
        self.assertEqual(text,'CPU 54.0 °C\nWater probe 1 31.5 °C\nFans and pump: port 1 1200 RPM\nPump and fan ports fixed at 100%.')
        self.assertIn('Safety stop',s.words({'commander.safety':'1'}));self.assertEqual(s.words({}),'')


class Engine:
    def installed(self):return Path('.')
    def has_window(self):return False


class Cards(unittest.TestCase):
    def setUp(self):
        self.dir=Path(tempfile.mkdtemp());self.pc=self.dir/'ClosedRGB'
        patched=patch.dict(os.environ,CLOSEDRGB_CONFIG_DIR=str(self.pc));patched.start();self.addCleanup(patched.stop)
        self.w=Window(self.dir,find=lambda:[],engine=Engine());self.addCleanup(self.w.close);self.panel=self.w.lighting;self.w.tick()

    def test_readings_and_picture(self):
        x=self.panel;x.show_readings(None);self.assertIn('Update the PC engine',x.readings.text());self.assertTrue(x.picture.isHidden())
        x.show_readings(s.parse(block('cpu=54.0\n'),10000));self.assertEqual(x.readings.text(),'CPU 54.0 °C');self.assertFalse(x.picture.isHidden())
        self.assertEqual(x.picture.pixmap().toImage().pixelColor(5,5).red(),200)

    def test_effect_presets_and_log(self):
        x=self.panel;x.effect.setCurrentIndex(x.effect.findData('Wave'));x.choose_effect();x.speed.setValue(20);x.reverse.setChecked(True)
        x.preset.setEditText('Slow');x.save_effect.click();x.quick['White'].click();x.preset.setEditText('Slow');x.load_effect.click()
        self.assertEqual((x.effect.currentData(),x.speed.value(),x.reverse.isChecked()),('Wave',20,True));self.assertIn('Press Apply',x.note.text())
        x.log_.click();self.assertIn('not written',x.log.toPlainText());x.log_.click()
        (self.pc/'background.log').write_text('one\ntwo\n');x.log_.click();self.assertEqual(x.log.toPlainText(),'one\ntwo')

    def test_a_preset_the_engine_saved(self):
        folder=self.pc/'presets'/'effects';folder.mkdir(parents=True)
        (folder/'Old.epreset').write_text('Old\nBreathing\n0.5\n0\n1\n2\n0\n');(folder/'Bad.epreset').write_text('Bad\n')
        self.assertEqual(Store(self.pc).load_preset('Old'),Look('Breathing',(255,255,255),2.0,0.5))
        self.assertRaises(ValueError,Store(self.pc).load_preset,'Bad')


if __name__=='__main__':unittest.main()
