"""The cards for the PC's own lighting. What is written to disk is pc_lighting.py's job."""
from dataclasses import replace

from PySide6.QtCore import QObject,Qt
from PySide6.QtGui import QColor,QImage,QPixmap
from PySide6.QtWidgets import QCheckBox,QColorDialog,QComboBox,QGridLayout,QHBoxLayout,QLabel,QMessageBox,QPlainTextEdit,QPushButton,QSlider,QWidget

from . import pc_lighting as lighting
from . import pc_status

ALL=''
USES_COLOR=('Static','Breathing','Starlight','Raindrops','Wave')
MOVES=('Color Cycle','Wave','Spectrum','Color Fade','Spin','Glitch')          # these can run backwards
HELP=('Apply shows this on your PC and keeps it as the lighting it starts with. Whatever was saved before your first change here is kept as the profile '
      '"Before Dreamview". A game or a warning takes over for as long as it lasts.')


def hexed(color):return '#'+lighting.hexed(color)


class Panel(QObject):
    def __init__(self,window):
        super().__init__(window);self.window=window;self.store=lighting.Store();self.seen=None;self.palette=[];self.shown=False;self.status=pc_status.Reader();self.ticks=0
        form=self.form=window.card('PC lighting');self.which=QComboBox();form.addRow('Device',self.which)
        self.effect=QComboBox()
        for name in lighting.EFFECTS:self.effect.addItem(name,name)
        form.addRow('Effect',self.effect)
        self.color=self.swatch();form.addRow('Color',self.color)
        self.picks=QWidget();row=QHBoxLayout(self.picks);row.setContentsMargins(0,0,0,0);self.quick={}
        for name,color in lighting.PICKS.items():
            b=self.quick[name]=QPushButton(name);b.clicked.connect(lambda _,c=color:self.pick(c));row.addWidget(b)
        off=self.quick['Off']=QPushButton('Off');off.clicked.connect(lambda _:self.pick(None));row.addWidget(off);row.addStretch(1);form.addRow('Quick picks',self.picks)
        self.colors=QWidget();grid=QGridLayout(self.colors);grid.setContentsMargins(0,0,0,0);self.swatches=[]
        for i in range(lighting.MOST_COLORS):
            b=self.swatch(i);self.swatches.append(b);grid.addWidget(b,i//4,i%4)
        form.addRow('Colors in the effect',self.colors)
        self.count=QWidget();row=QHBoxLayout(self.count);row.setContentsMargins(0,0,0,0);self.more=QPushButton('Add a color');self.fewer=QPushButton('Remove the last color')
        row.addWidget(self.more);row.addWidget(self.fewer);row.addStretch(1);form.addRow(self.count)
        self.speed=self.slider(1,50,'Effect speed');form.addRow('Speed',self.speed)
        self.bright=self.slider(0,100,'Effect brightness');form.addRow('Brightness',self.bright)
        self.saturation=self.slider(0,100,'Saturation');form.addRow('Saturation',self.saturation)
        self.hue=self.slider(0,100,'Hue shift');form.addRow('Hue shift',self.hue)
        self.reverse=QCheckBox('Run the effect backwards');form.addRow(self.reverse)
        self.apply_=QPushButton('Apply to my PC');self.apply_.setObjectName('main');form.addRow(self.apply_)
        self.preset=self.named();form.addRow('Effect preset',self.preset);row=QHBoxLayout();self.save_effect,self.load_effect=QPushButton('Save effect'),QPushButton('Load effect')
        row.addWidget(self.save_effect);row.addWidget(self.load_effect);row.addStretch(1);form.addRow(row)
        self.note=window.note();self.note.hide();form.addRow(self.note);form.addRow(window.note(HELP))

        form=self.cooler=window.card('Cooler screen');self.screen=QComboBox()
        for key,words in lighting.SCREENS.items():self.screen.addItem(words,key)
        form.addRow('Shows',self.screen);self.picture=QLabel();self.picture.setFixedSize(pc_status.WIDTH,pc_status.HEIGHT);self.picture.setAccessibleName('The live cooler screen');form.addRow(self.picture)
        self.picture_note=window.note('The picture of the live screen appears here.');form.addRow(self.picture_note);form.addRow(window.note('Choose "Left to other programs" if something like AIDA64 draws on the screen.'))

        form=self.sensors=window.card('Temperatures and fans');self.readings=window.note();form.addRow(self.readings)

        form=self.keeping=window.card('PC lighting profiles');self.profile=self.named();form.addRow('Profile',self.profile)
        self.save_,self.load,self.backup,self.restore,self.reconnect=(QPushButton(t) for t in ('Save profile','Load profile','Back up PC settings','Restore backup','Reconnect devices'))
        for buttons in ((self.save_,self.load),(self.backup,self.restore,self.reconnect)):
            row=QHBoxLayout()
            for b in buttons:row.addWidget(b)
            row.addStretch(1);form.addRow(row)
        self.kept=window.note();self.kept.hide();form.addRow(self.kept)
        self.log_=QPushButton("Show the PC engine's log");self.log_.setCheckable(True);row=QHBoxLayout();row.addWidget(self.log_);row.addStretch(1);form.addRow(row)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap);self.log.setMinimumHeight(220);self.log.hide();form.addRow(self.log)

        self.which.activated.connect(lambda _:self.show_look());self.effect.activated.connect(lambda _:self.choose_effect());self.more.clicked.connect(lambda _:self.resize(1))
        self.fewer.clicked.connect(lambda _:self.resize(-1));self.apply_.clicked.connect(lambda _:self.apply());self.screen.activated.connect(lambda _:self.set_screen())
        self.save_.clicked.connect(lambda _:self.save_profile());self.load.clicked.connect(lambda _:self.load_profile());self.backup.clicked.connect(lambda _:self.back_up())
        self.restore.clicked.connect(lambda _:self.restore_backup());self.reconnect.clicked.connect(lambda _:self.ask_reconnect())
        self.save_effect.clicked.connect(lambda _:self.save_preset());self.load_effect.clicked.connect(lambda _:self.load_preset());self.log_.toggled.connect(self.show_log)
        for w in (self.speed,self.bright,self.saturation,self.hue):w.setFocusPolicy(Qt.FocusPolicy.StrongFocus);w.installEventFilter(window.wheel)
        self.visible(False)

    def named(self):
        """A list of saved names that also takes a new one."""
        box=QComboBox();box.setEditable(True);box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert);box.lineEdit().setPlaceholderText('Type a name');box.lineEdit().setMaxLength(64);return box

    def slider(self,low,high,name):
        s=QSlider(Qt.Orientation.Horizontal);s.setRange(low,high);s.setAccessibleName(name);return s

    def swatch(self,i=None):
        b=QPushButton();b.clicked.connect(lambda _:self.choose_color(b,i));return b

    def choose_color(self,button,i):
        got=QColorDialog.getColor(QColor(button.text()),self.window,'Color')
        if not got.isValid():return
        self.window.paint(button,got.name())
        if i is not None:self.palette[i]=(got.red(),got.green(),got.blue())

    # Showing ------------------------------------------------------------------------------------------------------
    def visible(self,yes):
        self.shown=yes
        for form in (self.form,self.cooler,self.sensors,self.keeping):form.parentWidget().setVisible(yes)

    def update(self,installed):
        """Every tick: show the cards with the engine there, and read again what another program has saved."""
        if installed!=self.shown:
            self.visible(installed);self.seen=None
        if installed and self.store.changed()!=self.seen:self.refresh()
        looking=installed and self.window.isVisible() and not self.window.isMinimized();self.status.look(looking)
        if looking and self.ticks%8==0:self.show_readings(self.status.read())          # about twice a second
        self.ticks+=1

    def show_readings(self,got):
        values,frame=got or ({},None)
        self.readings.setText(pc_status.words(values) or ('Nothing from the PC engine yet. If this stays, press Update the PC engine.'))
        if frame:self.picture.setPixmap(QPixmap.fromImage(QImage(frame,pc_status.WIDTH,pc_status.HEIGHT,pc_status.WIDTH*3,QImage.Format.Format_RGB888)))
        self.picture.setVisible(bool(frame));self.picture_note.setVisible(not frame)

    def show_log(self,yes):
        self.log.setVisible(yes);self.log_.setText(("Hide" if yes else "Show")+" the PC engine's log")
        if yes:
            self.log.setPlainText(self.store.log() or 'The PC engine has not written a log yet.')
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def refresh(self):
        self.seen=self.store.changed();kept=self.which.currentData() or ALL;devices=self.store.devices();self.which.clear();self.which.addItem('All devices',ALL)
        for d in devices:self.which.addItem(lighting.DEVICES.get(d,d),d)
        self.which.setCurrentIndex(max(0,self.which.findData(kept)));self.screen.setCurrentIndex(self.screen.findData(self.store.screen()));self.names();self.show_look()

    def names(self):
        for box,saved in ((self.profile,self.store.profiles()),(self.preset,self.store.presets())):
            typed=box.currentText();box.clear();box.addItems(saved);box.setEditText(typed)

    def show_look(self):
        saved=self.store.saved();device=self.which.currentData()
        x=saved.get(device) if device else next((v for k,v in saved.items() if k!=lighting.SCREEN_DEVICE),None)
        self.fields(x or lighting.look('Static'))

    def fields(self,x):
        self.effect.setCurrentIndex(self.effect.findData(x.effect));self.window.paint(self.color,hexed(x.color));self.palette=list(x.palette or lighting.EFFECTS[x.effect][2])[:lighting.MOST_COLORS]
        self.speed.setValue(max(1,min(50,round(x.speed*10))));self.bright.setValue(round(x.brightness*100));self.saturation.setValue(round(x.saturation*100));self.hue.setValue(round(x.hue*100))
        self.reverse.setChecked(x.reverse);self.enable()

    def enable(self):
        effect=self.effect.currentData();palette=bool(lighting.EFFECTS[effect][2]);lit=effect!='Off'
        for row,wanted in ((self.color,effect in USES_COLOR),(self.colors,palette),(self.count,palette),(self.speed,lit and effect!='Static'),(self.bright,lit),
                           (self.saturation,lit),(self.hue,lit),(self.reverse,effect in MOVES)):self.form.setRowVisible(row,wanted)
        for i,b in enumerate(self.swatches):
            b.setVisible(i<len(self.palette))
            if i<len(self.palette):self.window.paint(b,hexed(self.palette[i]))
        self.more.setEnabled(len(self.palette)<lighting.MOST_COLORS);self.fewer.setEnabled(len(self.palette)>2)

    def choose_effect(self):self.fields(lighting.look(self.effect.currentData()))

    def resize(self,by):
        if by>0:self.palette.append((255,255,255))
        else:self.palette.pop()
        self.enable()

    # Doing --------------------------------------------------------------------------------------------------------
    def chosen(self):
        effect=self.effect.currentData()
        if effect=='Off':return lighting.look('Off')
        color=QColor(self.color.text())
        return replace(lighting.look(effect),color=(color.red(),color.green(),color.blue()),speed=self.speed.value()/10,brightness=self.bright.value()/100,
                       saturation=self.saturation.value()/100,hue=self.hue.value()/100,reverse=self.reverse.isChecked() and effect in MOVES,
                       palette=tuple(self.palette) if lighting.EFFECTS[effect][2] else ())

    def pick(self,color):
        """A quick pick acts at once: that color, steady, on the chosen device."""
        self.fields(lighting.look('Off') if color is None else replace(lighting.look('Static'),color=color));self.apply()

    def tried(self,label,action,done):
        try:out=action()
        except ValueError:words='Use a name of letters, digits, spaces, - _ or . that is saved or has something to save.'
        except OSError as exc:words='Could not do that ('+type(exc).__name__+').'
        else:words=done(out)
        label.setText(words);label.show()

    def heard(self,words):
        return words+('' if self.window.pc.listening() else ' The PC engine is not listening, so the lights change when it next starts.')

    def apply(self):
        device=self.which.currentData()
        self.tried(self.note,lambda:self.store.apply([device] if device else self.store.devices(),self.chosen()),lambda _:self.heard('Applied and saved.'))
        self.seen=self.store.changed();self.names()

    def set_screen(self):self.tried(self.kept,lambda:self.store.set_screen(self.screen.currentData()),lambda _:self.heard('Cooler screen saved.'))

    def save_profile(self):
        name=self.profile.currentText().strip()
        self.tried(self.kept,lambda:self.store.save_profile(name),lambda _:'Saved profile '+name+'.');self.names()

    def load_profile(self):
        name=self.profile.currentText().strip()
        self.tried(self.kept,lambda:self.store.load_profile(name),lambda _:self.heard('Loaded profile '+name+'.'));self.refresh()

    def save_preset(self):
        name=self.preset.currentText().strip()
        self.tried(self.note,lambda:self.store.save_preset(name,self.chosen()),lambda _:'Saved effect '+name+'.');self.names()

    def load_preset(self):
        name=self.preset.currentText().strip()
        def load():self.fields(self.store.load_preset(name))
        self.tried(self.note,load,lambda _:'Loaded '+name+'. Press Apply to my PC to use it.')

    def back_up(self):self.tried(self.kept,self.store.back_up,lambda n:'Backed up.' if n else 'Nothing is saved yet, so nothing to back up.')

    def sure(self):
        ask=QMessageBox.question(self.window,'Dreamview','Replace your PC lighting settings with the backup?')
        return ask==QMessageBox.StandardButton.Yes

    def restore_backup(self):
        if not self.sure():return
        self.tried(self.kept,self.store.restore,lambda n:self.heard('Restored.') if n else 'There is no backup yet.');self.refresh()

    def ask_reconnect(self):self.tried(self.kept,self.store.reconnect,lambda _:self.heard('Asked the PC engine to reconnect its devices.'))
