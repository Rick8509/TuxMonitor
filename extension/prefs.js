// SPDX-License-Identifier: GPL-3.0-or-later
import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences, gettext as _} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class TuxMonitorPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(560, 720);
        window._settings = settings; // keep alive with the window

        const page = new Adw.PreferencesPage({
            title: _('General'),
            icon_name: 'preferences-system-symbolic',
        });
        window.add(page);

        // --- Top bar metrics ---
        const metrics = new Adw.PreferencesGroup({
            title: _('Top Bar'),
            description: _('Choose what is shown in the top bar indicator.'),
        });
        page.add(metrics);

        const addSwitch = (group, key, title, subtitle = '', flags = Gio.SettingsBindFlags.DEFAULT) => {
            const row = new Adw.SwitchRow({title, subtitle});
            settings.bind(key, row, 'active', flags);
            group.add(row);
            return row;
        };

        // Off after "Quit TuxMonitor" in the widget's right-click menu.
        addSwitch(metrics, 'hidden', _('Show in top bar'),
            _('Turned off by Quit TuxMonitor. Opening the TuxMonitor app turns it back on.'),
            Gio.SettingsBindFlags.INVERT_BOOLEAN);

        addSwitch(metrics, 'show-cpu', _('CPU usage'));
        addSwitch(metrics, 'show-memory', _('Memory usage'));
        addSwitch(metrics, 'show-gpu', _('GPU usage'), _('AMD and Intel graphics'));
        addSwitch(metrics, 'show-network', _('Network speed'), _('Download and upload rate'));
        addSwitch(metrics, 'show-disk', _('Disk activity'), _('Read and write rate'));
        addSwitch(metrics, 'show-temperature', _('CPU temperature'));
        addSwitch(metrics, 'show-graphs', _('Mini graphs'), _('Tiny live graphs next to each value'));

        // --- Dropdown ---
        const dropdown = new Adw.PreferencesGroup({
            title: _('Dropdown'),
            description: _('The live dashboard shown when you left-click the indicator.'),
        });
        page.add(dropdown);
        const styles = ['rings', 'lines'];
        const styleRow = new Adw.ComboRow({
            title: _('Graph style'),
            subtitle: _('Usage rings or history line graphs'),
            model: Gtk.StringList.new([_('Rings'), _('Line graphs')]),
        });
        styleRow.selected = Math.max(0, styles.indexOf(settings.get_string('dropdown-style')));
        styleRow.connect('notify::selected', () =>
            settings.set_string('dropdown-style', styles[styleRow.selected]));
        dropdown.add(styleRow);
        addSwitch(dropdown, 'show-top-processes', _('Top processes'));

        // --- Alerts ---
        const alerts = new Adw.PreferencesGroup({
            title: _('Alerts'),
            description: _('A notification when the CPU stays hot or busy. Click it to open the app.'),
        });
        page.add(alerts);
        const addAlert = (key, title, subtitle, unit, lower, upper, step) => {
            const row = new Adw.ExpanderRow({title, subtitle, show_enable_switch: true});
            settings.bind(`alert-${key}`, row, 'enable-expansion', Gio.SettingsBindFlags.DEFAULT);
            const limitRow = new Adw.SpinRow({
                title: _('Alert at'), subtitle: unit,
                adjustment: new Gtk.Adjustment({lower, upper, step_increment: step, page_increment: step * 5}),
            });
            settings.bind(`alert-${key}-limit`, limitRow, 'value', Gio.SettingsBindFlags.DEFAULT);
            const timeRow = new Adw.SpinRow({
                title: _('After'), subtitle: _('Seconds at or above that'),
                adjustment: new Gtk.Adjustment({lower: 5, upper: 600, step_increment: 5, page_increment: 30}),
            });
            settings.bind(`alert-${key}-seconds`, timeRow, 'value', Gio.SettingsBindFlags.DEFAULT);
            row.add_row(limitRow);
            row.add_row(timeRow);
            alerts.add(row);
        };
        addAlert('temperature', _('Hot CPU'), _('When the CPU temperature stays high'), _('°C'), 50, 110, 1);
        addAlert('cpu', _('Busy CPU'), _('When the CPU stays busy, which is normal while compiling or gaming'),
            _('% busy'), 10, 100, 5);

        // --- Appearance ---
        const look = new Adw.PreferencesGroup({title: _('Appearance')});
        page.add(look);
        addSwitch(look, 'show-icons', _('Icons'));

        const units = ['bytes', 'bits'];
        const unitRow = new Adw.ComboRow({
            title: _('Network speed'),
            subtitle: _('In bytes per second, as GNOME shows it, or in bits, as internet providers write it'),
            model: Gtk.StringList.new([_('Bytes (MB/s)'), _('Bits (Mb/s)')]),
        });
        unitRow.selected = Math.max(0, units.indexOf(settings.get_string('network-unit')));
        unitRow.connect('notify::selected', () =>
            settings.set_string('network-unit', units[unitRow.selected]));
        look.add(unitRow);

        const positions = ['left', 'center', 'right'];
        const posRow = new Adw.ComboRow({
            title: _('Position'),
            subtitle: _('Section of the top bar'),
            model: Gtk.StringList.new([_('Left'), _('Center'), _('Right')]),
        });
        posRow.selected = Math.max(0, positions.indexOf(settings.get_string('panel-position')));
        posRow.connect('notify::selected', () =>
            settings.set_string('panel-position', positions[posRow.selected]));
        look.add(posRow);

        const indexRow = new Adw.SpinRow({
            title: _('Order'),
            subtitle: _('Index inside the section (0 = first, -1 = last). On the left, Activities stays first.'),
            adjustment: new Gtk.Adjustment({lower: -1, upper: 20, step_increment: 1}),
        });
        settings.bind('panel-index', indexRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        look.add(indexRow);

        // --- Behaviour ---
        const behaviour = new Adw.PreferencesGroup({title: _('Behaviour')});
        page.add(behaviour);
        const intervalRow = new Adw.SpinRow({
            title: _('Refresh interval'),
            subtitle: _('Seconds between updates'),
            digits: 1,
            adjustment: new Gtk.Adjustment({lower: 0.5, upper: 10, step_increment: 0.5, page_increment: 1}),
        });
        settings.bind('update-interval', intervalRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        behaviour.add(intervalRow);

        const tips = new Adw.PreferencesGroup({
            title: _('Tips'),
            description: _('Left-click the indicator for the live dashboard, and click any card in it to open that page in the TuxMonitor app. Right-click the indicator for a menu: open the app, these settings, or quit.'),
        });
        page.add(tips);
    }
}
