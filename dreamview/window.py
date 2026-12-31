"""The window: one page of choices, a drawing of what the lights are doing, and the switch."""
import threading

from PySide6.QtCore import QLockFile,QObject,QPointF,QRectF,Qt,QTimer,Signal
from PySide6.QtGui import QColor,QGuiApplication,QIcon,QPainter,QPen,QPixmap
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QFormLayout,QFrame,QHBoxLayout,QLabel,QLineEdit,QMessageBox,QPushButton,
                               QScrollArea,QSlider,QSpinBox,QVBoxLayout,QWidget)

from . import VERSION,govee_lan,passphrase_store,settings
from . import screen_colors as colors
from .game_telemetry import Watch,valid_passphrase
from .light_sync import Config,Sync

STYLE='''
QWidget{background:#232327;color:#e6e4ea;font-size:14px;}
QLabel#title{font-size:22px;font-weight:600;} QLabel#quiet{color:#aaa6b4;} QLabel#card{font-size:16px;font-weight:600;color:#cdb8f0;}
QFrame#panel{background:#2c2c32;border:1px solid #3c3b44;border-radius:10px;} QFrame#panel QWidget{background:#2c2c32;}
QPushButton,QComboBox,QLineEdit,QSpinBox{background:#393841;border:1px solid #514f5c;border-radius:6px;padding:6px 10px;min-height:20px;}
QFrame#panel QPushButton,QFrame#panel QComboBox,QFrame#panel QLineEdit,QFrame#panel QSpinBox{background:#393841;}
QPushButton:hover{border-color:#b79be6;} QPushButton:focus,QComboBox:focus,QLineEdit:focus,QSpinBox:focus{border:1px solid #cdb8f0;}
QPushButton#main{background:#7c5fb8;border-color:#9a7dd6;font-weight:600;padding:9px 22px;} QPushButton#main:checked{background:#393841;border-color:#514f5c;}
QPushButton:disabled,QComboBox:disabled,QSpinBox:disabled{color:#77747f;}
QScrollArea{border:none;}
QCheckBox::indicator{width:16px;height:16px;border:1px solid #8f8aa0;border-radius:4px;background:#232327;} QCheckBox::indicator:checked{background:#a98be0;border-color:#cdb8f0;}
QCheckBox::indicator:focus{border:2px solid #cdb8f0;} QCheckBox:disabled{color:#77747f;} QCheckBox::indicator:disabled{border-color:#514f5c;background:#393841;}
QSlider::groove:horizontal{height:6px;border-radius:3px;background:#514f5c;} QSlider::sub-page:horizontal{height:6px;border-radius:3px;background:#a98be0;}
QSlider::handle:horizontal{width:16px;height:16px;margin:-5px 0;border-radius:8px;background:#e6e4ea;} QSlider::handle:horizontal:focus{background:#cdb8f0;}
'''
FIND_HELP=('In the Govee Home phone app, open the light, then its settings, and switch on LAN Control. Light and PC must be on the same network. '
           'Windows may ask to let Dreamview through the firewall: allow private networks. If the light still does not show up, type its IP address, '
           'which your router lists.')
GAME_HELP=('In Star Citizen, set Game Telemetry to Yes and Local Services Access to Local Only, then copy the Game Telemetry Passphrase and save it '
           'here. It is stored encrypted for your Windows account and goes only to the game on this PC.')


class Answers(QObject):found=Signal(list,str)


class Wheel(QObject):
    """The mouse wheel scrolls the page; it never changes a choice under the pointer."""
    def eventFilter(self,widget,event):
        if event.type()==event.Type.Wheel:event.ignore();return True
        return False


class Preview(QWidget):
    """The screen with a coloured dot per spot around it, as the lights are told to look."""
    DOTS=96
    def __init__(self):super().__init__();self.setMinimumHeight(150);self.route=();self.shown=None;self.setAccessibleName('What the lights are showing')
    def show_colors(self,route,shown):
        if (route,shown)!=(self.route,self.shown):self.route,self.shown=route,shown;self.update()
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);room=QRectF(self.rect()).adjusted(18,18,-18,-18)
        width=min(room.width(),room.height()*2.3);box=QRectF(room.center().x()-width/2,room.center().y()-width/4.6,width,width/2.3)
        p.setPen(QPen(QColor('#514f5c'),1));p.setBrush(QColor('#18181b'));p.drawRoundedRect(box,6,6);p.setPen(Qt.PenStyle.NoPen)
        if self.shown and self.route:
            for i in range(self.DOTS):
                t=(i+0.5)/self.DOTS;side,forward,u=colors.at(self.route,box.width(),box.height(),t);x,y=colors.point(side,forward,u)
                out={'left':(-9,0),'right':(9,0),'top':(0,-9),'bottom':(0,9)}[side]
                p.setBrush(QColor(*(max(0,min(255,int(v))) for v in self.shown[min(len(self.shown)-1,int(t*len(self.shown)))])))
                p.drawEllipse(QPointF(box.x()+x*box.width()+out[0],box.y()+y*box.height()+out[1]),5,5)
        else:p.setPen(QColor('#aaa6b4'));p.drawText(box,int(Qt.AlignmentFlag.AlignCenter),'Lights off')
        p.end()


