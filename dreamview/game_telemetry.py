"""Reads a few things from Star Citizen: the ship's missile warning light, and how full a few gauges are (READINGS), through CIG's official local telemetry (SDK 5.0.4).

Read only, and only from the game on this PC (fixed loopback address, no proxy). The game sends whole frames; everything except the
frame number, that light and those gauges is ignored and nothing is kept. CIG describes the light as "Incoming missile warning": it does not say
who fired, from where, or whether a missile is still only locking.
"""
import base64
import hashlib
import threading
from functools import lru_cache

TARGET='127.0.0.1:2942'
METHOD='/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream'
NAME='sc.game.telemetry.v1.GameTelemetryService'
LIT=frozenset((3,4,5,6))         # minor or major, flashing or on
# What a light can warn about, and the words for it in the window.
READINGS={'hull':'Ship health','shields':'Shields','fuel':'Hydrogen fuel','quantum':'Quantum fuel','pilot':'Your health'}
MAX_MESSAGE=1024*1024
SLOWEST=15.0
WAITING='Star Citizen is not running, or its telemetry is off.'
CONNECTED='Connected to Star Citizen.'
REJECTED='The game did not accept the passphrase. Copy the current one from the game and save it here.'


def valid_passphrase(value):
    """Up to 128 printable ASCII characters, as the game makes or accepts them."""
    return isinstance(value,str) and 1<=len(value)<=128 and all(32<=ord(c)<=126 for c in value)


@lru_cache(maxsize=1)
def messages():
    """(request, frame) classes from CIG's unmodified schema."""
    from google.protobuf import descriptor_pb2,descriptor_pool,message_factory

    from .official_schema import DESCRIPTOR_SET_B64,SHA256
    raw=base64.b64decode(''.join(DESCRIPTOR_SET_B64),validate=True)
    if hashlib.sha256(raw).hexdigest()!=SHA256:raise ValueError('Telemetry schema is damaged.')
    files=descriptor_pb2.FileDescriptorSet();files.ParseFromString(raw);pool=descriptor_pool.DescriptorPool()
    for file in files.file:pool.Add(file)
    method=pool.FindServiceByName(NAME).FindMethodByName('TelemetryStream');get=message_factory.GetMessageClass
    return get(method.input_type),get(method.output_type)


def missile(frame):
    """True while the missile light of the ship you are in is lit."""
    if not frame.HasField('vehicle') or not frame.vehicle.HasField('state') or not frame.vehicle.state.HasField('annunciators'):return False
    return frame.vehicle.state.annunciators.misl in LIT


def readings(frame):
    """{name in READINGS: 1.0 full to 0.0 empty} for what this frame has. 'hull' is the game's health of the whole ship, not the hull alone."""
    out={}
    if frame.HasField('vehicle') and frame.vehicle.HasField('state'):
        s=frame.vehicle.state
        if s.HasField('health'):out['hull']=s.health
        # A ship with its shields switched off on purpose is not under attack.
        if s.HasField('shields') and (not s.HasField('power') or s.power.shield_generators):out['shields']=s.shields.level
        if s.HasField('flight') and s.flight.HasField('instruments'):
            i=s.flight.instruments;out['fuel']=i.hydrogen_fuel
            if i.HasField('quantum_fuel'):out['quantum']=i.quantum_fuel
    if frame.HasField('actor') and frame.actor.HasField('vitals') and frame.actor.vitals.HasField('health'):
        h=frame.actor.vitals.health
        if h.max>0:out['pilot']=h.current/h.max
    return {k:min(1.0,max(0.0,v)) for k,v in out.items() if v==v}


def open_channel():
    import grpc
    return grpc.insecure_channel(TARGET,options=[('grpc.enable_http_proxy',0),('grpc.enable_retries',0),
        ('grpc.max_receive_message_length',MAX_MESSAGE),('grpc.max_send_message_length',4096),('grpc.primary_user_agent','Dreamview')])


class Watch:
    """A background thread that calls lit() for every new frame in which the light is on, and ship() with every new frame's readings. Reconnects until stop()."""
    def __init__(self,passphrase,lit,*,ship=None,channel=open_channel):
        if not valid_passphrase(passphrase):raise ValueError('Invalid passphrase.')
        self.secret=passphrase;self.lit=lit;self.ship=ship;self.readings={};self.channel=channel;self.status=WAITING;self.ended=threading.Event();self.call=None;self.thread=None

    def start(self):self.thread=threading.Thread(target=self.run,name='dreamview-telemetry',daemon=True);self.thread.start()

    def stop(self,wait=1.0):
        self.ended.set();call=self.call
        if call is not None:call.cancel()
        if self.thread is not None:self.thread.join(wait)

    def run(self):
        delay=1.0
        while not self.ended.is_set():
            seen,again=self.connect()
            if not again:return
            delay=1.0 if seen else min(delay*2,SLOWEST)
            self.ended.wait(delay)

    def connect(self):
        """One connection, until it ends. (whether a frame arrived, whether to try again)"""
        import grpc
        request,frame_class=messages();channel=self.channel();last=None
        try:
            stream=channel.unary_stream(METHOD,request_serializer=request.SerializeToString,response_deserializer=frame_class.FromString)
            self.call=stream(request(),metadata=(('authorization','Bearer '+self.secret),))
            if self.ended.is_set():self.call.cancel()
            for frame in self.call:
                if self.ended.is_set():break
                number=frame.header.sequence
                if last is not None and number<=last:continue          # a frozen game repeats its last frame
                last=number;self.status=CONNECTED
                if missile(frame):self.lit()
                self.readings=readings(frame)
                if self.ship:self.ship(self.readings)
            self.status=WAITING
        except grpc.RpcError as exc:
            code=getattr(exc.code(),'name','')
            if code=='UNAUTHENTICATED':self.status=REJECTED;return last is not None,False
            self.status=WAITING if code in ('UNAVAILABLE','CANCELLED','DEADLINE_EXCEEDED') else 'The connection to the game stopped ('+code+'). Trying again.'
        except Exception as exc:self.status='The connection to the game stopped ('+type(exc).__name__+'). Trying again.'
        finally:self.call=None;self.readings={};channel.close()
        return last is not None,True
