Name:           texture-pack-merger
Version:        %{?app_version}%{!?app_version:0.1.0}
Release:        1%{?dist}
Summary:        Pick textures from several Minecraft resource packs and make one pack
License:        GPL-3.0-or-later
URL:            https://github.com/MCOperatingSystem/texture-pack-merger
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  desktop-file-utils
Requires:       python3
Requires:       python3-pyqt6

%description
Load several Minecraft resource packs, see their textures side by side, pick
which pack each texture comes from, and make one pack out of them, straight
into a Minecraft instance if you like.

%prep
%autosetup

%build

%install
packaging/install.sh %{buildroot} %{version}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/texture-pack-merger.desktop

%files
%license LICENSE
%doc README.md
%{_bindir}/texture-pack-merger
%{_prefix}/lib/texture-pack-merger/
%{_datadir}/applications/texture-pack-merger.desktop
%{_datadir}/texture-pack-merger/
