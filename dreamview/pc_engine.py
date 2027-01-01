"""The PC engine: ClosedRGB, a separate GPL program, which drives the PC's own lights. Dreamview fetches its release and starts its installer.

Like updates.py it uses only GitHub's releases, only after a click, and only a file whose SHA-256 matches what GitHub lists. Nothing is installed
quietly: ClosedRGB's install.bat says what it will change and waits for a key, and Windows asks before it gets administrator rights. It lives in
Program Files, never among Dreamview's own files, because it runs with those rights. Source: https://github.com/Aggressivepillow/ClosedRGB
"""
import json
import os
import shutil
import zipfile
from pathlib import Path

from . import updates as u

REPO='Aggressivepillow/ClosedRGB'
LATEST=f'https://api.github.com/repos/{REPO}/releases/latest'
DOWNLOADS=f'https://github.com/{REPO}/releases/download/'
OLDEST=(1,1,0)          # the first that follows Dreamview
MOST=100*1024*1024      # unpacked
INSTALLER='install.bat'
WINDOW='ClosedRGB_GUI.exe'


def installed():
    """ClosedRGB's folder when it is installed, else None."""
    base=os.environ.get('ProgramW6432') or os.environ.get('ProgramFiles')
    if os.name!='nt' or not base:return None
    folder=Path(base)/'ClosedRGB'
    return folder if (folder/'ClosedRGB_Background.exe').is_file() else None


def release(data):
    """The download in GitHub's answer about the newest ClosedRGB."""
    tag=u.number(data.get('tag_name')) if isinstance(data,dict) else None
    if tag is None:raise u.UpdateError('GitHub sent an answer Dreamview does not understand.')
    version='.'.join(map(str,tag))
    if tag<OLDEST:raise u.UpdateError('The PC engine that works with Dreamview is not published yet.')
    assets=data.get('assets')
    for a in assets if isinstance(assets,list) else []:
        if not isinstance(a,dict) or a.get('name')!=f'ClosedRGB-v{version}-windows-x64.zip':continue
        url,digest,size=a.get('browser_download_url'),u.DIGEST.match(str(a.get('digest'))),a.get('size')
        if isinstance(url,str) and url.startswith(DOWNLOADS) and digest and type(size) is int and 0<size<=MOST:return u.Update(version,url,digest[1],size)
    raise u.UpdateError('The PC engine has no download that can be checked.')


def unpack(archive,folder):
    try:
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist())>MOST:raise u.UpdateError('The download was not the right file. Nothing was installed.')
            z.extractall(folder)          # zipfile keeps every name inside the folder
    except zipfile.BadZipFile as exc:raise u.UpdateError('The download was not the right file. Nothing was installed.') from exc


def fetch(data,progress=lambda share:None,get=u.fetch,stopped=lambda:False):
    """Download, check and unpack. The path of the installer."""
    try:
        with get(LATEST) as r:update=release(json.loads(r.read(1024*1024)))
    except OSError as exc:raise u.UpdateError('Could not reach GitHub.') from exc
    except (ValueError,RecursionError) as exc:raise u.UpdateError('GitHub sent an answer Dreamview does not understand.') from exc
    folder=Path(data)/'pc-engine';shutil.rmtree(folder,ignore_errors=True)
    archive=u.download(update,data,progress,get,stopped,name='ClosedRGB.zip',folder='pc-engine')
    unpack(archive,folder/'files');path=folder/'files'/INSTALLER
    if not path.is_file():raise u.UpdateError('The PC engine download has no installer. Your security software may have removed files.')
    return path


def start(path):
    """Open the installer, or ClosedRGB's window, as a double click would: without administrator rights."""
    if os.name!='nt':raise u.UpdateError('This needs Windows.')
    os.environ['PYINSTALLER_RESET_ENVIRONMENT']='1'
    try:os.startfile(str(path),cwd=str(Path(path).parent))
    except OSError as exc:raise u.UpdateError('Windows did not start it. Your security software may have blocked it.') from exc
