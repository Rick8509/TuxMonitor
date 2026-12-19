// SPDX-License-Identifier: GPL-3.0-or-later
// TuxMonitor — GNOME Shell top bar indicator.
//
//  • Top bar: compact live readouts (CPU, memory, network, disk, temperature)
//  • Left-click: a glanceable live dashboard dropdown
//  • Right-click: a menu: open the TuxMonitor app, the widget's settings, or quit

import GObject from 'gi://GObject';
import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import St from 'gi://St';
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import Cairo from 'cairo';

import * as BoxPointer from 'resource:///org/gnome/shell/ui/boxpointer.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {Extension, gettext as _, ngettext} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Watch} from './alerts.js';
import {formatBytes, formatRate, formatRateCompact} from './format.js';
import {StatsReader, History, formatClock, formatDuration} from './stats.js';

const APP_ID = 'io.github.Rick8509.TuxMonitor';
// Where the running app answers on the session bus (GApplication).
const APP_PATH = `/${APP_ID.replaceAll('.', '/')}`;
const VERTICAL = Clutter.Orientation.VERTICAL;

// Accent palette, shared with the desktop app.
const COLORS = {
    cpu: [0.545, 0.482, 1.0],      // #8b7bff
    memory: [0.180, 0.769, 0.714], // #2ec4b6
    gpu: [0.518, 0.800, 0.086],    // #84cc16
    down: [0.298, 0.788, 0.941],   // #4cc9f0
    up: [0.957, 0.447, 0.714],     // #f472b6
    read: [0.984, 0.749, 0.141],   // #fbbf24
    write: [0.976, 0.451, 0.086],  // #f97316
    temp: [0.984, 0.443, 0.522],   // #fb7185
};

const hex = ([r, g, b]) => `#${[r, g, b].map(c => Math.round(c * 255).toString(16).padStart(2, '0')).join('')}`;

const rgbOf = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);

function tempColor(t) {
    if (t >= 85)
        return '#f43f5e';
    if (t >= 70)
        return '#fb923c';
    return '#34d399';
}

/* ------------------------------------------------------------------ */
/* Sparkline                                                          */
/* ------------------------------------------------------------------ */

const Sparkline = GObject.registerClass(
class TuxMonitorSparkline extends St.DrawingArea {
    _init({series, max = null, minMax = 1, lineWidth = 1.5, fill = true, ...params}) {
        super._init(params);
        this._series = series;
        this._max = max;
        this._minMax = minMax;
        this._lineWidth = lineWidth;
        this._fill = fill;
        this.connect('repaint', this._paint.bind(this));
    }

    _paint(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        try {
            let max = this._max;
            if (max === null) {
                max = this._minMax;
                for (const s of this._series) {
                    for (const v of s.history.values)
                        max = Math.max(max, v);
                }
                max *= 1.15;
            }
            const pad = this._lineWidth;
            for (const s of this._series) {
                const vals = s.history.values;
                if (vals.length < 2)
                    continue;
                const step = w / (s.history.size - 1);
                const x0 = w - (vals.length - 1) * step;
                const y = v => h - pad - (Math.min(v, max) / max) * (h - pad * 2);
                const pts = vals.map((v, i) => [x0 + i * step, y(v)]);

                const trace = () => {
                    cr.moveTo(pts[0][0], pts[0][1]);
                    for (let i = 1; i < pts.length; i++) {
                        const [px, py] = pts[i - 1];
                        const [x, yy] = pts[i];
                        const cx = (px + x) / 2;
                        cr.curveTo(cx, py, cx, yy, x, yy);
                    }
                };
                const [r, g, b] = s.color;

                if (this._fill) {
                    trace();
                    cr.lineTo(pts[pts.length - 1][0], h);
                    cr.lineTo(pts[0][0], h);
                    cr.closePath();
                    const grad = new Cairo.LinearGradient(0, 0, 0, h);
                    grad.addColorStopRGBA(0, r, g, b, 0.45);
                    grad.addColorStopRGBA(1, r, g, b, 0.02);
                    cr.setSource(grad);
                    cr.fill();
                }

                trace();
                cr.setSourceRGBA(r, g, b, 1);
                cr.setLineWidth(this._lineWidth);
                cr.setLineJoin(Cairo.LineJoin.ROUND);
                cr.setLineCap(Cairo.LineCap.ROUND);
                cr.stroke();
            }
        } finally {
            cr.$dispose();
        }
    }
});

/* ------------------------------------------------------------------ */
/* Top bar item                                                       */
/* ------------------------------------------------------------------ */

// A number in the top bar that keeps its place: it has room for its widest
// value and sits at the right of it, and digits are all equally wide. So
// only the digits change, and nothing around them moves.
const PanelValue = GObject.registerClass(
class TuxMonitorPanelValue extends St.Label {
    _init(widest, styleClass) {
        super._init({text: '–', style_class: styleClass, y_align: Clutter.ActorAlign.CENTER});
        this.clutter_text.x_align = Clutter.ActorAlign.END;
        this._widest = widest;
        this._minWidth = 0;
    }

    // How much room the widest value needs depends on the font, so it's
    // measured again whenever the style changes.
    vfunc_style_changed() {
        super.vfunc_style_changed();
        const layout = this.clutter_text.get_layout().copy();
        layout.set_width(-1);
        layout.set_text(this._widest, -1);
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        const width = Math.ceil(layout.get_pixel_size()[0] / scale);
        if (width !== this._minWidth) {
            this._minWidth = width;
            this.style = `min-width: ${width}px;`;
        }
    }
});

