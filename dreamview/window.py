"""The window: one page of choices, a drawing of what the lights are doing, and the switch."""
import os
import threading
from pathlib import Path

from PySide6.QtCore import QLockFile,QObject,QPointF,QRectF,Qt,QTimer,Signal
from PySide6.QtGui import QColor,QGuiApplication,QIcon,QPainter,QPen
from PySide6.QtWidgets import (QApplication,QCheckBox,QColorDialog,QComboBox,QFormLayout,QFrame,QHBoxLayout,QLabel,QLineEdit,QMenu,QMessageBox,QPushButton,
                               QScrollArea,QSlider,QSpinBox,QSystemTrayIcon,QVBoxLayout,QWidget)

from . import VERSION,effects,govee_lan,passphrase_store,pc_engine,pc_link,pc_panel,settings,startup,updates
from . import screen_colors as colors
from .game_telemetry import READINGS,Watch,valid_passphrase
from .light_sync import Config,Rig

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
QScrollBar:vertical{background:#232327;width:14px;margin:0;} QScrollBar::handle:vertical{background:#6a6678;border-radius:5px;min-height:40px;margin:2px;}
QScrollBar::handle:vertical:hover{background:#a98be0;} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:none;}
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

PC_HELP=('Your PC lights are driven by the PC engine (ClosedRGB, free software), which needs saved startup lighting (press Apply to my PC under PC lighting). Game colors are the average of what your linked '
         'lights take from the screen. The shield bar needs the Star Citizen passphrase below and shows on the RAM only. Your ClosedRGB lighting comes back afterwards. The test works whether or not Dreamview is turned on.')


class Answers(QObject):
    found=Signal(list,str);engine=Signal(object,str);looked=Signal(object,str);fetched=Signal(object,str);share=Signal(float)


class Wheel(QObject):
    """The mouse wheel scrolls the page; it never changes a choice under the pointer."""
    def eventFilter(self,widget,event):
        if event.type()==event.Type.Wheel:event.ignore();return True
        return False


EDGES={'around':'all four edges','three':'the left, top and right edges','bars':'the left and right edges','top':'the top edge','bottom':'the bottom edge'}


class Strip(QWidget):
    """One box per section, in the colors that were sent."""
    def __init__(self):super().__init__();self.setFixedHeight(18);self.colors=()
    def show_colors(self,colors_):
        colors_=tuple(tuple(c) for c in colors_ or ())
        if colors_!=self.colors:self.colors=colors_;self.setToolTip(' '.join('#%02x%02x%02x'%c for c in colors_));self.update()
    def paintEvent(self,_):
        p=QPainter(self);p.setPen(QPen(QColor('#514f5c'),1))
        if not self.colors:p.setBrush(QColor('#18181b'));p.drawRect(QRectF(0.5,0.5,self.width()-1,self.height()-1))
        wide=(self.width()-1)/max(1,len(self.colors))
        for i,c in enumerate(self.colors):p.setBrush(QColor(*c));p.drawRect(QRectF(0.5+i*wide,0.5,wide,self.height()-1))
        p.end()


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
    closed=Signal()
    def __init__(self,data=None,*,sync=Rig,watch=Watch,find=govee_lan.find,update=updates,pc=pc_link.Link,engine=pc_engine):
        super().__init__();self.data=data or settings.folder();self.saved=settings.load(self.data);self.lights=self.saved['lights'] or [dict(settings.LIGHT)];self.index=0;self.make_sync,self.make_watch,self.find=sync,watch,find
        self.sync=self.watch=self.tray=self.doorbell=None;self.searching=False;self.updates=update;self.engine=engine;self.fetching=False;self.pc=pc();self.update_ready=None;self.updating=self.closing=self.quitting=self.told=False;self.setWindowTitle('Dreamview');self.setStyleSheet(STYLE);self.resize(720,860)
        self.answers=Answers(self);self.answers.found.connect(self.found);self.answers.looked.connect(self.looked);self.answers.fetched.connect(self.fetched);self.answers.engine.connect(self.engine_ready)
        self.answers.share.connect(lambda share:self.update_note.setText(f'Downloading, {share:.0%}'));self.wheel=Wheel(self);self.build();self.fill()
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
        self.seek_update=QPushButton('Check for updates');top.addWidget(self.seek_update)
        self.power=QPushButton();self.power.setObjectName('main');self.power.setCheckable(True);top.addWidget(self.power);self.column.addLayout(top)
        self.offer=QPushButton();self.offer.setObjectName('main');self.offer.hide();self.column.addWidget(self.offer)
        self.update_note=self.note();self.update_note.hide();self.column.addWidget(self.update_note)          # shown once it has looked
        self.status=self.note();self.column.addWidget(self.status);self.preview=Preview();self.column.addWidget(self.preview)

        form=self.card('What each light is being sent');self.sends=[]
        for _ in range(settings.MANY):
            words=self.note();strip=Strip();form.addRow(words);form.addRow(strip);self.sends.append((words,strip))
        self.send_form=form;form.addRow(self.note('Lights never answer back, so this is what Dreamview sends, not proof of what a light shows.'))

        form=self.card('Your lights');self.seek=QPushButton('Find my lights');form.addRow(self.seek)
        self.which=QComboBox();form.addRow('Light',self.which)
        self.name=QLineEdit();self.name.setPlaceholderText('For example Top monitor');self.name.setMaxLength(40);form.addRow('Name',self.name)
        self.address=QLineEdit();self.address.setPlaceholderText('For example 192.168.1.50');self.address.setMaxLength(40);form.addRow('IP address',self.address)
        row=QHBoxLayout();self.add=QPushButton('Add a light by address');self.remove=QPushButton('Remove this light');row.addWidget(self.add);row.addWidget(self.remove);row.addStretch(1);form.addRow(row)
        self.light_note=self.note(FIND_HELP);form.addRow(self.light_note)

        self.show_form=form=self.card('What this light shows');self.shows=self.note();form.addRow(self.shows)
        self.linked=QCheckBox('Linked: follows the game with my other lights');form.addRow(self.linked)
        self.rest=QCheckBox('Show a color when no game is running');form.addRow(self.rest);self.rest_color=self.swatch('Color without a game');form.addRow('Color without a game',self.rest_color)
        self.effect=QComboBox()
        for key,words in effects.EFFECTS.items():self.effect.addItem(words,key)
        form.addRow('Shows',self.effect);self.color=self.swatch('Color');form.addRow('Color',self.color);self.color2=self.swatch('Second color');form.addRow('Second color',self.color2)
        self.speed=QSlider(Qt.Orientation.Horizontal);self.speed.setRange(1,100);self.speed.setAccessibleName('Speed');form.addRow('Speed',self.speed)
        self.warns=QComboBox();self.warns.addItem('Nothing','')
        for key,words in READINGS.items():self.warns.addItem(words,key)
        form.addRow('Warns about (yellow, then red)',self.warns)
        self.bar=QCheckBox('Show it as a level bar that drops');form.addRow(self.bar);self.bar_color=self.swatch('Bar color');form.addRow('Bar color',self.bar_color)
        self.yellow=QSpinBox();self.red=QSpinBox()
        for box,words in ((self.yellow,'Yellow below'),(self.red,'Red below')):box.setRange(1,100);box.setSuffix('%');box.setAccessibleName(words);form.addRow(words,box)

        form=self.card('What linked lights do');self.match=QCheckBox('Match the colors at the edges of my screen');form.addRow(self.match)
        self.games_only=QCheckBox('Only while a game fills the screen');form.addRow(self.games_only)
        self.missile=QCheckBox('Pulse red on a missile warning in Star Citizen');form.addRow(self.missile)
        self.steady=QCheckBox('Steady red instead of a pulse');form.addRow(self.steady)
        self.brightness=QSlider(Qt.Orientation.Horizontal);self.brightness.setRange(5,100);self.brightness.setAccessibleName('Brightness');form.addRow('Brightness, all lights',self.brightness)
        self.punch=QSlider(Qt.Orientation.Horizontal);self.punch.setRange(0,100);self.punch.setAccessibleName('Color punch');form.addRow('Color punch in games',self.punch)
        form.addRow(self.note('Left is close to the screen. Right is stronger colors, and dim scenes come out brighter.'))

        form=self.card('Where this light is');self.mounted=self.note();form.addRow(self.mounted);self.test=QPushButton('Test this light for 8 seconds');form.addRow(self.test)
        form.addRow(self.note('The test shows left red, top green, right blue and bottom white. A strip shows its left half red and its right half blue. '
                              'If a side is wrong, change the corner or the direction.'))
        self.screen=QComboBox();form.addRow('Follows this screen',self.screen)
        self.layout_=QComboBox()
        for key,words in colors.LAYOUTS.items():self.layout_.addItem(words,key)
        form.addRow('How the light runs',self.layout_)
        self.corner=QComboBox()
        for key in colors.CORNERS:self.corner.addItem(key.capitalize(),key)
        form.addRow('Starts at, seen from the front',self.corner)
        self.direction=QComboBox();form.addRow('Then goes',self.direction)
        self.segments=QSpinBox();self.segments.setRange(1,govee_lan.MOST);form.addRow('Sections',self.segments)
        self.streams=QCheckBox('Separate color per section');self.streams.setToolTip('Switch off for a light that only takes one color at a time.');form.addRow(self.streams)

        form=self.card('Star Citizen');self.secret=QLineEdit();self.secret.setEchoMode(QLineEdit.EchoMode.Password);self.secret.setMaxLength(128)
        self.secret.setPlaceholderText('Game Telemetry Passphrase');form.addRow('Passphrase',self.secret)
        row=QHBoxLayout();self.keep=QPushButton('Save passphrase');self.forget=QPushButton('Forget it');row.addWidget(self.keep);row.addWidget(self.forget);row.addStretch(1);form.addRow(row)
        self.game_note=self.note();form.addRow(self.game_note);form.addRow(self.note(GAME_HELP))

        form=self.card('PC lights');self.add_engine=QPushButton();self.open_engine=QPushButton('Open ClosedRGB for fan speeds, screen preview and log');form.addRow(self.add_engine);form.addRow(self.open_engine)
        self.engine_note=self.note();self.engine_note.hide();form.addRow(self.engine_note);self.pc_form=form;self.pc_colors=QCheckBox('Follow the colors of my game');form.addRow(self.pc_colors)
        self.pc_only_sc=QCheckBox('Only in Star Citizen, not in other games');form.addRow(self.pc_only_sc)
        self.pc_lights=QCheckBox('Pulse red on a missile warning in Star Citizen');form.addRow(self.pc_lights)
        self.pc_shields=QCheckBox('Show my ship shields on the RAM as a level bar');form.addRow(self.pc_shields)
        self.pc_turned=QCheckBox('Fill the RAM bar from the other end');form.addRow(self.pc_turned)
        self.pc_test=QPushButton('Test PC lights for 3 seconds');form.addRow(self.pc_test);self.bar_test=QPushButton('Test the RAM bar: drains in 6 seconds');form.addRow(self.bar_test);self.pc_note=self.note(PC_HELP);form.addRow(self.pc_note)
        self.lighting=pc_panel.Panel(self)

        form=self.card('Dreamview on this PC');self.autostart=QCheckBox('Start with Windows, in the tray');form.addRow(self.autostart);self.start_note=self.note();self.start_note.hide();form.addRow(self.start_note)
        self.close_to_tray=QCheckBox('Closing the window keeps Dreamview running next to the clock');form.addRow(self.close_to_tray)
        form.addRow(self.note('Dreamview also looks for a new version by itself when it opens and twice a day.'));self.column.addStretch(1)
        for widget in (*self.findChildren(QComboBox),self.segments,self.yellow,self.red,self.brightness,self.punch,self.speed):widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus);widget.installEventFilter(self.wheel)

    def swatch(self,name):
        """A button that shows a color and opens Windows' color picker."""
        b=QPushButton();b.clicked.connect(lambda _:self.pick_color(b,name));return b

    def paint(self,button,color):
        light=sum(effects.rgb(color))>380;button.setText(color);button.setStyleSheet(f'background:{color};color:{"#18181b" if light else "#ffffff"};')

    def pick_color(self,button,name):
        got=QColorDialog.getColor(QColor(button.text()),self,name)
        if got.isValid():self.paint(button,got.name());self.change()

    def fill(self):
        s=self.saved
        for screen in QGuiApplication.screens():
            g=screen.geometry();r=screen.devicePixelRatio();main=screen is QGuiApplication.primaryScreen()
            self.screen.addItem(f'{screen.name() or "Screen"} ({round(g.width()*r)} x {round(g.height()*r)}){", main" if main else ""}',screen.name())
        self.match.setChecked(s['match']);self.games_only.setChecked(s['games_only'])
        self.missile.setChecked(s['missile']);self.steady.setChecked(s['steady']);self.brightness.setValue(s['brightness']);self.punch.setValue(s['punch']);self.autostart.setChecked(s['autostart']);self.close_to_tray.setChecked(s['close_to_tray']);self.pc_lights.setChecked(s['pc_lights']);self.pc_colors.setChecked(s['pc_colors']);self.pc_only_sc.setChecked(s['pc_only_sc']);self.pc_shields.setChecked(s['pc_shields']);self.pc_turned.setChecked(s['pc_turned']);self.pc_settings();self.power.setChecked(s['on']);self.show_light()
        self.seek.clicked.connect(self.search);self.which.activated.connect(self.choose);self.add.clicked.connect(self.add_light);self.remove.clicked.connect(self.remove_light);self.test.clicked.connect(self.try_out);self.power.toggled.connect(lambda _:self.apply())
        for box in (self.match,self.games_only,self.missile,self.steady,self.streams,self.linked,self.rest,self.bar,self.pc_lights,self.pc_colors,self.pc_only_sc,self.pc_shields,self.pc_turned):box.toggled.connect(self.change)
        for box in (self.screen,self.layout_,self.corner,self.direction,self.effect,self.warns):box.currentIndexChanged.connect(self.change)
        self.yellow.valueChanged.connect(self.change);self.red.valueChanged.connect(self.change)
        self.segments.valueChanged.connect(self.change);self.brightness.valueChanged.connect(self.change);self.punch.valueChanged.connect(self.change);self.speed.valueChanged.connect(self.change);self.address.textEdited.connect(self.change);self.name.textEdited.connect(self.change)
        self.keep.clicked.connect(self.keep_secret);self.secret.editingFinished.connect(self.keep_secret);self.autostart.toggled.connect(self.start_with_windows);self.pc_test.clicked.connect(self.test_pc);self.bar_test.clicked.connect(self.test_bar);self.add_engine.clicked.connect(self.get_engine);self.open_engine.clicked.connect(self.show_engine);self.seek_update.clicked.connect(self.look_for_update);self.close_to_tray.toggled.connect(lambda _:self.save());self.offer.clicked.connect(self.update_now);self.forget.clicked.connect(self.forget_secret)

    # Choices -----------------------------------------------------------------------------------------------------
    def change(self,*_):self.enable();self.store();self.label();self.later.start()

    def title(self,i):
        x=self.lights[i];return x['name'] or (x['model'] or f'Light {i+1}')+(' at '+x['address'] if x['address'] else '')

    def label(self):
        """The names in the list, and which one the cards below are about."""
        names=[self.title(i) for i in range(len(self.lights))]
        if [self.which.itemText(i) for i in range(self.which.count())]!=names:self.which.clear();self.which.addItems(names)
        self.which.setCurrentIndex(self.index);self.which.setEnabled(len(names)>1);self.mounted.setText('These choices are for: '+names[self.index]);self.shows.setText(self.mounted.text())
        self.add.setEnabled(len(names)<settings.MANY);self.remove.setEnabled(len(names)>1 or bool(self.lights[0]['address']))

    def show_light(self):
        """Put the chosen light into the fields, without that counting as a change."""
        x=self.lights[self.index];primary=QGuiApplication.primaryScreen();fields=(self.screen,self.layout_,self.corner,self.direction,self.segments,self.streams,self.linked,self.rest,self.effect,self.speed,self.warns,self.yellow,self.red,self.bar)
        for w in fields:w.blockSignals(True)
        self.name.setText(x['name']);self.address.setText(x['address']);self.screen.setCurrentIndex(max(0,self.screen.findData(x['screen'] or (primary.name() if primary else ''))))
        self.layout_.setCurrentIndex(self.layout_.findData(x['layout']));self.corner.setCurrentIndex(self.corner.findData(x['corner']))
        self.ways();self.direction.setCurrentIndex(self.direction.findData(x['clockwise']));self.segments.setValue(x['segments']);self.streams.setChecked(x['streams'])
        self.linked.setChecked(x['linked']);self.effect.setCurrentIndex(self.effect.findData(x['effect']));self.speed.setValue(x['speed']);self.paint(self.color,x['color']);self.paint(self.color2,x['color2'])
        self.warns.setCurrentIndex(self.warns.findData(x['warns']));self.yellow.setValue(x['yellow']);self.red.setValue(x['red']);self.bar.setChecked(x['bar']);self.paint(self.bar_color,x['bar_color'])
        self.rest.setChecked(x['rest']);self.paint(self.rest_color,x['rest_color'])
        for w in fields:w.blockSignals(False)
        self.enable();self.label()

    def ways(self):
        """Words for the direction that fit the layout. Clockwise is left to right along the top and right to left along the bottom."""
        words={'top':('Left to right','Right to left'),'bottom':('Right to left','Left to right')}.get(self.layout_.currentData(),('Clockwise','Counterclockwise'))
        if [self.direction.itemText(i) for i in range(self.direction.count())]==list(words):return
        kept=self.direction.currentData();held=self.direction.blockSignals(True);self.direction.clear()
        for word,way in zip(words,(True,False)):self.direction.addItem(word,way)
        self.direction.setCurrentIndex(1 if kept is False else 0);self.direction.blockSignals(held)

    def store(self):
        """Take the fields over into the chosen light."""
        self.lights[self.index]=dict(self.lights[self.index],name=self.name.text().strip(),address=govee_lan.private(self.address.text()),segments=self.segments.value(),
            layout=self.layout_.currentData(),corner=self.corner.currentData(),clockwise=self.direction.currentData(),screen=self.screen.currentData() or '',streams=self.streams.isChecked(),
            linked=self.linked.isChecked(),effect=self.effect.currentData(),color=self.color.text(),color2=self.color2.text(),speed=self.speed.value(),
            rest=self.rest.isChecked(),rest_color=self.rest_color.text(),
            warns=self.warns.currentData(),yellow=self.yellow.value(),red=self.red.value(),
            bar=self.bar.isChecked(),bar_color=self.bar_color.text())

    def choose(self,i):self.index=i;self.show_light();self.tick()

    def add_light(self):self.lights.append(dict(settings.LIGHT));self.choose(len(self.lights)-1);self.address.setFocus()

    def remove_light(self):
        del self.lights[self.index]
        if not self.lights:self.lights.append(dict(settings.LIGHT))
        self.index=min(self.index,len(self.lights)-1);self.show_light();self.apply()

    def enable(self):
        self.ways();around=self.layout_.currentData()=='around';bars=self.layout_.currentData()=='bars'
        self.games_only.setEnabled(self.match.isChecked());self.steady.setEnabled(self.missile.isChecked())
        self.pc_colors.setEnabled(self.match.isChecked());self.pc_only_sc.setEnabled(self.match.isChecked() and self.pc_colors.isChecked());self.pc_lights.setEnabled(self.missile.isChecked())
        self.corner.setEnabled(around or bars);self.direction.setEnabled(not bars)
        own=not self.linked.isChecked();effect=self.effect.currentData();self.screen.setEnabled(not own)
        for row,wanted in ((self.rest,not own),(self.rest_color,not own and self.rest.isChecked()),(self.effect,own),(self.color,own and effect!='rainbow'),(self.color2,own and effect in effects.TWO),(self.speed,own and effect!='static'),
                           (self.yellow,bool(self.warns.currentData())),(self.red,bool(self.warns.currentData())),
                           (self.bar,bool(self.warns.currentData())),(self.bar_color,bool(self.warns.currentData()) and self.bar.isChecked())):
            self.show_form.setRowVisible(row,wanted)

    def choices(self):
        return dict(on=self.power.isChecked(),match=self.match.isChecked(),missile=self.missile.isChecked(),games_only=self.games_only.isChecked(),
                    steady=self.steady.isChecked(),brightness=self.brightness.value(),punch=self.punch.value(),autostart=self.autostart.isChecked(),close_to_tray=self.close_to_tray.isChecked(),pc_lights=self.pc_lights.isChecked(),pc_colors=self.pc_colors.isChecked(),pc_only_sc=self.pc_only_sc.isChecked(),pc_shields=self.pc_shields.isChecked(),pc_turned=self.pc_turned.isChecked(),lights=[dict(x) for x in self.lights if x['address']])

    def configs(self):
        """One Config per light; an address typed twice counts once."""
        s=self.saved;screens=QGuiApplication.screens();out={}
        for x in s['lights']:
            chosen=next((q for q in screens if q.name()==x['screen']),QGuiApplication.primaryScreen())
            at=chosen.geometry().topLeft()          # Qt leaves the corner of a scaled screen in Windows' own coordinates
            out.setdefault(x['address'],Config(x['address'],x['segments'],x['layout'],x['corner'],x['clockwise'],(at.x(),at.y()),s['match'],s['missile'],
                                               s['games_only'],x['streams'],s['brightness'],s['steady'],
                                               '' if x['linked'] else x['effect'],effects.rgb(x['color']),effects.rgb(x['color2']),x['speed'],effects.rgb(x['rest_color']) if x['rest'] else None,
                                               x['warns'],x['yellow'],x['red'],x['bar'],effects.rgb(x['bar_color']),s['punch']))
        return list(out.values())

    def save(self):
        self.store();self.saved=self.choices()
        try:settings.save(self.data,self.saved)
        except OSError as exc:self.light_note.setText('Could not save your choices ('+type(exc).__name__+').')
        self.pc_settings()

    def pc_settings(self):
        s=self.saved;sync=self.sync
        if sync is not None:
            sync.pc,sync.pc_warning,sync.pc_colors=self.pc,s['missile'] and s['pc_lights'],s['match'] and s['pc_colors']
            sync.pc_shields,sync.pc_turned,sync.pc_only_sc=s['pc_shields'],s['pc_turned'],s['pc_only_sc']

    def test_pc(self):self.pc.test(self.brightness.value(),self.steady.isChecked())

    def test_bar(self):
        color=colors.finished([effects.rgb(settings.LIGHT['bar_color'])],self.brightness.value())[0];self.pc.test_bar(color,self.pc_turned.isChecked())

    def apply(self):
        """Save the choices and run with them."""
        self.later.stop();self.save()
        if not self.saved['on'] or not self.saved['lights']:self.halt()
        else:
            configs=self.configs()
            if self.sync is None or self.sync.configs!=configs or self.sync.ended():
                if self.sync is not None:self.sync.stop()
                try:self.sync=self.make_sync(configs);self.pc_settings();self.sync.start()
                except (OSError,ValueError) as exc:self.sync=None;self.light_note.setText('Could not start ('+type(exc).__name__+').')
            self.listen()
        self.tick()

    def listen(self):
        """Connect to the game when something there is wanted (the missile switch, or a light that warns) and a passphrase is saved."""
        s=self.saved
        if not s['on'] or not (s['missile'] or s['pc_shields'] or any(x['warns'] for x in s['lights'])):return self.hush()
        if self.watch is None:
            secret=passphrase_store.load(self.data)
            if valid_passphrase(secret):self.watch=self.make_watch(secret,self.warned,ship=self.shipped);self.watch.start()

    def warned(self):
        """From the telemetry thread."""
        sync=self.sync
        if sync is not None:sync.warn()

    def shipped(self,readings):
        """From the telemetry thread, with every frame."""
        sync=self.sync
        if sync is not None:sync.ship(readings)

    def hush(self):
        if self.watch is not None:self.watch.stop();self.watch=None

    def halt(self):
        self.hush()
        if self.sync is not None:self.sync.stop();self.sync=None

    def try_out(self):
        if not self.power.isChecked():self.power.setChecked(True)
        else:self.apply()
        if self.sync is not None:self.sync.test(self.lights[self.index]['address'])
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
        self.searching=False;self.seek.setEnabled(True);self.seek.setText('Find my lights')
        if problem:self.light_note.setText('Could not search ('+problem+'). Close Govee Desktop, SignalRGB or another light program and try again, or type the address.');return
        if not rows:self.light_note.setText('No light answered. '+FIND_HELP);return
        self.store();new=[]
        def same(x,address,device):return x['device']==device if x['device'] and device else x['address']==address
        for address,model,device in rows:
            known=next((x for x in self.lights if same(x,address,device)),None)
            if known is None:
                if sum(bool(x['address']) for x in self.lights)+len(new)>=settings.MANY:break
                known=dict(settings.LIGHT,segments=govee_lan.SEGMENTS.get(model,10),layout='bars' if model in govee_lan.BARS else 'around');new.append(known)
            known.update(address=address,model=model,device=device)         # the router may have given it another address
        chosen=self.lights[self.index];self.lights=[x for x in self.lights if x['address'] or x['name']]+new
        self.index=next((i for i,x in enumerate(self.lights) if x is chosen),min(len(self.lights)-len(new),len(self.lights)-1));self.show_light();self.apply()
        count=len(rows);self.light_note.setText('Found. Press Test to see it light up.' if count==1 else
            f'Found {count} lights. Choose one under Light and press Test to see which it is, then set its name, screen and layout. Repeat for the others.')

    # The PC engine ------------------------------------------------------------------------------------------------
    def say_engine(self,words):self.engine_note.setText(words);self.engine_note.show()

    def get_engine(self):
        if self.fetching:return
        self.fetching=True;self.add_engine.setEnabled(False);self.say_engine('Getting it ready...')
        def work():return self.engine.fetch(self.data,stopped=lambda:self.closing)
        self.updates.later(work,self.answers.engine.emit)

    def engine_ready(self,path,problem):
        self.fetching=False;self.add_engine.setEnabled(True)
        if self.closing:return
        if not problem:
            try:self.engine.start(path)
            except updates.UpdateError as exc:problem=str(exc)
        self.say_engine(problem or 'A black window says what will be installed. Press a key there, then approve Windows\' question. '
                        'Afterwards, choose a look under PC lighting and press Apply to my PC.')

    def show_engine(self):
        folder=self.engine.installed()
        try:
            if folder is not None:self.engine.start(folder/self.engine.WINDOW)
        except updates.UpdateError as exc:self.say_engine(str(exc))

    # Updates -----------------------------------------------------------------------------------------------------
    def start_with_windows(self,on):
        self.save();problem=''
        if updates.packaged():
            try:startup.switch(on)
            except OSError as exc:problem='Windows did not accept that ('+type(exc).__name__+').'
        self.start_note.setText(problem);self.start_note.setVisible(bool(problem))

    def settle_startup(self):
        """When Dreamview opens: follow a switch-off in Task Manager, otherwise make Windows match the saved choice."""
        if self.autostart.isChecked() and startup.blocked():self.autostart.setChecked(False)
        else:self.start_with_windows(self.autostart.isChecked())

    def look_for_update(self):
        if self.updating:return
        self.seek_update.setEnabled(False);self.update_note.setText('Looking...');self.update_note.show();self.updates.later(self.updates.look,self.answers.looked.emit)

    def looked(self,update,problem):
        if update and update!=self.update_ready and self.tray is not None and not self.isVisible():
            self.tray.showMessage(f'Dreamview {update.version} is ready','Click here, then press Update.',self.tray.icon())
        self.seek_update.setEnabled(True);self.update_ready=update;self.update_note.show()
        self.update_note.setText(problem or (f'Version {update.version} is ready.' if update else 'Version '+VERSION+' is the newest.'))
        self.offer.setVisible(update is not None)
        if update:self.offer.setText(f'Update to {update.version}')

    def update_now(self):
        if self.updating or self.update_ready is None:return
        self.updating=True;self.offer.setEnabled(False);self.seek_update.setEnabled(False);self.offer.setText('Updating. Dreamview closes and opens again by itself.');update=self.update_ready
        def work():return self.updates.download(update,self.data,self.answers.share.emit,stopped=lambda:self.closing)
        self.updates.later(work,self.answers.fetched.emit)

    def fetched(self,path,problem):
        if self.closing:return
        if not problem:
            try:self.updates.install(path)
            except updates.UpdateError as exc:problem=str(exc)
        if not problem:self.quit();return
        self.updating=False;self.offer.setEnabled(True);self.looked(self.update_ready,problem)

    # The passphrase ----------------------------------------------------------------------------------------------
    def keep_secret(self):
        """On Enter, on leaving the field, on the button and on closing the window, so that a pasted passphrase is never lost."""
        secret=self.secret.text().strip();self.secret.clear()
        if not secret:return
        if not valid_passphrase(secret):self.game_note.setText('That is not a passphrase the game would make.');return
        try:passphrase_store.save(self.data,secret)
        except OSError as exc:self.game_note.setText('Could not store it ('+type(exc).__name__+').');return
        self.hush();self.listen();self.tick()

    def forget_secret(self):
        self.hush()
        try:passphrase_store.forget(self.data)
        except OSError as exc:self.game_note.setText('Could not remove it ('+type(exc).__name__+').');return
        self.tick()

    # The tray ----------------------------------------------------------------------------------------------------
    def use_tray(self):
        """An icon next to the clock. Minimizing hides the window there, and so does closing it unless that is switched off."""
        self.tray=QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else icon(),self);self.tray.setToolTip('Dreamview');self.menu=menu=QMenu()
        menu.addAction('Open Dreamview',self.bring_back);lights=menu.addAction('Lights on');lights.setCheckable(True);lights.setChecked(self.power.isChecked())
        lights.toggled.connect(self.power.setChecked);self.power.toggled.connect(lights.setChecked);menu.addSeparator();menu.addAction('Quit',self.quit)
        self.tray.setContextMenu(menu);self.tray.activated.connect(lambda why:self.bring_back() if why in (QSystemTrayIcon.ActivationReason.Trigger,QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.messageClicked.connect(self.bring_back);self.tray.show()

    def bring_back(self):
        self.setWindowState(self.windowState()&~Qt.WindowState.WindowMinimized);self.show();self.raise_();self.activateWindow()

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==event.Type.WindowStateChange and self.isMinimized() and getattr(self,'tray',None) is not None and self.tray.isVisible():QTimer.singleShot(0,self.to_tray)

    def to_tray(self):
        if self.isMinimized():self.hide()

    # What it says ------------------------------------------------------------------------------------------------
    def sending(self,i,lamps):
        """(words, colors) for one light: what goes to it now and where that comes from."""
        x=self.lights[i];name=self.title(i)
        if not self.power.isChecked():return name+': nothing, Dreamview is off.',None
        if not x['address']:return name+': nothing, it has no IP address.',None
        first=next(j for j,y in enumerate(self.lights) if y['address']==x['address'])
        if first!=i:return f'{name}: nothing of its own. It has the same IP address as {self.title(first)}, so only that one is used. Press Find my lights.',None
        lamp=next((q for q in lamps if q.config.address==x['address']),None)
        if lamp is None or lamp.out is None:return name+': nothing right now. '+(lamp.status if lamp else ''),None
        out=list(lamp.out);layout=lamp.config.layout
        if lamp.source=='screen':
            j=self.screen.findData(x['screen']);screen=self.screen.itemText(j if j>=0 else 0)
            came=f'from {EDGES[layout]} of {screen}'
        else:came={'rest':'the color for when no game is running','own':'its own color, not the screen','test':'the test colors','missile':'the missile warning','gauge':'a reading from your ship'}[lamp.source]
        if len(out)==1:order='one color for the whole light'
        elif layout in colors.STRIPS:
            order='left to right as it should look'
            if lamp.config.clockwise!=(layout=='top'):out.reverse()          # its first section is at the right
        else:order="in the light's own order"
        at=f' at {x["address"]}' if x['name'] else ''
        return f'{name}{at}: {came}; {order}.',out

    def show_sent(self,lamps):
        for i,(words,strip) in enumerate(self.sends):
            used=i<len(self.lights);self.send_form.setRowVisible(words,used);self.send_form.setRowVisible(strip,used)
            if used:
                text,out=self.sending(i,lamps);words.setText(text);strip.show_colors(out)

    def tick(self):
        on=self.power.isChecked();self.power.setText('Turn off' if on else 'Turn on');lamps=self.sync.lamps if self.sync is not None else []
        names={x['address']:self.title(i) for i,x in reversed(list(enumerate(self.lights)))}
        said=[x.status if len(lamps)==1 else names.get(x.config.address,x.config.address)+': '+x.status for x in lamps]
        self.status.setText('Off.' if not on else '\n'.join(said) or 'Find your light first, or type its address.')
        lamp=next((x for x in lamps if x.config.address==self.lights[self.index]['address']),None)
        if self.doorbell is not None and self.doorbell.rang():self.bring_back()
        if self.isVisible() and not self.isMinimized():self.preview.show_colors(lamp.route if lamp else (),lamp.shown if lamp and lamp.on else None);self.show_sent(lamps)
        self.pc.step()
        installed=self.engine.installed() is not None;listening=self.pc.listening()
        self.add_engine.setText('Update the PC engine' if installed else 'Add PC lights');self.pc_form.setRowVisible(self.open_engine,installed);self.lighting.update(installed)
        heard='The PC engine is listening.' if listening else ('The PC engine is not listening: press Update the PC engine, or restart the PC.' if installed else 'The PC engine is not installed.')
        self.pc_note.setText((self.pc.problem or heard)+' '+PC_HELP)
        has=passphrase_store.store_path(self.data).is_file();self.forget.setEnabled(has)
        now=self.watch.readings if self.watch is not None else {}
        seen=' '+', '.join(f'{READINGS[k]} {round(v*100)}%' for k,v in now.items())+'.' if now else ''
        self.game_note.setText('Passphrase saved. '+self.watch.status+seen if self.watch is not None else 'Passphrase saved. Connects when the lights are on.' if has else 'No passphrase saved, so no missile warning or ship warnings.')

    def quit(self):
        """End Dreamview, whatever closing the window is set to do."""
        self.quitting=True;self.close()

    def closeEvent(self,event):
        if self.later.isActive():self.save()          # a change made just before closing
        if not self.quitting and self.close_to_tray.isChecked() and self.tray is not None and self.tray.isVisible():
            event.ignore();self.keep_secret();self.hide()
            if not self.told:self.told=True;self.tray.showMessage('Dreamview is still running','Right-click its icon next to the clock to quit.',self.tray.icon())
            return
        self.closing=True;self.keep_secret();self.timer.stop();self.later.stop();self.halt();self.pc.close();super().closeEvent(event)
        if self.tray is not None:self.tray.hide()
        self.closed.emit()


def icon():return QIcon(str(Path(__file__).with_name('icon.ico')))


def mark_running():
    """A name the installer looks for, so that it never replaces the program while it is open (installer/dreamview.iss)."""
    if os.name!='nt':return None
    import ctypes
    make=ctypes.WinDLL('kernel32').CreateMutexW;make.argtypes=[ctypes.c_void_p,ctypes.c_int32,ctypes.c_wchar_p];make.restype=ctypes.c_void_p
    return make(None,0,'Dreamview-running')


def main(smoke=False,minimized=False):
    app=QApplication([]);app.setApplicationName('Dreamview');app.setWindowIcon(icon());data=settings.folder();data.mkdir(parents=True,exist_ok=True)
    running=mark_running()  # noqa: F841  held until the program ends
    bell=startup.Doorbell();lock=QLockFile(str(data/'running.lock'));lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        if minimized or bell.ring():return 0
        QMessageBox.information(None,'Dreamview','Dreamview is already open.');return 1
    window=Window(data);window.doorbell=bell;window.closed.connect(lambda:app.exit(0));tray=QSystemTrayIcon.isSystemTrayAvailable()
    if tray:
        window.use_tray();app.setQuitOnLastWindowClosed(False)          # closed, above, ends the program
        app.commitDataRequest.connect(lambda _:setattr(window,'quitting',True))          # signing out or shutting down must not be held up
    if not minimized:window.show()
    elif not tray:window.showMinimized()          # with a tray the window stays hidden until it is asked for
    if smoke:
        if app.windowIcon().isNull():return 3
        QTimer.singleShot(int(os.environ.get('DREAMVIEW_SMOKE_MS') or 1500),window.quit)
    else:
        updates.tidy(data)
        if updates.packaged():
            window.settle_startup();QTimer.singleShot(60000 if minimized else 0,window.look_for_update)         # the network is not up yet just after Windows starts
            again=QTimer(window);again.timeout.connect(window.look_for_update);again.start(12*3600*1000)
    return app.exec()
