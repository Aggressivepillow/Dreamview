"""Fetching the PC engine. No network: GitHub's answers are stand-ins."""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from dreamview import pc_engine as e
from dreamview import updates as u


def zipped(*names):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name in names:z.writestr(name,'x')
    return out.getvalue()


def answer(body,tag='v1.1.0',**change):
    asset=dict(name=f'ClosedRGB-{tag}-windows-x64.zip',browser_download_url=e.DOWNLOADS+tag+'/a.zip',digest='sha256:'+hashlib.sha256(body).hexdigest(),size=len(body));asset.update(change)
    return dict(tag_name=tag,assets=[asset])


def github(body,said):return lambda url:io.BytesIO(json.dumps(said).encode() if url==e.LATEST else body)


class Engine(unittest.TestCase):
    def test_the_copy_that_came_with_dreamview_needs_no_download(self):
        app=Path(tempfile.mkdtemp());(app/'pc-engine').mkdir();(app/'pc-engine'/e.INSTALLER).write_text('x')
        def offline(url):raise AssertionError('went online')
        with patch.object(e.sys,'frozen',True,create=True),patch.object(e.sys,'executable',str(app/'Dreamview.exe')):
            self.assertEqual(e.fetch(app,get=offline),app/'pc-engine'/e.INSTALLER)
            (app/'pc-engine'/e.INSTALLER).unlink();self.assertIsNone(e.bundled())
        self.assertIsNone(e.bundled())

    def test_downloads_checks_and_unpacks(self):
        body=zipped('install.bat','ClosedRGB_GUI.exe')
        with tempfile.TemporaryDirectory() as d:
            path=e.fetch(d,get=github(body,answer(body)));self.assertEqual(path.name,'install.bat');self.assertTrue(path.with_name('ClosedRGB_GUI.exe').is_file())
            self.assertTrue(e.fetch(d,get=github(body,answer(body))).is_file())          # a second time starts afresh
            u.tidy(d);self.assertTrue(path.is_file())          # Dreamview's own updates leave it alone

    def test_refuses_what_it_cannot_check(self):
        body=zipped('install.bat')
        for said in (answer(body,'v1.0.7'),answer(body,digest=None),answer(body,browser_download_url='https://github.com/other/x.zip'),answer(body,name='x.zip'),
                     answer(body,size=e.MOST+1),[],{'tag_name':'v1.1.0','assets':3}):self.assertRaises(u.UpdateError,e.release,said)
        with tempfile.TemporaryDirectory() as d:
            self.assertRaisesRegex(u.UpdateError,'right file',e.fetch,d,get=github(b'y'*len(body),answer(body)))
            bad=b'not a zip';self.assertRaisesRegex(u.UpdateError,'right file',e.fetch,d,get=github(bad,answer(bad)))
            empty=zipped('readme');self.assertRaisesRegex(u.UpdateError,'no installer',e.fetch,d,get=github(empty,answer(empty)))

    def test_names_stay_inside_the_folder(self):
        body=zipped('../../evil','install.bat')
        with tempfile.TemporaryDirectory() as d:
            e.fetch(d,get=github(body,answer(body)));self.assertFalse(Path(d,'evil').exists());self.assertTrue(Path(d,'pc-engine','files','evil').is_file())


if __name__=='__main__':unittest.main()
