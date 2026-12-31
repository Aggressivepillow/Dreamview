"""Talk to Govee lights on the player's own network, without Govee's software or account.

Needs LAN Control switched on for the light in the Govee Home app. Commands are small UDP messages to the light's port 4003: Govee's
documented on/off and colour ones, and its colour stream (the "razer" command), which Govee does not document; its shape comes from
public notes of other projects. Only private IPv4 addresses are ever used. find() is the only thing that listens, for a few
seconds after a click: lights always answer on port 4002. Lights do not confirm a command, so nothing here can say that one arrived.
"""
import base64
import ipaddress
import json
import re
import socket
import time
from functools import reduce

SCAN=('239.255.255.250',4001)
ANSWERS=4002
COMMANDS=4003
HOME=tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
MODEL=re.compile(r'[A-Z0-9]{4,8}\Z')
DEVICE=re.compile(r'[0-9A-Fa-f:]{8,40}\Z')
MOST=75            # segments in one message
# How many colours a model takes at once, from public lists of other projects. Anything else starts at 10 and can be changed.
SEGMENTS={'H6609':10,'H6167':10,'H6168':20,'H6046':20,'H6047':20,'H6048':20,'H6056':6,'H612F':12,'H618C':15,'H619A':20,'H619B':15,
          'H619C':15,'H619D':15,'H619E':10,'H619Z':12,'H61E0':20,'H61E1':15}
BARS=frozenset(('H6046','H6047','H6048','H6056'))


def private(address):
    """The address when it is an ordinary home-network IPv4 one, else ''."""
    try:ip=ipaddress.IPv4Address(str(address).strip())
    except ValueError:return ''
    return str(ip) if any(ip in net for net in HOME) else ''


def message(cmd,data):return json.dumps({'msg':{'cmd':cmd,'data':data}},separators=(',',':')).encode()


def packet(body):
    """BB, the length, the body and a check byte, wrapped as the light expects it."""
    raw=b'\xbb'+(len(body)-1).to_bytes(2,'big')+body
    return raw+bytes((reduce(lambda a,b:a^b,raw),))


def stream(on):return message('razer',{'pt':base64.b64encode(packet(bytes((0xb1,1 if on else 0)))).decode()})


def frame(colors):
    """One colour per segment. The 0 asks for separate segments, not a blend."""
    if not 1<=len(colors)<=MOST:raise ValueError('Unsupported number of segments.')
    return message('razer',{'pt':base64.b64encode(packet(bytes((0xb0,0,len(colors)))+bytes(v for c in colors for v in c))).decode()})


def turn(on):return message('turn',{'value':1 if on else 0})


def whole(color):
    r,g,b=color;return message('colorwc',{'color':{'r':r,'g':g,'b':b},'colorTemInKelvin':0})


def answered(raw,sender):
    """(address, model, device id) from one answer, or None. The address is where the message came from, never what it claims."""
    try:data=json.loads(raw.decode('utf-8'))['msg']
    except (ValueError,KeyError,TypeError,RecursionError):return None
    if not isinstance(data,dict) or data.get('cmd')!='scan' or not isinstance(data.get('data'),dict):return None
    address=private(sender);model=data['data'].get('sku');device=data['data'].get('device')
    return (address,model if isinstance(model,str) and MODEL.match(model) else '',device if isinstance(device,str) and DEVICE.match(device) else '') if address else None


def interfaces():
    """This PC's own home-network addresses: with a VPN or virtual machines the default one may be the wrong one."""
    try:return [a for a in socket.gethostbyname_ex(socket.gethostname())[2] if private(a)][:8]
    except OSError:return []


def find(seconds=3.0,clock=time.monotonic):
    """[(address, model, device id)] of the lights that answer. Raises OSError when port 4002 is taken, for example by another light program."""
    found={}
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.bind(('',ANSWERS));s.settimeout(0.25);ask=message('scan',{'account_topic':'reserve'});sent=0
        for address in interfaces() or [None]:
            try:
                if address:s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(address))
                s.sendto(ask,SCAN);sent+=1
            except OSError:continue
        if not sent:raise OSError('No network to ask on.')
        end=clock()+seconds
        while clock()<end and len(found)<32:
            try:raw,(sender,_)=s.recvfrom(4096)
            except TimeoutError:continue
            except ConnectionResetError:continue      # Windows reports an earlier message nobody took
            got=answered(raw,sender)
            if got:found[got[0]]=got
    return sorted(found.values())


class Light:
    """Sends to one light. Never listens."""
    def __init__(self,address):
        self.address=private(address)
        if not self.address:raise ValueError('Not a home-network address.')
        self.socket=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.socket.setblocking(False)
    def send(self,data):
        try:self.socket.sendto(data,(self.address,COMMANDS))
        except BlockingIOError:pass          # the next frame is along in a moment
    def close(self):self.socket.close()
