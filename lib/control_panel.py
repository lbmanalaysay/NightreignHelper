"""The main window: armament controls and the (expandable) map overlay controls, in a modern dark style."""

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QFileDialog, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from lib.controller import describe_hotkey, pad_hotkey_text
from lib.keys import to_hotkey
from os import path

from lib.constants import LANGUAGE_NAMES
from lib.labels import CATEGORY_COLORS, CATEGORY_NAMES, LEVELS, NIGHTLORD_BOSS, nightlord_label
from lib.pattern_picker import load_icon
from lib.map_feature import ACTIONS
from lib.map_tracker import PERFORMANCE_PRESETS
from lib.updater import Updater, restart
from lib.ui_widgets import shrinkable, make_frameless, NoScrollFontComboBox, NoScrollSpinBox, ACCENT, STYLE, NoScrollComboBox, Section, SliderRow, ToggleRow, muted

# In the order the player unlocks them: the base map, then the Shifting Earth events by the number of Nightlords that must be beaten (1, 3, 5, 7)
MAP_ORDER = ("default", "crater", "mountaintop", "rotted_woods", "noklateo", "great_hollow")
MAP_NAMES = {"default": "Default", "mountaintop": "Mountaintop", "crater": "Crater", "rotted_woods": "Rotted Woods", "noklateo": "Noklateo", "great_hollow": "Great Hollow"}
LEVEL_NAMES = {"full": "Full names", "short": "Short", "tiny": "Tiny"}
PRESET_NAMES = {"low": "Low  (lightest)", "balanced": "Balanced", "full": "Full  (most responsive)"}


class BindButton(QPushButton):
    """Shows a hotkey; click it and press a key (or controller buttons) to change it. Esc cancels, right-click clears."""

    def __init__(self, feature, action: str, pad: bool):
        super().__init__()
        self.feature, self.action, self.pad = feature, action, pad
        self.capturing = False
        self.setStyleSheet("padding: 6px 4px; font-size: 12px;")
        self.best: set[str] = set()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_pad)
        self.clicked.connect(self.start)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _p: self.feature.set_binding(self.action, "", self.pad))
        self.refresh()

    def refresh(self) -> None:
        if not self.capturing:
            text = self.feature.settings["pad_hotkeys" if self.pad else "hotkeys"].get(self.action, "")
            self.setText(describe_hotkey(text) if text else ("Set button" if self.pad else "Set key"))

    def start(self) -> None:
        self.capturing = True
        self.best = set()
        self.setText("Press buttons…" if self.pad else "Press a key…")
        self.setFocus()
        if self.pad:
            self.timer.start(30)

    def stop(self) -> None:
        self.capturing = False
        self.timer.stop()
        self.refresh()

    def _poll_pad(self) -> None:
        controller = self.feature.controller
        pressed = set(controller.pressed) if controller else set()
        if pressed:
            if len(pressed) >= len(self.best):
                self.best = pressed
        elif self.best:
            self.feature.set_binding(self.action, pad_hotkey_text(self.best), True)
            self.stop()

    def keyPressEvent(self, event):
        if not self.capturing:
            return super().keyPressEvent(event)
        if event.key() == Qt.Key.Key_Escape:
            return self.stop()
        if self.pad:
            return
        from PySide6.QtGui import QKeySequence

        mods = event.modifiers()
        text = to_hotkey(
            QKeySequence(event.key()).toString(),
            bool(mods & Qt.KeyboardModifier.ControlModifier),
            bool(mods & Qt.KeyboardModifier.AltModifier),
            bool(mods & Qt.KeyboardModifier.ShiftModifier),
            event.text(),
        )
        if text:
            self.feature.set_binding(self.action, text, False)
            self.stop()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self.capturing:
            self.stop()


