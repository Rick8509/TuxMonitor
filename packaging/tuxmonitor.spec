# The .rpm package. packaging/build.sh fills in the version and puts the files
# in place first; this only describes the package.
Name:           tuxmonitor
Version:        %{pkg_version}
Release:        1
Summary:        Live system monitor for the GNOME top bar, with a full app
License:        GPL-3.0-or-later
URL:            https://github.com/Rick8509/TuxMonitor
BuildArch:      noarch

Requires:       python3
Requires:       python3-gobject
Requires:       gtk4 >= 4.14
Requires:       libadwaita >= 1.8
Requires:       python3-psutil
# GTK's Python bindings also need cairo's description, which is in this package.
Requires:       gobject-introspection
# Ending other people's processes asks for the password through pkexec.
Recommends:     polkit
Suggests:       gnome-shell >= 48

# Plain Python and JavaScript: nothing to compile, strip or rewrite.
%global __os_install_post %{nil}

%description
TuxMonitor shows CPU, memory, disks, network, temperatures and processes,
updated every second. On GNOME, a widget in the top bar keeps the numbers in
view: click it for a dashboard, right-click it to open the app. The app works
on any desktop.

The top bar widget is installed for everyone on the computer. Log out and back
in, then turn it on in the Extensions app.

%install
cp -a %{stage}/. %{buildroot}/

%files
%{_bindir}/tuxmonitor
%{_datadir}/tuxmonitor/
%{_datadir}/applications/io.github.Rick8509.TuxMonitor.desktop
%{_datadir}/icons/hicolor/scalable/apps/io.github.Rick8509.TuxMonitor.svg
%{_datadir}/metainfo/io.github.Rick8509.TuxMonitor.metainfo.xml
%{_datadir}/gnome-shell/extensions/tuxmonitor@rick8509.github.io/
%{_datadir}/glib-2.0/schemas/org.gnome.shell.extensions.tuxmonitor.gschema.xml
%{_datadir}/licenses/tuxmonitor/LICENSE