class Window(QWidget):
    def __init__(self,data=None,*,sync=Sync,watch=Watch,find=govee_lan.find):
        super().__init__();self.data=data or settings.folder();self.saved=settings.load(self.data);self.make_sync,self.make_watch,self.find=sync,watch,find
        self.sync=self.watch=None;self.searching=False;self.setWindowTitle('Dreamview');self.setStyleSheet(STYLE);self.resize(720,860)
        self.answers=Answers(self);self.answers.found.connect(self.found);self.wheel=Wheel(self);self.build();self.fill()
        self.timer=QTimer(self);self.timer.setInterval(66);self.timer.timeout.connect(self.tick);self.timer.start()
        # Typing an address or dragging a slider makes many changes; act on the last one.
        self.later=QTimer(self);self.later.setSingleShot(True);self.later.setInterval(400);self.later.timeout.connect(self.apply)
        if self.saved['on']:self.apply()
        self.tick()

    # Building ----------------------------------------------------------------------------------------------------
    def card(self,title):
        panel=QFrame();panel.setObjectName('panel');column=QVBoxLayout(panel);column.setContentsMargins(18,14,18,16);column.setSpacing(10)
        name=QLabel(title);name.setObjectName('card');column.addWidget(name);form=QFormLayout();form.setSpacing(10);column.addLayout(form);self.column.addWidget(panel);return form

    def note(self,text=''):
        label=QLabel(text);label.setObjectName('quiet');label.setWordWrap(True);label.setTextFormat(Qt.TextFormat.PlainText);return label

    def build(self):
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);area=QScrollArea();area.setWidgetResizable(True);outer.addWidget(area)
        page=QWidget();area.setWidget(page);self.column=QVBoxLayout(page);self.column.setContentsMargins(22,18,22,22);self.column.setSpacing(14)
        top=QHBoxLayout();title=QLabel('Dreamview');title.setObjectName('title');top.addWidget(title);top.addWidget(self.note(VERSION));top.addStretch(1)
        self.power=QPushButton();self.power.setObjectName('main');self.power.setCheckable(True);top.addWidget(self.power);self.column.addLayout(top)
        self.status=self.note();self.column.addWidget(self.status);self.preview=Preview();self.column.addWidget(self.preview)

        form=self.card('Your light');self.seek=QPushButton('Find my lights');form.addRow(self.seek)
        self.lights=QComboBox();self.lights.setAccessibleName('Lights found');form.addRow('Found',self.lights)
        self.address=QLineEdit();self.address.setPlaceholderText('For example 192.168.1.50');self.address.setMaxLength(40);form.addRow('IP address',self.address)
        self.light_note=self.note(FIND_HELP);form.addRow(self.light_note)

        form=self.card('What it does');self.match=QCheckBox('Match the colors at the edges of my screen');form.addRow(self.match)
        self.games_only=QCheckBox('Only while a game fills the screen');form.addRow(self.games_only)
        self.screen=QComboBox();form.addRow('Screen with the light',self.screen)
        self.missile=QCheckBox('Pulse red on a missile warning in Star Citizen');form.addRow(self.missile)
        self.steady=QCheckBox('Steady red instead of a pulse');form.addRow(self.steady)
        self.brightness=QSlider(Qt.Orientation.Horizontal);self.brightness.setRange(5,100);self.brightness.setAccessibleName('Brightness');form.addRow('Brightness',self.brightness)

        form=self.card('How it is mounted');self.test=QPushButton('Test for 8 seconds');form.addRow(self.test)
        form.addRow(self.note('The test shows left red, top green, right blue and bottom white. If a side is wrong, change the corner or the direction.'))
        self.layout_=QComboBox()
        for key,words in colors.LAYOUTS.items():self.layout_.addItem(words,key)
        form.addRow('Where the light runs',self.layout_)
        self.corner=QComboBox()
        for key in colors.CORNERS:self.corner.addItem(key.capitalize(),key)
        form.addRow('Starts at, seen from the front',self.corner)
        self.direction=QComboBox();self.direction.addItem('Clockwise',True);self.direction.addItem('Counterclockwise',False);form.addRow('Then goes',self.direction)
        self.segments=QSpinBox();self.segments.setRange(1,govee_lan.MOST);form.addRow('Sections',self.segments)
        self.streams=QCheckBox('Separate color per section');self.streams.setToolTip('Switch off for a light that only takes one color at a time.');form.addRow(self.streams)

        form=self.card('Star Citizen');self.secret=QLineEdit();self.secret.setEchoMode(QLineEdit.EchoMode.Password);self.secret.setMaxLength(128)
        self.secret.setPlaceholderText('Game Telemetry Passphrase');form.addRow('Passphrase',self.secret)
        row=QHBoxLayout();self.keep=QPushButton('Save passphrase');self.forget=QPushButton('Forget it');row.addWidget(self.keep);row.addWidget(self.forget);row.addStretch(1);form.addRow(row)
        self.game_note=self.note();form.addRow(self.game_note);form.addRow(self.note(GAME_HELP));self.column.addStretch(1)
        for widget in (*self.findChildren(QComboBox),self.segments,self.brightness):widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus);widget.installEventFilter(self.wheel)

    def fill(self):
        s=self.saved
        for screen in QGuiApplication.screens():
            g=screen.geometry();r=screen.devicePixelRatio();main=screen is QGuiApplication.primaryScreen()
            self.screen.addItem(f'{screen.name() or "Screen"} ({round(g.width()*r)} x {round(g.height()*r)}){", main" if main else ""}',screen.name())
        primary=QGuiApplication.primaryScreen();self.screen.setCurrentIndex(max(0,self.screen.findData(s['screen'] or (primary.name() if primary else ''))))
        self.lights.setEnabled(False);self.address.setText(s['address']);self.match.setChecked(s['match']);self.games_only.setChecked(s['games_only'])
        self.missile.setChecked(s['missile']);self.steady.setChecked(s['steady']);self.brightness.setValue(s['brightness']);self.layout_.setCurrentIndex(self.layout_.findData(s['layout']))
        self.corner.setCurrentIndex(self.corner.findData(s['corner']));self.direction.setCurrentIndex(0 if s['clockwise'] else 1)
        self.segments.setValue(s['segments']);self.streams.setChecked(s['streams']);self.power.setChecked(s['on']);self.enable()
        self.seek.clicked.connect(self.search);self.lights.activated.connect(self.pick);self.test.clicked.connect(self.try_out);self.power.toggled.connect(lambda _:self.apply())
        for box in (self.match,self.games_only,self.missile,self.steady,self.streams):box.toggled.connect(self.change)
        for box in (self.screen,self.layout_,self.corner,self.direction):box.currentIndexChanged.connect(self.change)
        self.segments.valueChanged.connect(self.change);self.brightness.valueChanged.connect(self.change);self.address.textEdited.connect(self.change)
        self.keep.clicked.connect(self.keep_secret);self.forget.clicked.connect(self.forget_secret)

    # Choices -----------------------------------------------------------------------------------------------------
    def change(self,*_):self.enable();self.later.start()

    def enable(self):
        around=self.layout_.currentData()=='around';bars=self.layout_.currentData()=='bars'
        self.games_only.setEnabled(self.match.isChecked());self.screen.setEnabled(self.match.isChecked());self.steady.setEnabled(self.missile.isChecked())
        self.corner.setEnabled(around or bars);self.direction.setEnabled(not bars)

    def choices(self):
        address=self.address.text().strip()
        return dict(self.saved,on=self.power.isChecked(),address=govee_lan.private(address),segments=self.segments.value(),layout=self.layout_.currentData(),
                    corner=self.corner.currentData(),clockwise=self.direction.currentData(),screen=self.screen.currentData() or '',match=self.match.isChecked(),
                    missile=self.missile.isChecked(),games_only=self.games_only.isChecked(),streams=self.streams.isChecked(),steady=self.steady.isChecked(),
                    brightness=self.brightness.value())

    def config(self):
        s=self.saved;screens=QGuiApplication.screens();chosen=next((x for x in screens if x.name()==s['screen']),QGuiApplication.primaryScreen())
        at=chosen.geometry().topLeft()          # Qt leaves the corner of a scaled screen in Windows' own coordinates
        return Config(s['address'],s['segments'],s['layout'],s['corner'],s['clockwise'],(at.x(),at.y()),s['match'],s['missile'],s['games_only'],s['streams'],s['brightness'],s['steady'])

    def apply(self):
        """Save the choices and run with them."""
        self.later.stop();self.saved=self.choices()
        try:settings.save(self.data,self.saved)
        except OSError as exc:self.light_note.setText('Could not save your choices ('+type(exc).__name__+').')
        if not self.saved['on'] or not self.saved['address']:self.halt()
        else:
            config=self.config()
            if self.sync is None or self.sync.config!=config or self.sync.ended():
                if self.sync is not None:self.sync.stop()
                try:self.sync=self.make_sync(config);self.sync.start()
                except (OSError,ValueError) as exc:self.sync=None;self.light_note.setText('Could not start ('+type(exc).__name__+').')
            self.listen()
        self.tick()

    def listen(self):
        """Connect to the game when the missile switch is on and a passphrase is saved."""
        if not self.saved['on'] or not self.saved['missile']:return self.hush()
        if self.watch is None:
            secret=passphrase_store.load(self.data)
            if valid_passphrase(secret):self.watch=self.make_watch(secret,self.warned);self.watch.start()

    def warned(self):
        """From the telemetry thread."""
        sync=self.sync
        if sync is not None:sync.warn()

    def hush(self):
        if self.watch is not None:self.watch.stop();self.watch=None

    def halt(self):
        self.hush()
        if self.sync is not None:self.sync.stop();self.sync=None

    def try_out(self):
        if not self.power.isChecked():self.power.setChecked(True)
        else:self.apply()
        if self.sync is not None:self.sync.test()
        self.tick()

    # Finding -----------------------------------------------------------------------------------------------------
    def search(self):
        if self.searching:return
        self.searching=True;self.seek.setEnabled(False);self.seek.setText('Looking...')
        def work():
            try:found,problem=self.find(),''
            except OSError as exc:found,problem=[],type(exc).__name__
            try:self.answers.found.emit(found,problem)
            except RuntimeError:pass         # the window closed meanwhile
        threading.Thread(target=work,name='dreamview-find',daemon=True).start()

    def found(self,rows,problem):
        self.searching=False;self.seek.setEnabled(True);self.seek.setText('Find my lights');self.lights.clear()
        for address,model in rows:self.lights.addItem(f'{model or "Govee light"} at {address}',(address,model))
        self.lights.setEnabled(bool(rows))
        if problem:self.light_note.setText('Could not search ('+problem+'). Close Govee Desktop, SignalRGB or another light program and try again, or type the address.')
        elif not rows:self.light_note.setText('No light answered. '+FIND_HELP)
        else:
            self.light_note.setText('Found. Press Test to see it light up.')
            known=[i for i in range(len(rows)) if rows[i][0]==self.saved['address']]
            self.lights.setCurrentIndex(known[0] if known else 0)
            if not known:self.pick()

    def pick(self,*_):
        chosen=self.lights.currentData()
        if not chosen:return
        address,model=chosen
        if model!=self.saved['model'] or address!=self.saved['address']:
            self.saved['model']=model;self.address.setText(address)
            if model in govee_lan.SEGMENTS:self.segments.setValue(govee_lan.SEGMENTS[model])
            if model in govee_lan.BARS:self.layout_.setCurrentIndex(self.layout_.findData('bars'))
        self.apply()

    # The passphrase ----------------------------------------------------------------------------------------------
    def keep_secret(self):
        secret=self.secret.text().strip();self.secret.clear()
        if not valid_passphrase(secret):self.game_note.setText('That is not a passphrase the game would make.');return
        try:passphrase_store.save(self.data,secret)
        except OSError as exc:self.game_note.setText('Could not store it ('+type(exc).__name__+').');return
        self.hush();self.listen();self.tick()

    def forget_secret(self):
        self.hush()
        try:passphrase_store.forget(self.data)
        except OSError as exc:self.game_note.setText('Could not remove it ('+type(exc).__name__+').');return
        self.tick()

    # What it says ------------------------------------------------------------------------------------------------
    def tick(self):
        on=self.power.isChecked();self.power.setText('Turn off' if on else 'Turn on')
        self.status.setText('Off.' if not on else self.sync.status if self.sync is not None else 'Find your light first, or type its address.')
        shown=self.sync.shown if self.sync is not None and self.sync.on else None
        if not self.isMinimized():self.preview.show_colors(self.sync.route if self.sync is not None else (),shown)
        has=passphrase_store.store_path(self.data).is_file();self.forget.setEnabled(has)
        self.game_note.setText(self.watch.status if self.watch is not None else 'Passphrase saved. Connects when the lights are on.' if has else 'No passphrase saved, so no missile warning.')

    def closeEvent(self,event):self.timer.stop();self.later.stop();self.halt();super().closeEvent(event)


def icon():
    pix=QPixmap(64,64);pix.fill(Qt.GlobalColor.transparent);p=QPainter(pix);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor('#b79be6'),7));p.setBrush(QColor('#18181b'));p.drawRoundedRect(QRectF(6,14,52,36),7,7);p.end();return QIcon(pix)


def main(smoke=False):
    app=QApplication([]);app.setApplicationName('Dreamview');app.setWindowIcon(icon());data=settings.folder();data.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(data/'running.lock'));lock.setStaleLockTime(0)
    if not lock.tryLock(100):QMessageBox.information(None,'Dreamview','Dreamview is already open.');return 1
    window=Window(data);window.show()
    if smoke:QTimer.singleShot(1500,window.close)
    return app.exec()