class ControlPanel(QWidget):
    def __init__(self, host, feature):
        """host: the program's own functions (see main.py: PanelHost); feature: MapFeature."""
        super().__init__()
        self.host, self.feature = host, feature
        self.picker = None
        self.setWindowTitle(host.title)
        if host.icon_path:
            self.setWindowIcon(QIcon(host.icon_path))
        self.setStyleSheet(STYLE)
        screen = self.screen().availableGeometry()
        self.resize(min(940, screen.width() - 40), min(760, screen.height() - 60))  # two columns, so there is little to scroll
        self.setMinimumSize(300, 300)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        outer.addWidget(scroll)
        make_frameless(self, f"{self.host.title}   v{self.host.version}", outer)
        page = QWidget()
        scroll.setWidget(page)
        whole = QVBoxLayout(page)
        whole.setContentsMargins(14, 14, 14, 14)
        whole.setSpacing(10)
        columns = QHBoxLayout()
        columns.setSpacing(14)
        col, right = QVBoxLayout(), QVBoxLayout()  # left: what is used while playing; right: timer and setup
        for side in (col, right):
            side.setSpacing(10)
            columns.addLayout(side, 1)
        self.feature.host_actions = {
            "toggle_armament_detection": self.host.toggle_enabled,
            "toggle_character_detection": self.host.toggle_character_detection,
            "toggle_advanced_mode": self.host.toggle_advanced_mode,
            "toggle_detailed_scaling": self.host.toggle_detailed_scaling,
        }
        self.updater = Updater(host.version)
        self.more = Section("More options", expanded=False)  # one place for everything that is not needed while playing: a part for each feature
        self.more_arm = Section("Armaments", expanded=False)
        self.more_map = Section("Map overlay", expanded=False)
        self.more_timer = Section("Ring timer", expanded=False)
        for part in (self.more_arm, self.more_map, self.more_timer):
            self.more.add(part)
        self._update_row(whole)
        whole.addLayout(columns)
        self._header(col)
        self._armament(col)
        self._map(col)
        self._timer_section(right)
        right.addWidget(self.more)
        self.check_button = QPushButton("Check for updates")
        self.check_button.clicked.connect(self.updater.check)
        self.more.add(self.check_button)
        self._controls(right)
        col.addStretch(1)
        right.addStretch(1)
        shrinkable(self)
        self.refreshers: list = []
        feature.listeners.append(self.refresh_map)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)  # catches changes made elsewhere (the detected character, hotkeys)
        self.timer.start(400)
        for widget in self.findChildren(NoScrollComboBox) + self.findChildren(BindButton):
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # never let a long text make the window wider
        self.refresh()
        self.updater.start()

    # ---- building ------------------------------------------------------------------------------------------------------------------
    def _update_row(self, col) -> None:
        """Only shown when there is a newer version: the button, the download and why it failed."""
        self.update_button = QPushButton("")
        self.update_button.setStyleSheet(f"font-weight: 700; color: {ACCENT}; padding: 8px;")
        self.update_button.clicked.connect(self.updater.install)
        self.update_note = muted(QLabel(""))
        self.update_note.setWordWrap(True)
        col.addWidget(self.update_button)
        col.addWidget(self.update_note)
        self.update_button.hide()
        self.update_note.hide()

    def refresh_update(self) -> None:
        u = self.updater
        if u.state == "ready":  # the new file is in place: start it and close this one
            u.state = "idle"
            try:
                restart(u.exe)
            except OSError:
                u.state, u.message = "failed", "Updated. Close the helper and open it again."
            else:
                self.host.quit()
                return
        offer = bool(u.release) and u.state in ("available", "downloading", "failed")
        self.update_button.setVisible(offer)
        if offer:
            busy = u.state == "downloading"
            self.update_button.setEnabled(not busy)
            self.update_button.setText(f"Downloading… {u.percent}%" if busy else f"Update to v{u.release['version']} and restart")
        self.update_note.setText(u.message)
        self.update_note.setVisible(offer and bool(u.message))  # at the top only for a failed update, never just at start
        texts = {"checking": "Checking…", "latest": "You have the latest version. Check again", "failed": "Could not check or update. Check again"}
        self.check_button.setText(texts.get(u.state, "Check for updates"))
        self.check_button.setVisible(bool(u.exe))

    def _header(self, col) -> None:
        self.version_label = QLabel()  # the version is shown in the title bar
        buttons = QHBoxLayout()
        detection = QVBoxLayout()
        detection.addWidget(QLabel("Overlay detection"))
        checks = QHBoxLayout()
        self.arm_box = QCheckBox("Armaments")
        self.arm_box.setToolTip("Reads items on the inventory and loot screens")
        self.arm_box.toggled.connect(lambda _on: self.host.toggle_enabled())
        self.map_box = QCheckBox("Map")
        self.map_box.setToolTip("Recognizes the map and draws the overlay on it")
        self.map_box.toggled.connect(lambda on: self.feature.set_option("map_enabled", on))
        checks.addWidget(self.arm_box)
        checks.addWidget(self.map_box)
        self.timer_box = QCheckBox("Ring timer")
        self.timer_box.setToolTip("The timer on screen, reading the game's messages and the warning sounds")
        self.timer_box.toggled.connect(lambda on: self.feature.timer.set_option("show", on))
        checks.addWidget(self.timer_box)
        checks.addStretch(1)
        detection.addLayout(checks)
        detection.addWidget(muted(QLabel("Works only with the game in borderless fullscreen")))
        buttons.addLayout(detection, 1)
        col.addLayout(buttons)
        self.away_switch = ToggleRow("Hide overlays outside the game", "Also pauses screen reading while another program is in front. The timer keeps counting.")
        self.away_switch.changed.connect(lambda on: self.feature.set_option("hide_when_away", on))
        col.addWidget(self.away_switch)
        self.lobby_switch = ToggleRow("Start fresh in the menus", "Resets the map and the timer in the Expeditions menu and on the character screen (needs Character detection).")
        self.lobby_switch.changed.connect(lambda on: self.feature.set_option("lobby_reset", on))
        col.addWidget(self.lobby_switch)

    def _armament(self, col) -> None:
        section = Section("Armaments", expanded=True)
        self.character_detection = ToggleRow("Character detection", "Finds your character on the selection screen")
        self.character_detection.changed.connect(lambda _on: self.host.toggle_character_detection())
        self.advanced = ToggleRow("Advanced mode", "Shows the full scaling text")
        self.advanced.changed.connect(lambda _on: self.host.toggle_advanced_mode())
        self.detailed = ToggleRow("Detailed scaling", "Per-level scaling numbers")
        self.detailed.changed.connect(lambda _on: self.host.toggle_detailed_scaling())
        self.debug = ToggleRow("Debug mode", "Shows what is being read (for troubleshooting)")
        self.debug.changed.connect(lambda _on: self.host.toggle_debug_mode())
        section.add(self.character_detection)
        for widget in (self.advanced, self.detailed, self.debug):
            self.more_arm.add(widget)
        grid = QGridLayout()
        grid.addWidget(QLabel("Character"), 0, 0)
        self.character_combo = NoScrollComboBox()
        self.character_combo.addItems(self.host.characters())
        self.character_combo.activated.connect(lambda _i: self.host.select_character(self.character_combo.currentText()))
        grid.addWidget(self.character_combo, 0, 1)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        section.add_summary(holder)  # the character stays visible when the section is collapsed
        grid = QGridLayout()
        grid.addWidget(QLabel("Language"), 1, 0)
        self.language_combo = NoScrollComboBox()
        for code in self.host.languages:
            self.language_combo.addItem(LANGUAGE_NAMES.get(code, code), code)
        self.language_combo.activated.connect(lambda _i: self.host.select_language(self.language_combo.currentData()))
        grid.addWidget(self.language_combo, 1, 1)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        self.more_arm.add(holder)
        if self.host.extensions_text:
            self.more_arm.add(muted(QLabel(self.host.extensions_text)))
        col.addWidget(section)

    def _map(self, col) -> None:
        f = self.feature
        section = Section("Map overlay", expanded=False)
        more = self.more_map
        self.map_section = section
        top = QGridLayout()
        top.setColumnStretch(1, 1)
        top.addWidget(QLabel("Nightlord"), 0, 0)
        self.nightlord_combo = NoScrollComboBox()
        self.nightlord_combo.addItem("Automatic", "")
        icons_dir = path.join(path.dirname(f.maps_path), "icons", "nightlords")
        for name in sorted({seed.get("nightlord", "") for seed in f.seeds if seed.get("nightlord")}, key=lambda n: list(NIGHTLORD_BOSS).index(n) if n in NIGHTLORD_BOSS else 99):
            icon = load_icon(path.join(icons_dir, f"{name}.webp"))
            self.nightlord_combo.addItem(nightlord_label(name), name)
            if icon:
                self.nightlord_combo.setItemIcon(self.nightlord_combo.count() - 1, icon)
        self.nightlord_combo.activated.connect(lambda _i: f.set_option("nightlord_override", self.nightlord_combo.currentData()))
        top.addWidget(self.nightlord_combo, 0, 1)
        top.addWidget(QLabel("Map type"), 1, 0)
        self.map_combo = NoScrollComboBox()
        self.map_combo.addItem("Automatic", "")
        for map_id in MAP_ORDER:
            self.map_combo.addItem(MAP_NAMES[map_id], map_id)
        self.map_combo.activated.connect(lambda _i: f.set_option("map_override", self.map_combo.currentData()))
        top.addWidget(self.map_combo, 1, 1)
        mode_row = QGridLayout()
        mode_row.setColumnStretch(1, 1)
        mode_row.addWidget(QLabel("Recognition"), 0, 0)
        self.mode_combo = NoScrollComboBox()
        self.mode_combo.addItem("Fast", "fast")
        self.mode_combo.addItem("Reliable", "reliable")
        self.mode_combo.setToolTip("Fast checks the 2-3 most telling buildings first (all of them if that is not clear). Reliable always compares all buildings.")
        self.mode_combo.activated.connect(lambda _i: f.set_option("recognition_mode", self.mode_combo.currentData()))
        mode_row.addWidget(self.mode_combo, 0, 1)
        mode_holder = QWidget()
        mode_holder.setLayout(mode_row)
        section.add(mode_holder)
        holder = QWidget()
        holder.setLayout(top)
        section.add_summary(holder)  # Nightlord, map type and the pattern found stay visible when the section is collapsed
        section.add(muted(QLabel("2. Spawn point and buildings: automatic, or click them in Find pattern")))
        self.pattern_label = QLabel("")
        self.pattern_label.setWordWrap(True)
        self.pattern_label.setStyleSheet("font-weight: 700;")
        section.add_summary(self.pattern_label)
        self.night_label = QLabel("")
        self.night_label.setStyleSheet("color: #ffffff; font-weight: 600;")
        self.night_label.setWordWrap(True)
        section.add_summary(self.night_label)
        self.status_label = muted(QLabel(""))
        self.status_label.setWordWrap(True)
        section.add_summary(self.status_label)  # visible when collapsed: it says what to do next
        row = QHBoxLayout()
        find = QPushButton("Find pattern…")
        find.setProperty("accent", True)
        find.clicked.connect(self.open_picker)
        previous, following = QPushButton("◀"), QPushButton("▶")
        previous.setFixedWidth(40)
        following.setFixedWidth(40)
        previous.clicked.connect(lambda: f.step_pattern(-1))
        following.clicked.connect(lambda: f.step_pattern(1))
        row.addWidget(find, 1)
        row.addWidget(previous)
        row.addWidget(following)
        holder = QWidget()
        holder.setLayout(row)
        section.add(holder)
        row2 = QHBoxLayout()
        again = QPushButton("Recognize again")
        again.setToolTip("Reads the map, Nightlord, spawn point and icons again (also a hotkey)")
        again.clicked.connect(f.retry_detect)
        row2.addWidget(again, 1)
        self.click_button = QPushButton("Click mode")
        self.click_button.setCheckable(True)
        self.click_button.setToolTip("Lets you click labels on the map to take them away or bring them back (you can give it a hotkey below)")
        self.click_button.clicked.connect(lambda on: f.set_click_mode(on))
        row2.addWidget(self.click_button, 1)
        holder2 = QWidget()
        holder2.setLayout(row2)
        section.add(holder2)
        snapshot = QPushButton("Save report for troubleshooting")
        snapshot.setToolTip("Zips the log of every feature, the picture the recognition saw and the settings into one file you can send. Nothing is sent by the program.")
        snapshot.clicked.connect(self.save_debug)
        more.add(snapshot)
        show_all = QPushButton("Show all hidden labels again")
        show_all.clicked.connect(f.show_all_labels)
        more.add(show_all)
        self.debug_label = muted(QLabel(""))
        more.add(self.debug_label)
        self.overlay_switch = ToggleRow("Show overlay", "Dots and labels over the game's map (needs 3 patterns or fewer)")
        self.overlay_switch.changed.connect(lambda _on: f.toggle_overlay())
        section.add(self.overlay_switch)
        self.toggles: dict[str, ToggleRow] = {}
        for key, text, hint, target in (
            ("auto_identify", "Automatic recognition", "Reads the map, Nightlord, spawn point and buildings, and turns the overlay on (hotkey: stop / resume)", section),
            ("show_labels", "Labels", "Names next to the dots", section),
            ("hide_cleared", "Hide cleared places", "Takes a place off once the game's map shows its grace circle (a Rise turns blue)", section),
            ("show_in_captures", "Show overlay in screenshots", "Turn on to take pictures of a problem. Auto-hide works best with it off.", self.more),
            ("debug_view", "Show detection areas", "Draws what is read: map, timer and menus (for troubleshooting)", self.more),
        ):
            row_widget = ToggleRow(text, hint)
            row_widget.changed.connect(lambda on, k=key: f.set_option(k, on))
            self.toggles[key] = row_widget
            target.add(row_widget)
        self.edit_switch = ToggleRow("Edit alignment", "Drag the overlay to line it up by hand")
        self.edit_switch.changed.connect(f.set_edit)
        more.add(self.edit_switch)
        nudge = QGridLayout()
        for text, args, pos in (("◀", (-4, 0, 1.0), (0, 0)), ("▲", (0, -4, 1.0), (0, 1)), ("▼", (0, 4, 1.0), (0, 2)), ("▶", (4, 0, 1.0), (0, 3)),
                                ("−", (0, 0, 1 / 1.01), (0, 4)), ("+", (0, 0, 1.01), (0, 5))):
            b = QPushButton(text)
            b.setAutoRepeat(True)
            b.setAutoRepeatInterval(30)
            b.clicked.connect(lambda _c=False, a=args: f.nudge(*a))
            nudge.addWidget(b, *pos)
        reset = QPushButton("Reset")
        reset.clicked.connect(f.reset_alignment)
        nudge.addWidget(reset, 0, 6)
        self.nudge_holder = QWidget()
        self.nudge_holder.setLayout(nudge)
        more.add(self.nudge_holder)
        grid = QGridLayout()
        grid.addWidget(QLabel("Label length"), 0, 0)
        self.level_combo = NoScrollComboBox()
        for level in LEVELS:
            self.level_combo.addItem(LEVEL_NAMES[level], level)
        self.level_combo.activated.connect(lambda _i: f.set_option("label_level", self.level_combo.currentData()))
        grid.addWidget(self.level_combo, 0, 1)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        section.add(holder)
        grid = QGridLayout()
        grid.addWidget(QLabel("Performance"), 0, 0)
        self.preset_combo = NoScrollComboBox()
        for preset in PERFORMANCE_PRESETS:
            self.preset_combo.addItem(PRESET_NAMES[preset], preset)
        self.preset_combo.activated.connect(lambda _i: f.set_option("preset", self.preset_combo.currentData()))
        grid.addWidget(self.preset_combo, 0, 1)
        grid.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(grid)
        more.add(holder)
        self.sliders: dict[str, SliderRow] = {}
        for key, text, low, high, suffix in (("opacity", "Opacity", 1, 100, "%"), ("dot_size", "Dot size", 2, 12, ""), ("font_size", "Label size", 8, 22, "")):
            slider = SliderRow(text, low, high, suffix)
            slider.changed.connect(lambda value, k=key: f.set_option(k, value))
            self.sliders[key] = slider
            more.add(slider)
        font_row = QGridLayout()
        font_row.addWidget(muted(QLabel("Label font")), 0, 0)
        self.font_combo = NoScrollFontComboBox()
        self.font_combo.activated.connect(lambda _i: f.set_option("font_family", self.font_combo.currentFont().family()))
        font_row.addWidget(self.font_combo, 0, 1)
        self.bold_box = QCheckBox("Bold")
        self.bold_box.toggled.connect(lambda on: f.set_option("font_bold", on))
        font_row.addWidget(self.bold_box, 0, 2)
        font_row.setColumnStretch(1, 1)
        holder = QWidget()
        holder.setLayout(font_row)
        more.add(holder)
        more.add(muted(QLabel("Show these places:")))
        chips = QGridLayout()
        self.category_boxes: dict[str, QCheckBox] = {}
        for i, (category, name) in enumerate(CATEGORY_NAMES.items()):
            box = QCheckBox(name)
            color = CATEGORY_COLORS.get(category, "#ffffff")
            box.setStyleSheet(f"QCheckBox {{ color: {color}; font-weight: 600; }}")
            box.toggled.connect(lambda on, c=category: f.set_category(c, on))
            self.category_boxes[category] = box
            chips.addWidget(box, i // 2, i % 2)
        holder = QWidget()
        holder.setLayout(chips)
        more.add(holder)
        col.addWidget(section)

    def _timer_section(self, col) -> None:
        from lib.timer_feature import MARKS

        t = self.feature.timer
        s = t.settings
        section = Section("Ring timer", expanded=False)
        more = self.more_timer
        self.timer_status = QLabel("")
        section.add_summary(self.timer_status)
        row = QHBoxLayout()
        for text, call in (("Start", lambda: t.start(how="manual")), ("-1 s", 1), ("+1 s", -1), ("Reset", t.stop)):  # +1 s: more time left
            b = QPushButton(text)
            if isinstance(call, int):  # held: the countdown stands still while the number moves
                b.pressed.connect(lambda step=call, button=b: t.hold_adjust("", step, button.isDown))
            else:
                b.clicked.connect(call)
            row.addWidget(b)
        holder = QWidget()
        holder.setLayout(row)
        section.add_summary(holder)
        section.add(muted(QLabel("Press 'Start' when a day begins if automatic detection does not. +/-1 s corrects an offset; every game message that is read corrects it again.")))
        self.timer_toggles = {}
        for key, text, hint in (
            ("auto", "Read the game messages", "Starts and corrects the timer from the on-screen messages"),
            ("show_event_window", "Map event window", "A reminder of when a map event may start (not guaranteed)"),
            ("reset_map_after_day_2", "Stop after Day 2", "Hides map, armament and timer labels when the final ring closes, until the next run"),
        ):
            toggle = ToggleRow(text, hint)
            toggle.set_value(bool(s[key]))
            toggle.changed.connect(lambda on, k=key: t.set_option(k, on))
            more.add(toggle)
            self.timer_toggles[key] = toggle
        more.add(muted(QLabel("Warn before:")))
        chips = QGridLayout()
        self.timer_marks = {}
        for number, (key, _sec, _name, short) in enumerate(MARKS):
            box = QCheckBox(short)
            box.setChecked(key in s["targets"])
            box.toggled.connect(lambda on, k=key: t.set_option("targets", [m for m, *_r in MARKS if (m == k and on) or (m != k and m in t.settings["targets"])]))
            chips.addWidget(box, number // 2, number % 2)
            self.timer_marks[key] = box
        holder = QWidget()
        holder.setLayout(chips)
        more.add(holder)
        for i, level in enumerate(s["levels"]):
            line = QHBoxLayout()
            on = QCheckBox(f"Warn {i + 1}")
            on.setChecked(level["on"])
            on.toggled.connect(lambda v, n=i: (t.settings["levels"][n].__setitem__("on", v), t.set_option("levels", t.settings["levels"])))
            seconds = NoScrollSpinBox()
            seconds.setRange(1, 600)
            seconds.setSuffix(" s")
            seconds.setValue(level["seconds"])
            seconds.valueChanged.connect(lambda v, n=i: (t.settings["levels"][n].__setitem__("seconds", v), t.set_option("levels", t.settings["levels"])))
            beeps = NoScrollComboBox()
            beeps.addItems(["1 beep", "2 beeps", "3 beeps"])
            beeps.setCurrentIndex(max(0, min(2, level["beeps"] - 1)))
            beeps.currentIndexChanged.connect(lambda v, n=i: (t.settings["levels"][n].__setitem__("beeps", v + 1), t.set_option("levels", t.settings["levels"])))
            for w in (on, seconds, beeps):
                line.addWidget(w)
            holder = QWidget()
            holder.setLayout(line)
            more.add(holder)
        volume = SliderRow("Volume", 0, 100, "%")
        volume.set_value(s["volume"])
        volume.changed.connect(lambda v: t.set_option("volume", v))
        more.add(volume)
        sound = QHBoxLayout()
        self.timer_sound = QLabel(path.basename(s["sound"]) if s["sound"] else "Default beep")
        pick = QPushButton("Browse…")
        default = QPushButton("Default")
        test = QPushButton("Test")

        def choose():
            name, _f = QFileDialog.getOpenFileName(self, "Warning sound", "", "Sound (*.wav)")
            if name:
                t.set_option("sound", name)
                self.timer_sound.setText(path.basename(name))

        pick.clicked.connect(choose)
        default.clicked.connect(lambda: (t.set_option("sound", ""), self.timer_sound.setText("Default beep")))
        test.clicked.connect(t.test_sound)
        for w in (self.timer_sound, pick, default, test):
            sound.addWidget(w)
        holder = QWidget()
        holder.setLayout(sound)
        more.add(holder)
        opacity = SliderRow("Opacity", 1, 100, "%")
        opacity.set_value(s["opacity"])
        opacity.changed.connect(lambda v: t.set_option("opacity", v))
        more.add(opacity)
        self.timer_edit = QPushButton("Move / resize the timer")
        self.timer_edit.setCheckable(True)
        self.timer_edit.setToolTip("Drag the timer to move it, drag its bottom-right corner to resize it, then click again")
        self.timer_edit.toggled.connect(t.set_edit)
        section.add(self.timer_edit)
        t.listeners.append(self.refresh_timer)
        self.refresh_timer()
        col.addWidget(section)

    def refresh_timer(self) -> None:
        t = self.feature.timer
        self.timer_status.setText(t.status_text())
        if self.timer_edit.isChecked() != t.edit_mode:
            self.timer_edit.blockSignals(True)
            self.timer_edit.setChecked(t.edit_mode)
            self.timer_edit.blockSignals(False)

    def _controls(self, col) -> None:
        from lib.map_feature import ACTION_GROUPS

        section = Section("Hotkeys and controller", expanded=False)
        self.hotkey_section = section
        self.hotkey_summary = QLabel("")
        self.hotkey_summary.setWordWrap(True)
        section.add_summary(self.hotkey_summary)
        section.add(muted(QLabel("Click a box, then press your key or controller buttons. Esc cancels, right-click removes.")))
        self.bind_buttons: list[BindButton] = []
        for group, actions in ACTION_GROUPS:
            title = QLabel(group)
            title.setStyleSheet(f"font-weight: 700; color: {ACCENT}; padding-top: 6px;")
            section.add(title)
            grid = QGridLayout()
            for column, head in ((1, "Keyboard"), (2, "Controller")):
                label = muted(QLabel(head))
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                grid.addWidget(label, 0, column)
            for row, action in enumerate(actions, 1):
                name = QLabel(ACTIONS[action])
                name.setWordWrap(True)  # long names wrap instead of pushing the Controller column off the panel
                grid.addWidget(name, row, 0)
                for column, pad in ((1, False), (2, True)):
                    button = BindButton(self.feature, action, pad)
                    self.bind_buttons.append(button)
                    grid.addWidget(button, row, column)
            # equal fixed widths keep the Keyboard / Controller columns lined up across groups
            grid.setColumnStretch(0, 1)
            grid.setColumnMinimumWidth(1, 108)
            grid.setColumnMinimumWidth(2, 108)
            holder = QWidget()
            holder.setLayout(grid)
            section.add(holder)
        self.controller_label = muted(QLabel(""))
        section.add(self.controller_label)
        col.addWidget(section)
        self.feature.listeners.append(self.refresh_hotkey_note)
        self.refresh_hotkey_note()

    def refresh_hotkey_note(self) -> None:
        """Tells the player how many actions still have no hotkey (there are no default keys: everyone sets their own)."""
        missing = self.feature.unbound_actions()
        total = len(ACTIONS)
        if missing:
            self.hotkey_summary.setText(f"{missing} of {total} actions have no hotkey yet. Open this to set your own keys or controller buttons.")
            self.hotkey_summary.setStyleSheet("color: #ffd54a;")
        else:
            self.hotkey_summary.setText("All actions have a hotkey.")
            self.hotkey_summary.setStyleSheet("color: #8fa3c4;")
        for button in getattr(self, "bind_buttons", []):
            button.refresh()

    # ---- refreshing ----------------------------------------------------------------------------------------------------------------
    def save_debug(self) -> None:
        zipped = self.feature.make_report("manual")
        self.debug_label.setText(f"Report saved: {zipped}" if zipped else "Could not save the report (see helper.log)")
        try:
            if zipped:
                from os import startfile  # (Windows only)

                startfile(path.dirname(zipped))  # opens the folder so the zip can be sent
        except Exception:
            pass

    def open_picker(self) -> None:
        from lib.pattern_picker import PatternPicker

        if self.picker is None:
            self.picker = PatternPicker(self.feature)
        self.picker.show()
        self.picker.raise_()
        self.picker.activateWindow()

    def refresh(self) -> None:
        state = self.host.state()
        for box, value in ((self.arm_box, state["enabled"]), (self.map_box, bool(self.feature.settings["map_enabled"]))):
            if box.isChecked() != value:
                box.blockSignals(True)
                box.setChecked(value)
                box.blockSignals(False)
        if self.timer_box.isChecked() != bool(self.feature.timer.settings["show"]):
            self.timer_box.blockSignals(True)
            self.timer_box.setChecked(bool(self.feature.timer.settings["show"]))
            self.timer_box.blockSignals(False)
        self.refresh_timer()  # (the hotkey in the status line may have changed)
        self.away_switch.set_value(bool(self.feature.settings.get("hide_when_away", True)))
        self.lobby_switch.set_value(bool(self.feature.settings.get("lobby_reset", True)))
        self.character_detection.set_value(state["character_detection"])
        self.advanced.set_value(state["advanced"])
        self.detailed.set_value(state["detailed"])
        self.debug.set_value(state["debug"])
        for combo, value, by_data in ((self.character_combo, state["character"], False), (self.language_combo, state["language"], True)):
            current = combo.currentData() if by_data else combo.currentText()
            if current != value and not combo.view().isVisible():
                index = combo.findData(value) if by_data else combo.findText(value)
                if index >= 0:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(index)
                    combo.blockSignals(False)
        controller = self.feature.controller
        self.controller_label.setText("Controller detected" if controller and controller.connected else "No controller detected (Xbox controllers are supported)")
        self.refresh_update()
        self.refresh_map()

    def refresh_map(self) -> None:
        f, s = self.feature, self.feature.settings
        found = f.candidates()
        seed = f.current_seed()
        if seed:
            position = f"  ({f.index % len(found) + 1}/{len(found)})" if len(found) > 1 else ""
            self.pattern_label.setText(f.seed_title(seed) + position)
        else:
            self.pattern_label.setText("Use “Find pattern…” to narrow it down" if found else "No pattern matches")
        self.pattern_label.setVisible(True)
        night = "\n".join(f.night_lines())
        self.night_label.setText(night)
        self.night_label.setVisible(bool(night))
        self.status_label.setText(f.status())
        self.overlay_switch.set_value(s["overlay_enabled"])
        for key, row in self.toggles.items():
            row.set_value(s[key])
        self.edit_switch.set_value(f.edit_mode)
        self.click_button.setChecked(f.click_mode)
        self.nudge_holder.setVisible(f.edit_mode)
        self.level_combo.setCurrentIndex(max(0, self.level_combo.findData(s["label_level"])))
        self.map_combo.setCurrentIndex(max(0, self.map_combo.findData(s["map_override"])))
        self.nightlord_combo.setCurrentIndex(max(0, self.nightlord_combo.findData(s["nightlord_override"])))
        self.preset_combo.setCurrentIndex(max(0, self.preset_combo.findData(s["preset"])))
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(s["recognition_mode"])))
        self.font_combo.blockSignals(True)
        self.font_combo.setCurrentFont(QFont(s["font_family"]))
        self.font_combo.blockSignals(False)
        self.bold_box.blockSignals(True)
        self.bold_box.setChecked(bool(s["font_bold"]))
        self.bold_box.blockSignals(False)
        for key, slider in self.sliders.items():
            slider.set_value(int(s[key]))
        for category, box in self.category_boxes.items():
            box.blockSignals(True)
            box.setChecked(bool(s["categories"].get(category, True)))
            box.blockSignals(False)
        for button in self.bind_buttons:
            button.refresh()

    def closeEvent(self, event):
        self.host.quit()
        event.accept()
