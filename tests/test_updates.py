"""Finding and checking an update. No network: GitHub's answers are stand-ins."""
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from dreamview import VERSION
from dreamview import updates as u

BODY=b'setup'*1000


def release(tag='v99.0.0',**change):
    asset=dict(name=u.SETUP,browser_download_url=u.DOWNLOADS+'v99.0.0/'+u.SETUP,digest='sha256:'+hashlib.sha256(BODY).hexdigest(),size=len(BODY));asset.update(change)
    return dict(tag_name=tag,assets=[dict(name='other'),asset])


class Updates(unittest.TestCase):
    def test_only_a_newer_version(self):
        self.assertEqual(u.newer(release()).version,'99.0.0');self.assertIsNone(u.newer(release('v'+VERSION)));self.assertIsNone(u.newer(release('v0.0.9')))
        self.assertIsNotNone(u.newer(release('v0.10.0'),'0.9.0'))

    def test_only_this_repository_and_only_with_a_checksum(self):
        for bad in (dict(browser_download_url='https://github.com/other/Dreamview/releases/download/v9/x'),dict(browser_download_url='http://github.com/'),dict(digest=None),
                    dict(digest='md5:1'),dict(size=u.MOST+1),dict(size=True),dict(name='x.exe')):self.assertRaises(u.UpdateError,u.newer,release(**bad))
        for bad in ([],{},{'tag_name':'latest'},{'tag_name':'v99.0.0','assets':5}):self.assertRaises(u.UpdateError,u.newer,bad)

    def test_look(self):
        self.assertEqual(u.look(lambda url:io.BytesIO(json.dumps(release()).encode())).version,'99.0.0');self.assertRaises(u.UpdateError,u.look,lambda url:io.BytesIO(b'<html>'))
        def fails(code):
            def get(url):raise urllib.error.HTTPError(url,code,'',{},None)
            return get
        self.assertIsNone(u.look(fails(404)));self.assertRaises(u.UpdateError,u.look,fails(403))

    def test_download_is_checked(self):
        with tempfile.TemporaryDirectory() as d:
            update=u.newer(release());seen=[];path=u.download(update,d,seen.append,lambda url:io.BytesIO(BODY));self.assertEqual(path.read_bytes(),BODY);self.assertEqual(seen[-1],1)
            u.tidy(d);self.assertFalse(path.exists())
            for wrong in (b'x'*len(BODY),BODY[:-1],BODY+b'x',b''):
                self.assertRaises(u.UpdateError,u.download,update,d,get=lambda url,w=wrong:io.BytesIO(w));self.assertEqual(list(Path(d,'update').iterdir()),[])
            self.assertRaises(u.UpdateError,u.download,update,d,get=lambda url:io.BytesIO(BODY),stopped=lambda:True)

    def test_a_redirect_away_from_https_is_refused(self):
        request=u.urllib.request.Request(u.LATEST);self.assertRaises(u.UpdateError,u.OnlyHttps().redirect_request,request,None,302,'',{},'http://example.com/')


if __name__=='__main__':unittest.main()