const PanelItem = GObject.registerClass(
class TuxMonitorPanelItem extends St.BoxLayout {
    // values: one {prefix, widest} per number, e.g. ↓ and ↑ for the network.
    _init({gicon, color, values, series = [], max = null, minMax = 1, labelClass = ''}) {
        super._init({style_class: 'tuxmonitor-panel-item', y_align: Clutter.ActorAlign.CENTER});
        this.icon = new St.Icon({
            gicon,
            style_class: 'tuxmonitor-panel-icon',
            style: `color: ${hex(color)};`,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.graph = new Sparkline({
            series, max, minMax,
            lineWidth: 1.2,
            style_class: 'tuxmonitor-panel-graph',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this.hasGraph = series.length > 0;
        this.add_child(this.icon);
        this.add_child(this.graph);
        const styleClass = `tuxmonitor-panel-label ${labelClass}`;
        this.values = values.map(({prefix = '', widest}, i) => {
            const value = new PanelValue(widest, styleClass);
            if (!prefix) {
                this.add_child(value);
                return value;
            }
            // ↓ and its number together, a little apart from the next pair.
            const pair = new St.BoxLayout({
                style_class: `tuxmonitor-panel-pair${i > 0 ? ' tuxmonitor-panel-next' : ''}`,
                y_align: Clutter.ActorAlign.CENTER,
            });
            pair.add_child(new St.Label({text: prefix, style_class: styleClass, y_align: Clutter.ActorAlign.CENTER}));
            pair.add_child(value);
            this.add_child(pair);
            return value;
        });
    }

    set(...texts) {
        texts.forEach((text, i) => {
            this.values[i].text = text;
        });
    }

    configure(showIcon, showGraph) {
        this.icon.visible = showIcon;
        this.graph.visible = showGraph && this.hasGraph;
    }
});

/* ------------------------------------------------------------------ */
/* Ring gauge (dropdown "rings" style)                                */
/* ------------------------------------------------------------------ */

const RingArea = GObject.registerClass(
class TuxMonitorRingArea extends St.DrawingArea {
    _init(params) {
        super._init(params);
        this.fraction = 0;
        this.color = [1, 1, 1];
        this.connect('repaint', this._paint.bind(this));
    }

    _paint(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        try {
            const thickness = 7;
            const r = Math.min(w, h) / 2 - thickness / 2 - 1;
            const cx = w / 2, cy = h / 2;
            cr.setLineWidth(thickness);
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setSourceRGBA(0.5, 0.5, 0.5, 0.22);
            cr.arc(cx, cy, r, 0, 2 * Math.PI);
            cr.stroke();
            if (this.fraction > 0.002) {
                const [cr_, cg, cb] = this.color;
                const start = -Math.PI / 2;
                cr.setSourceRGBA(cr_, cg, cb, 1);
                cr.arc(cx, cy, r, start, start + 2 * Math.PI * Math.min(1, this.fraction));
                cr.stroke();
            }
        } finally {
            cr.$dispose();
        }
    }
});

const RingTile = GObject.registerClass(
class TuxMonitorRingTile extends St.Button {
    _init({title, color}) {
        super._init({style_class: 'tuxmonitor-ring-tile', x_expand: true, can_focus: true, reactive: true});
        this._color = color;
        const box = new St.BoxLayout({orientation: VERTICAL, x_expand: true});
        this.set_child(box);

        const stack = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            x_align: Clutter.ActorAlign.CENTER,
        });
        this.ring = new RingArea({style_class: 'tuxmonitor-ring'});
        this.ring.color = color;
        this.value = new St.Label({
            text: '–',
            style_class: 'tuxmonitor-ring-value',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        stack.add_child(this.ring);
        stack.add_child(this.value);
        box.add_child(stack);

        box.add_child(new St.Label({text: title, style_class: 'tuxmonitor-ring-title', x_align: Clutter.ActorAlign.CENTER}));
        this.subtitle = new St.Label({text: ' ', style_class: 'tuxmonitor-ring-subtitle', x_align: Clutter.ActorAlign.CENTER});
        this.subtitle.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        box.add_child(this.subtitle);
    }

    set(fraction, text, subtitle, color = null) {
        this.ring.fraction = Math.max(0, Math.min(1, fraction));
        this.ring.color = color ?? this._color;
        this.value.text = text;
        this.subtitle.text = subtitle;
        this.ring.queue_repaint();
    }
});

/* ------------------------------------------------------------------ */
/* Dropdown card                                                      */
/* ------------------------------------------------------------------ */

const GlanceCard = GObject.registerClass(
class TuxMonitorGlanceCard extends St.Button {
    _init({title, gicon, color, series, max = null, minMax = 1, valueIcon = null, subtitleIcon = null}) {
        super._init({
            style_class: 'tuxmonitor-card',
            x_expand: true,
            can_focus: true,
            reactive: true,
        });
        const box = new St.BoxLayout({orientation: VERTICAL, x_expand: true});
        this.set_child(box);

        const header = new St.BoxLayout({style_class: 'tuxmonitor-card-header'});
        header.add_child(new St.Icon({
            gicon,
            style_class: 'tuxmonitor-card-icon',
            style: `color: ${hex(color)};`,
        }));
        header.add_child(new St.Label({
            text: title,
            style_class: 'tuxmonitor-card-title',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        box.add_child(header);

        this.value = new St.Label({text: '–'});
        box.add_child(this._line('tuxmonitor-card-value', this.value, valueIcon));

        this.graph = new Sparkline({
            series, max, minMax,
            lineWidth: 1.6,
            style_class: 'tuxmonitor-card-graph',
            x_expand: true,
        });
        box.add_child(this.graph);

        this.subtitle = new St.Label({text: ' '});
        this.subtitle.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        box.add_child(this._line('tuxmonitor-card-subtitle', this.subtitle, subtitleIcon));
    }

    // A line of text with an optional picture before it. An arrow typed as
    // text makes the line taller in fonts that don't have one, and the card
    // no longer lines up with the one next to it.
    _line(styleClass, label, gicon) {
        const line = new St.BoxLayout({style_class: `tuxmonitor-card-line ${styleClass}`});
        if (gicon)
            line.add_child(new St.Icon({gicon, style_class: 'tuxmonitor-card-arrow', y_align: Clutter.ActorAlign.CENTER}));
        line.add_child(label);
        return line;
    }
});

/* ------------------------------------------------------------------ */
/* Indicator                                                          */
/* ------------------------------------------------------------------ */

const TuxMonitorIndicator = GObject.registerClass(
class TuxMonitorIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.5, 'TuxMonitor', false);
        this._ext = ext;
        this._settings = ext.getSettings();
        this._stats = new StatsReader();
        this._timer = 0;
        this._firstProcsTimer = 0;
        this._quitId = 0;
        this._ticks = 0;
        this._lastTime = 0;
        this._root = this._stats.rootUsage();
        this._watches = {temperature: new Watch(), cpu: new Watch()};
        this._alertSource = null;

        this._buildContextMenu();

        // Split left-click (dropdown) from right-click (the menu).
        if (this._clickGesture && Clutter.ClickGesture) {
            // GNOME 49+: replace the stock gesture, which toggles the menu
            // for every mouse button.
            this.remove_action(this._clickGesture);
            this._clickGesture = new Clutter.ClickGesture({recognize_on_press: true});
            this._clickGesture.connect('recognize', gesture => {
                const button = gesture.get_button();
                if (button === Clutter.BUTTON_SECONDARY) {
                    this.menu.close();
                    this._contextMenu.toggle();
                } else if (button === Clutter.BUTTON_PRIMARY) {
                    this.menu.toggle();
                }
            });
            this.add_action(this._clickGesture);
        } else {
            // Older shells toggle the menu in vfunc_event; 'event' handlers
            // run first, so stopping right-click here keeps the menu closed.
            this.connect('event', (_actor, event) => {
                if (event.type() === Clutter.EventType.BUTTON_PRESS &&
                    event.get_button() === Clutter.BUTTON_SECONDARY) {
                    this.menu.close();
                    this._contextMenu.toggle();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            });
        }

        // While one menu is open, its grab gets the clicks: a click on the
        // widget with the other button switches to the other menu at once.
        const switchOnClick = (menu, button, other) => menu.actor.connect('captured-event', (_actor, event) => {
            if (event.type() !== Clutter.EventType.BUTTON_PRESS || event.get_button() !== button ||
                !this.contains(global.stage.get_event_actor(event)))
                return Clutter.EVENT_PROPAGATE;
            menu.close(BoxPointer.PopupAnimation.NONE);
            other.open(BoxPointer.PopupAnimation.FULL);
            return Clutter.EVENT_STOP;
        });
        switchOnClick(this.menu, Clutter.BUTTON_SECONDARY, this._contextMenu);
        switchOnClick(this._contextMenu, Clutter.BUTTON_PRIMARY, this.menu);

        // The Menu key or Shift+F10 opens the menu from the keyboard.
        this.connect('key-press-event', (_actor, event) => {
            const symbol = event.get_key_symbol();
            const shift = (event.get_state() & Clutter.ModifierType.SHIFT_MASK) !== 0;
            if (symbol !== Clutter.KEY_Menu && !(shift && symbol === Clutter.KEY_F10))
                return Clutter.EVENT_PROPAGATE;
            this.menu.close();
            this._contextMenu.open(BoxPointer.PopupAnimation.FULL);
            this._contextMenu.actor.navigate_focus(null, St.DirectionType.TAB_FORWARD, false);
            return Clutter.EVENT_STOP;
        });

        const icon = name => Gio.icon_new_for_string(`${ext.path}/icons/${name}-symbolic.svg`);
        this._icons = {
            cpu: icon('tuxmonitor-cpu'),
            memory: icon('tuxmonitor-memory'),
            gpu: icon('tuxmonitor-gpu'),
            network: icon('tuxmonitor-network'),
            storage: icon('tuxmonitor-storage'),
            sensors: icon('tuxmonitor-sensors'),
            pulse: icon('tuxmonitor-pulse'),
            down: icon('tuxmonitor-down'),
            up: icon('tuxmonitor-up'),
        };

        this._hist = {
            cpu: new History(60),
            memory: new History(60),
            gpu: new History(60),
            down: new History(60),
            up: new History(60),
            read: new History(60),
            write: new History(60),
            temp: new History(60),
        };

        // Panel graphs use a shorter window so they stay readable when tiny.
        this._panelHist = {
            cpu: new History(20),
            memory: new History(20),
            gpu: new History(20),
            down: new History(20),
            up: new History(20),
            read: new History(20),
            write: new History(20),
        };

        this._buildPanel();
        this._buildMenu();

        this._settings.connectObject(
            'changed::update-interval', () => this._startTimer(),
            'changed::show-cpu', () => this._applyPanelSettings(),
            'changed::show-memory', () => this._applyPanelSettings(),
            'changed::show-gpu', () => this._applyPanelSettings(),
            'changed::show-network', () => this._applyPanelSettings(),
            'changed::show-disk', () => this._applyPanelSettings(),
            'changed::show-temperature', () => this._applyPanelSettings(),
            'changed::show-icons', () => this._applyPanelSettings(),
            'changed::show-graphs', () => this._applyPanelSettings(),
            'changed::show-top-processes', () => this._applyMenuSettings(),
            'changed::dropdown-style', () => this._applyMenuSettings(),
            'changed::network-unit', () => this._applyUnits(),
            this);

        this.menu.connect('open-state-changed', (_m, open) => {
            this._stopFirstProcsTimer();
            if (open) {
                this._stats.resetProcesses();
                this._root = this._stats.rootUsage();
                this._updateMenu();
                // CPU use is the difference between two readings. Take the
                // second one soon, not at the next refresh.
                this._firstProcsTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
                    this._firstProcsTimer = 0;
                    this._updateProcs();
                    return GLib.SOURCE_REMOVE;
                });
                GLib.Source.set_name_by_id(this._firstProcsTimer, '[tuxmonitor] first process list');
            }
        });

        this._applyUnits();
        this._applyPanelSettings();
        this._applyMenuSettings();
        this._tick();
        this._startTimer();
    }

    /* ---------- construction ---------- */

    _buildContextMenu() {
        // Its own manager: the top bar's would open this menu instead of the
        // dropdown when the pointer moves over the widget from another menu.
        this._contextMenu = new PopupMenu.PopupMenu(this, 0.5, St.Side.TOP);
        this._contextMenu.actor.add_style_class_name('panel-menu');
        this._contextMenuManager = new PopupMenu.PopupMenuManager(this);
        this._contextMenuManager.addMenu(this._contextMenu);
        Main.uiGroup.add_child(this._contextMenu.actor);
        this._contextMenu.actor.hide();
        // Lit up while open, like with the dropdown.
        this._contextMenu.connect('open-state-changed', (_menu, open) => {
            if (open)
                this.add_style_pseudo_class('active');
            else
                this.remove_style_pseudo_class('active');
        });

        this._contextMenu.addAction(_('Open TuxMonitor'), () => this.launchApp());
        this._contextMenu.addAction(_('Processes'), () => this.launchApp('processes'));
        this._contextMenu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._contextMenu.addAction(_('Widget Settings'), () => this._ext.openPreferences());
        this._contextMenu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._contextMenu.addAction(_('Quit TuxMonitor'), () => {
            // Once the click is over: quitting takes down this menu and its
            // items, which GNOME still uses until then.
            this._quitId ||= GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
                this._quitId = 0;
                this._ext.quit();
                return GLib.SOURCE_REMOVE;
            });
        });
    }

    _buildPanel() {
        const P = this._panelHist;
        this._panelBox = new St.BoxLayout({style_class: 'tuxmonitor-panel-box'});
        this._items = {
            cpu: new PanelItem({
                gicon: this._icons.cpu, color: COLORS.cpu,
                series: [{history: P.cpu, color: COLORS.cpu}], max: 100,
                values: [{widest: '100%'}],
            }),
            memory: new PanelItem({
                gicon: this._icons.memory, color: COLORS.memory,
                series: [{history: P.memory, color: COLORS.memory}], max: 100,
                values: [{widest: '100%'}],
            }),
            gpu: new PanelItem({
                gicon: this._icons.gpu, color: COLORS.gpu,
                series: [{history: P.gpu, color: COLORS.gpu}], max: 100,
                values: [{widest: '100%'}],
            }),
            network: new PanelItem({
                gicon: this._icons.network, color: COLORS.down,
                series: [{history: P.down, color: COLORS.down}, {history: P.up, color: COLORS.up}],
                minMax: 20_000, values: [{prefix: '↓', widest: '999MB'}, {prefix: '↑', widest: '999MB'}], labelClass: 'tuxmonitor-panel-label-small',
            }),
            disk: new PanelItem({
                gicon: this._icons.storage, color: COLORS.read,
                series: [{history: P.read, color: COLORS.read}, {history: P.write, color: COLORS.write}],
                minMax: 100_000, values: [{prefix: 'R', widest: '999MB'}, {prefix: 'W', widest: '999MB'}], labelClass: 'tuxmonitor-panel-label-small',
            }),
            temp: new PanelItem({
                gicon: this._icons.sensors, color: COLORS.temp,
                values: [{widest: '100°'}],
            }),
        };
        for (const item of Object.values(this._items))
            this._panelBox.add_child(item);

        // Shown when the user hides every metric, so the button never vanishes.
        this._fallbackIcon = new St.Icon({gicon: this._icons.pulse, style_class: 'system-status-icon'});
        this._panelBox.add_child(this._fallbackIcon);

        this.add_child(this._panelBox);
    }

    _buildMenu() {
        this.menu.box.add_style_class_name('tuxmonitor-menu');
        const H = this._hist;

        // A section, not a menu item: GNOME greys out the text in menu items
        // that can't be clicked.
        const section = new PopupMenu.PopupMenuSection();
        const root = new St.BoxLayout({orientation: VERTICAL, style_class: 'tuxmonitor-root', x_expand: true});
        section.actor.add_child(root);
        this.menu.addMenuItem(section);

        // Header
        const header = new St.BoxLayout({style_class: 'tuxmonitor-header'});
        const titles = new St.BoxLayout({orientation: VERTICAL, x_expand: true});
        titles.add_child(new St.Label({text: GLib.get_host_name(), style_class: 'tuxmonitor-host'}));
        this._uptimeLabel = new St.Label({text: '', style_class: 'tuxmonitor-dim'});
        titles.add_child(this._uptimeLabel);
        header.add_child(titles);
        this._tempChip = new St.Label({text: '', style_class: 'tuxmonitor-chip', y_align: Clutter.ActorAlign.CENTER});
        header.add_child(this._tempChip);
        root.add_child(header);

        // 2×2 cards
        this._cards = {
            cpu: new GlanceCard({
                title: _('CPU'), gicon: this._icons.cpu, color: COLORS.cpu,
                series: [{history: H.cpu, color: COLORS.cpu}], max: 100,
            }),
            memory: new GlanceCard({
                title: _('Memory'), gicon: this._icons.memory, color: COLORS.memory,
                series: [{history: H.memory, color: COLORS.memory}], max: 100,
            }),
            network: new GlanceCard({
                title: _('Network'), gicon: this._icons.network, color: COLORS.down,
                series: [{history: H.down, color: COLORS.down}, {history: H.up, color: COLORS.up}],
                minMax: 50_000, valueIcon: this._icons.down, subtitleIcon: this._icons.up,
            }),
            disk: new GlanceCard({
                title: _('Disk'), gicon: this._icons.storage, color: COLORS.read,
                series: [{history: H.read, color: COLORS.read}, {history: H.write, color: COLORS.write}],
                minMax: 500_000,
            }),
            gpu: new GlanceCard({
                title: _('GPU'), gicon: this._icons.gpu, color: COLORS.gpu,
                series: [{history: H.gpu, color: COLORS.gpu}], max: 100,
            }),
        };
        this._cards.gpu.add_style_class_name('tuxmonitor-card-wide');
        this._cards.gpu.visible = this._stats.hasGpu;
        const pages = {cpu: 'cpu', memory: 'memory', network: 'network', disk: 'storage', gpu: 'gpu'};
        for (const [key, card] of Object.entries(this._cards))
            card.connect('clicked', () => this.launchApp(pages[key]));

        this._linesBox = new St.BoxLayout({orientation: VERTICAL, style_class: 'tuxmonitor-root-section'});
        const row1 = new St.BoxLayout({style_class: 'tuxmonitor-row'});
        row1.add_child(this._cards.cpu);
        row1.add_child(this._cards.memory);
        const row2 = new St.BoxLayout({style_class: 'tuxmonitor-row'});
        row2.add_child(this._cards.network);
        row2.add_child(this._cards.disk);
        this._linesBox.add_child(row1);
        this._linesBox.add_child(row2);
        this._linesBox.add_child(this._cards.gpu);
        root.add_child(this._linesBox);

        // Rings style: four rings like the app's Overview + a network strip
        this._ringsBox = new St.BoxLayout({orientation: VERTICAL, style_class: 'tuxmonitor-root-section'});
        const ringCard = new St.BoxLayout({style_class: 'tuxmonitor-rings-card'});
        this._rings = {
            cpu: new RingTile({title: _('CPU'), color: COLORS.cpu}),
            memory: new RingTile({title: _('Memory'), color: COLORS.memory}),
            gpu: new RingTile({title: _('GPU'), color: COLORS.gpu}),
            disk: new RingTile({title: _('Disk'), color: COLORS.read}),
            temp: new RingTile({title: _('Temp'), color: COLORS.temp}),
        };
        this._rings.gpu.visible = this._stats.hasGpu;
        const ringPages = {cpu: 'cpu', memory: 'memory', gpu: 'gpu', disk: 'storage', temp: 'sensors'};
        for (const [key, tile] of Object.entries(this._rings)) {
            tile.connect('clicked', () => this.launchApp(ringPages[key]));
            ringCard.add_child(tile);
        }
        this._ringsBox.add_child(ringCard);

        const net = new St.Button({style_class: 'tuxmonitor-net-strip', x_expand: true, can_focus: true});
        net.connect('clicked', () => this.launchApp('network'));
        const netBox = new St.BoxLayout({x_expand: true});
        netBox.add_child(new St.Icon({gicon: this._icons.network, style_class: 'tuxmonitor-card-icon', style: `color: ${hex(COLORS.down)};`, y_align: Clutter.ActorAlign.CENTER}));
        netBox.add_child(new St.Label({text: _('Network'), style_class: 'tuxmonitor-card-title tuxmonitor-net-title', x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
        this._netDown = new St.Label({text: '', style_class: 'tuxmonitor-net-value', style: `color: ${hex(COLORS.down)};`, y_align: Clutter.ActorAlign.CENTER});
        this._netUp = new St.Label({text: '', style_class: 'tuxmonitor-net-value', style: `color: ${hex(COLORS.up)};`, y_align: Clutter.ActorAlign.CENTER});
        netBox.add_child(this._netDown);
        netBox.add_child(this._netUp);
        net.set_child(netBox);
        this._ringsBox.add_child(net);
        root.add_child(this._ringsBox);

        // Top processes
        this._procSection = new St.BoxLayout({orientation: VERTICAL, style_class: 'tuxmonitor-procs'});
        const procHeader = new St.BoxLayout({style_class: 'tuxmonitor-procs-header'});
        procHeader.add_child(new St.Label({text: _('Top processes'), style_class: 'tuxmonitor-section-title', x_expand: true}));
        procHeader.add_child(new St.Label({text: _('CPU'), style_class: 'tuxmonitor-dim tuxmonitor-col-cpu'}));
        procHeader.add_child(new St.Label({text: _('Memory'), style_class: 'tuxmonitor-dim tuxmonitor-col-mem'}));
        this._procSection.add_child(procHeader);
        this._procRows = [];
        for (let i = 0; i < 5; i++) {
            const row = new St.BoxLayout({style_class: 'tuxmonitor-proc-row'});
            const name = new St.Label({text: '', style_class: 'tuxmonitor-proc-name', x_expand: true});
            name.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            const barBg = new St.Widget({style_class: 'tuxmonitor-proc-bar-bg', y_align: Clutter.ActorAlign.CENTER});
            const bar = new St.Widget({style_class: 'tuxmonitor-proc-bar'});
            barBg.add_child(bar);
            const cpu = new St.Label({text: '', style_class: 'tuxmonitor-proc-value tuxmonitor-col-cpu'});
            const mem = new St.Label({text: '', style_class: 'tuxmonitor-proc-value tuxmonitor-dim tuxmonitor-col-mem'});
            row.add_child(name);
            row.add_child(barBg);
            row.add_child(cpu);
            row.add_child(mem);
            this._procSection.add_child(row);
            this._procRows.push({row, name, bar, cpu, mem});
        }
        root.add_child(this._procSection);

        // Footer
        const footer = new St.BoxLayout({style_class: 'tuxmonitor-footer'});
        const open = new St.Button({
            style_class: 'tuxmonitor-button tuxmonitor-button-primary',
            label: _('Open TuxMonitor'),
            x_expand: true,
            can_focus: true,
        });
        open.connect('clicked', () => this.launchApp());
        const procs = new St.Button({
            style_class: 'tuxmonitor-button',
            label: _('Processes'),
            x_expand: true,
            can_focus: true,
        });
        procs.connect('clicked', () => this.launchApp('processes'));
        const prefs = new St.Button({
            style_class: 'tuxmonitor-button tuxmonitor-icon-button',
            child: new St.Icon({icon_name: 'emblem-system-symbolic', icon_size: 16}),
            can_focus: true,
            accessible_name: _('Settings'),
        });
        prefs.connect('clicked', () => {
            this.menu.close();
            this._ext.openPreferences();
        });
        footer.add_child(open);
        footer.add_child(procs);
        footer.add_child(prefs);
        root.add_child(footer);
    }

    /* ---------- settings ---------- */

    _applyPanelSettings() {
        const s = this._settings;
        const icons = s.get_boolean('show-icons');
        const graphs = s.get_boolean('show-graphs');
        const vis = {
            cpu: s.get_boolean('show-cpu'),
            memory: s.get_boolean('show-memory'),
            gpu: s.get_boolean('show-gpu'),
            network: s.get_boolean('show-network'),
            disk: s.get_boolean('show-disk'),
            temp: s.get_boolean('show-temperature'),
        };
        for (const [key, item] of Object.entries(this._items)) {
            item.visible = vis[key];
            item.configure(icons, graphs);
        }
        this._fallbackIcon.visible = !Object.values(vis).some(Boolean);
        this._updatePanel();
    }

    // Network speeds in bytes (MB/s) or bits (Mb/s).
    _applyUnits() {
        this._netBits = this._settings.get_string('network-unit') === 'bits';
        this._updatePanel();
        if (this.menu.isOpen)
            this._updateMenu();
    }

    _applyMenuSettings() {
        this._procSection.visible = this._settings.get_boolean('show-top-processes');
        const rings = this._settings.get_string('dropdown-style') === 'rings';
        this._ringsBox.visible = rings;
        this._linesBox.visible = !rings;
        if (this.menu.isOpen)
            this._updateMenu();
    }

    /* ---------- timer ---------- */

    _startTimer() {
        if (this._timer)
            GLib.source_remove(this._timer);
        const ms = Math.round(this._settings.get_double('update-interval') * 1000);
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._tick();
            return GLib.SOURCE_CONTINUE;
        });
        GLib.Source.set_name_by_id(this._timer, '[tuxmonitor] tick');
    }

    _tick() {
        const now = GLib.get_monotonic_time() / 1e6;
        const dt = this._lastTime ? now - this._lastTime : 0;
        this._lastTime = now;
        this._ticks++;

        const s = this._stats;
        this._cpu = s.cpu();
        this._mem = s.memory();
        this._net = s.network(dt);
        this._disk = s.diskIO(dt);
        this._temp = s.temperature();
        this._gpu = s.gpu();

        if (dt > 0) {
            for (const [k, v] of [
                ['cpu', this._cpu], ['memory', this._mem.percent],
                ['down', this._net.down], ['up', this._net.up],
                ['read', this._disk.read], ['write', this._disk.write],
            ]) {
                this._hist[k].push(v);
                this._panelHist[k].push(v);
            }
            if (this._temp !== null)
                this._hist.temp.push(this._temp);
            if (this._gpu !== null) {
                this._hist.gpu.push(this._gpu);
                this._panelHist.gpu.push(this._gpu);
            }
        }

        this._checkAlerts(now);
        this._updatePanel();
        if (this.menu.isOpen) {
            if (this._ticks % 5 === 0)
                this._root = s.rootUsage();
            this._updateMenu();
        }
    }

    /* ---------- rendering ---------- */

    _updatePanel() {
        if (this._cpu === undefined)
            return;
        const it = this._items;
        it.cpu.set(`${Math.round(this._cpu)}%`);
        it.memory.set(`${Math.round(this._mem.percent)}%`);
        it.gpu.set(this._gpu === null ? 'n/a' : `${Math.round(this._gpu)}%`);
        const bits = this._netBits;
        it.network.set(formatRateCompact(this._net.down, bits), formatRateCompact(this._net.up, bits));
        it.disk.set(formatRateCompact(this._disk.read), formatRateCompact(this._disk.write));
        if (this._temp !== null) {
            it.temp.set(`${Math.round(this._temp)}°`);
            it.temp.icon.style = `color: ${tempColor(this._temp)};`;
        } else {
            it.temp.set('n/a');
        }
        for (const item of Object.values(it)) {
            if (item.visible && item.graph.visible)
                item.graph.queue_repaint();
        }
    }

    _updateMenu() {
        if (this._cpu === undefined)
            return;
        const s = this._stats;
        const c = this._cards;

        this._uptimeLabel.text = _('Up %s · load %s').format(
            formatDuration(s.uptime()),
            s.loadAvg().map(v => v.toFixed(2)).join('  '));

        // The rings already include the temperature.
        if (this._temp !== null && !this._ringsBox.visible) {
            this._tempChip.visible = true;
            this._tempChip.text = `${Math.round(this._temp)} °C`;
            this._tempChip.style = `color: ${tempColor(this._temp)};`;
        } else {
            this._tempChip.visible = false;
        }

        const freq = s.frequency();
        const gpu = this._gpu === null ? null : s.gpuDetails();
        if (this._ringsBox.visible) {
            const R = this._rings;
            R.cpu.set(this._cpu / 100, `${Math.round(this._cpu)}%`,
                freq ? `${freq.toFixed(2)} GHz` : _('%d threads').format(s.ncpu));
            R.memory.set(this._mem.percent / 100, `${Math.round(this._mem.percent)}%`,
                `${formatBytes(this._mem.used, 1)} / ${formatBytes(this._mem.total, 0)}`);
            if (this._gpu !== null)
                R.gpu.set(this._gpu / 100, `${Math.round(this._gpu)}%`, gpu?.clock ? formatClock(gpu.clock) : ' ');
            R.disk.set(this._root.percent / 100, `${Math.round(this._root.percent)}%`,
                _('%s free').format(formatBytes(this._root.free, 0)));
            if (this._temp !== null) {
                R.temp.set(Math.min(1, this._temp / 100), `${Math.round(this._temp)}°`, _('CPU'),
                    rgbOf(tempColor(this._temp)));
            } else {
                R.temp.set(0, 'n/a', _('no sensor'));
            }
            this._netDown.text = `↓ ${formatRate(this._net.down, this._netBits)}`;
            this._netUp.text = `↑ ${formatRate(this._net.up, this._netBits)}`;
        }

        c.cpu.value.text = `${Math.round(this._cpu)}%`;
        c.cpu.subtitle.text = freq
            ? _('%d threads · %s GHz').format(s.ncpu, freq.toFixed(2))
            : _('%d threads').format(s.ncpu);

        c.memory.value.text = `${Math.round(this._mem.percent)}%`;
        c.memory.subtitle.text = _('%s of %s').format(formatBytes(this._mem.used), formatBytes(this._mem.total));

        c.network.value.text = formatRate(this._net.down, this._netBits);
        c.network.subtitle.text = formatRate(this._net.up, this._netBits);

        if (this._gpu !== null) {
            c.gpu.value.text = `${Math.round(this._gpu)}%`;
            const parts = [];
            if (gpu?.total)
                parts.push(_('video memory %s of %s').format(formatBytes(gpu.used), formatBytes(gpu.total)));
            if (gpu?.clock)
                parts.push(formatClock(gpu.clock));
            c.gpu.subtitle.text = parts.join(' · ') || ' ';
        }

        c.disk.value.text = `${Math.round(this._root.percent)}%`;
        c.disk.subtitle.text = `R ${formatRate(this._disk.read)} · W ${formatRate(this._disk.write)}`;

        if (this._linesBox.visible) {
            for (const card of Object.values(c))
                card.graph.queue_repaint();
        }

        this._updateProcs();
    }

    _updateProcs() {
        if (!this._procSection.visible)
            return;
        const top = this._stats.topProcesses(5);
        this._procRows.forEach((r, i) => {
            const p = top[i];
            r.row.opacity = p ? 255 : 0;
            if (!p)
                return;
            r.name.text = p.name;
            r.cpu.text = `${p.cpu.toFixed(1)}%`;
            r.mem.text = formatBytes(p.rss, 0);
            r.bar.width = Math.max(2, Math.round(Math.min(100, p.cpu) / 100 * 48));
        });
    }

    _stopFirstProcsTimer() {
        if (this._firstProcsTimer) {
            GLib.source_remove(this._firstProcsTimer);
            this._firstProcsTimer = 0;
        }
    }

    /* ---------- alerts ---------- */

    _checkAlerts(now) {
        const s = this._settings;
        for (const [key, value, margin] of [['temperature', this._temp, 5], ['cpu', this._cpu, 10]]) {
            const watch = this._watches[key];
            if (!s.get_boolean(`alert-${key}`)) {
                watch.reset();
                continue;
            }
            const limit = s.get_int(`alert-${key}-limit`);
            const seconds = s.get_int(`alert-${key}-seconds`);
            const event = watch.update(value, {limit, seconds, margin}, now);
            // A first reading of the processes, so the alert can say which
            // one was busiest while the reading was high.
            if (event === 'started')
                this._stats.topProcesses(5);
            else if (event === 'alert')
                this._sendAlert(key, value, limit, seconds);
        }
    }

    _sendAlert(key, value, limit, seconds) {
        const minutes = seconds / 60;
        const time = Number.isInteger(minutes)
            ? ngettext('%d minute', '%d minutes', minutes).format(minutes)
            : ngettext('%d second', '%d seconds', seconds).format(seconds);
        const hot = key === 'temperature';
        const title = hot
            ? _('CPU temperature is %d °C').format(Math.round(value))
            : _('CPU is %d%% busy').format(Math.round(value));
        let body = hot
            ? _('It has been %d °C or hotter for %s.').format(limit, time)
            : _('It has been %d%% busy or more for %s.').format(limit, time);
        const top = this._stats.topProcesses(5)[0];
        if (top && top.cpu >= 1)
            body += ` ${_('Busiest program: %s.').format(top.name)}`;

        if (!this._alertSource) {
            this._alertSource = new MessageTray.Source({title: _('TuxMonitor'), icon: this._icons.pulse});
            this._alertSource.connect('destroy', () => {
                this._alertSource = null;
            });
            Main.messageTray.add(this._alertSource);
        }
        const notification = new MessageTray.Notification({
            source: this._alertSource, title, body,
            gicon: hot ? this._icons.sensors : this._icons.cpu,
            urgency: MessageTray.Urgency.HIGH,
        });
        notification.connect('activated', () => {
            // As GNOME's own notifications do when clicked
            Main.overview.hide();
            Main.panel.closeCalendar();
            this.launchApp(hot ? 'sensors' : 'cpu');
        });
        this._alertSource.addNotification(notification);
    }

    /* ---------- app launch ---------- */

    launchApp(page = null) {
        this.menu.close();
        const home = GLib.get_home_dir();
        const candidates = [
            `${home}/.local/bin/tuxmonitor`,
            '/usr/local/bin/tuxmonitor',
            '/usr/bin/tuxmonitor',
            GLib.find_program_in_path('tuxmonitor'),
        ];
        const bin = candidates.find(p => p && GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE));
        let appInfo = null;
        if (bin) {
            // Quoted for the command line; % would start a field code.
            const args = page ? [bin, '--page', page] : [bin];
            const commandLine = args.map(a => GLib.shell_quote(a).replaceAll('%', '%%')).join(' ');
            appInfo = Gio.AppInfo.create_from_commandline(commandLine, 'TuxMonitor',
                Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION);
        } else {
            appInfo = Gio.DesktopAppInfo.new(`${APP_ID}.desktop`);
        }
        if (!appInfo) {
            Main.notify(_('TuxMonitor'), _('The TuxMonitor app isn’t installed. Get it from github.com/Rick8509/TuxMonitor'));
            return;
        }
        // The launch context hands the app an activation token. Without it,
        // Wayland won't let an open TuxMonitor window come to the front (or
        // back from minimized), and GNOME only says that it's ready.
        try {
            appInfo.launch([], global.create_app_launch_context(global.get_current_time(), -1));
        } catch (e) {
            Main.notify(_('TuxMonitor'), _('Could not open the app: %s').format(e.message));
        }
    }

    // Runs on the 'destroy' signal. A destroy() override would be skipped
    // when GNOME takes the top bar down itself (at logout or shutdown), and
    // the timer would keep updating widgets that no longer exist.
    _onDestroy() {
        if (this._timer) {
            GLib.source_remove(this._timer);
            this._timer = 0;
        }
        this._stopFirstProcsTimer();
        if (this._quitId) {
            GLib.source_remove(this._quitId);
            this._quitId = 0;
        }
        this._alertSource?.destroy();
        this._contextMenu.destroy();
        this._settings.disconnectObject(this);
        super._onDestroy();
    }
});

/* ------------------------------------------------------------------ */
/* Extension entry point                                              */
/* ------------------------------------------------------------------ */

export default class TuxMonitorExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._settings.connectObject(
            'changed::panel-position', () => this._recreate(),
            'changed::panel-index', () => this._recreate(),
            'changed::hidden', () => this._sync(),
            this);
        // After "Quit TuxMonitor", opening the app brings the widget back.
        // GNOME says when the app starts and stops; nothing is polled.
        this._appRunning = false;
        this._appWatch = Gio.bus_watch_name(Gio.BusType.SESSION, APP_ID,
            Gio.BusNameWatcherFlags.NONE,
            () => {
                this._appRunning = true;
                if (this._settings.get_boolean('hidden'))
                    this._settings.set_boolean('hidden', false);
            },
            () => {
                this._appRunning = false;
            });
        this._sync();
    }

    disable() {
        if (this._appWatch) {
            Gio.bus_unwatch_name(this._appWatch);
            this._appWatch = 0;
        }
        this._settings?.disconnectObject(this);
        this._indicator?.destroy();
        this._indicator = null;
        this._settings = null;
    }

    // "Quit TuxMonitor": take the widget out of the top bar (it stops all its
    // work) and close the app if it's open.
    quit() {
        this._settings.set_boolean('hidden', true);
        if (!this._appRunning)
            return;
        Gio.DBus.session.call(APP_ID, APP_PATH, 'org.gtk.Actions', 'Activate',
            new GLib.Variant('(sava{sv})', ['quit', [], {}]),
            null, Gio.DBusCallFlags.NONE, -1, null, (connection, result) => {
                try {
                    connection.call_finish(result);
                } catch (e) {
                    console.warn(`TuxMonitor: couldn't close the app: ${e.message}`);
                }
            });
    }

    // Shown, unless "Quit TuxMonitor" hid it.
    _sync() {
        if (this._settings.get_boolean('hidden')) {
            this._indicator?.destroy();
            this._indicator = null;
        } else if (!this._indicator) {
            this._create();
        }
    }

    _create() {
        const indicator = this._indicator = new TuxMonitorIndicator(this);
        // Forget it if GNOME takes it down itself.
        indicator.connect('destroy', () => {
            if (this._indicator === indicator)
                this._indicator = null;
        });
        const position = this._settings.get_string('panel-position');
        let index = this._settings.get_int('panel-index');
        // On the left, the Activities button stays first.
        const activities = Main.panel.statusArea.activities?.container;
        if (position === 'left' && index >= 0 && activities?.get_parent() === Main.panel._leftBox)
            index += Main.panel._leftBox.get_children().indexOf(activities) + 1;
        Main.panel.addToStatusArea(this.uuid, this._indicator, index, position);
    }

    _recreate() {
        this._indicator?.destroy();
        this._indicator = null;
        this._sync();
    }
}
