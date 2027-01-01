"""Looks for a newer Dreamview on its GitHub releases page and, after a click, fetches and starts that installer.

With pc_engine.py, which uses these checks too, the only thing in Dreamview that uses the internet. It asks GitHub for the newest release and sends nothing about the player. The installer
must come from this repository and match the SHA-256 that GitHub lists for it. Updates are not signed: whoever can publish a release here can
update the app.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import VERSION

REPO='Aggressivepillow/Dreamview'
LATEST=f'https://api.github.com/repos/{REPO}/releases/latest'
DOWNLOADS=f'https://github.com/{REPO}/releases/download/'
SETUP='Dreamview-Setup.exe'
NUMBER=re.compile(r'v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})\Z')
DIGEST=re.compile(r'sha256:([0-9a-f]{64})\Z')
MOST=300*1024*1024
PART=256*1024


class UpdateError(Exception):pass


@dataclass(frozen=True)
class Update:
    version:str
    url:str
    sha256:str
    size:int


class OnlyHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not newurl.lower().startswith('https://'):raise UpdateError('GitHub sent an unsafe address.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(url):return urllib.request.build_opener(OnlyHttps).open(urllib.request.Request(url,headers={'User-Agent':'Dreamview'}),timeout=15)


def number(text):
    found=NUMBER.match(text) if isinstance(text,str) else None
    return tuple(map(int,found.groups())) if found else None


def newer(data,current=VERSION):
    """The Update in GitHub's answer, or None when this version is the newest."""
    if not isinstance(data,dict) or number(data.get('tag_name')) is None:raise UpdateError('GitHub sent an answer Dreamview does not understand.')
    if number(data['tag_name'])<=number(current):return None
    version='.'.join(map(str,number(data['tag_name'])));assets=data.get('assets')
    for a in assets if isinstance(assets,list) else []:
        if not isinstance(a,dict) or a.get('name')!=SETUP:continue
        url,digest,size=a.get('browser_download_url'),DIGEST.match(str(a.get('digest'))),a.get('size')
        if isinstance(url,str) and url.startswith(DOWNLOADS) and digest and type(size) is int and 0<size<=MOST:return Update(version,url,digest[1],size)
    raise UpdateError('The new version has no installer that can be checked.')


def look(get=fetch):
    try:
        with get(LATEST) as r:raw=r.read(1024*1024+1)
    except OSError as exc:
        if getattr(exc,'code',0)==404:return None         # nothing released yet
        raise UpdateError('Could not reach GitHub.') from exc
    try:return newer(json.loads(raw))
    except (ValueError,RecursionError) as exc:raise UpdateError('GitHub sent an answer Dreamview does not understand.') from exc


def place(data):return Path(data)/'update'


def tidy(data):shutil.rmtree(place(data),ignore_errors=True)


def download(update,data,progress=lambda share:None,get=fetch,stopped=lambda:False,name=SETUP,folder='update'):
    """The path of the checked file. Nothing is left behind when it does not match."""
    path=Path(data)/folder/name;part=path.with_suffix('.partial');sha=hashlib.sha256();done=0
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        with get(update.url) as r,part.open('wb') as f:
            while block:=r.read(PART):
                done+=len(block)
                if stopped():raise UpdateError('Stopped.')
                if done>update.size:raise UpdateError('The download was not the right file. Nothing was installed.')
                f.write(block);sha.update(block);progress(done/update.size)
        if done!=update.size or sha.hexdigest()!=update.sha256:raise UpdateError('The download was not the right file. Nothing was installed.')
        os.replace(part,path);return path
    except OSError as exc:raise UpdateError('The download stopped. Try again.') from exc
    finally:part.unlink(missing_ok=True)


def install(path):
    """Start the installer, which waits for Dreamview to close, replaces it and opens the new one."""
    if os.name!='nt':raise UpdateError('Updating needs Windows.')
    try:subprocess.Popen([str(path),'/SILENT','/SUPPRESSMSGBOXES','/NORESTART','/UPDATE=1'],cwd=os.environ.get('SystemRoot') or None,close_fds=True,
                         env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT='1'))
    except OSError as exc:raise UpdateError('Windows did not start the installer.') from exc


def packaged():return os.name=='nt' and bool(getattr(sys,'frozen',False))


def later(work,done):
    """work() on a thread, then done(result, problem) on that same thread."""
    def run():
        try:result,problem=work(),''
        except UpdateError as exc:result,problem=None,str(exc)
        except Exception as exc:result,problem=None,'The update did not work ('+type(exc).__name__+').'
        try:done(result,problem)
        except RuntimeError:pass         # the window closed meanwhile
    threading.Thread(target=run,name='dreamview-update',daemon=True).start()
