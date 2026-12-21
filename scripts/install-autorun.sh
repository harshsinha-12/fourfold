#!/bin/bash
# Run the paper test every day at 08:30 and 21:00 on this Mac. Remove with: install-autorun.sh remove
set -e
label=com.fourfold.daily
plist="$HOME/Library/LaunchAgents/$label.plist"
script="$(cd "$(dirname "$0")" && pwd)/autorun.sh"
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
if [ "$1" = remove ]; then rm -f "$plist"; echo "Removed $label"; exit 0; fi
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$script</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>30</integer></dict>
    <dict><key>Hour</key><integer>21</integer><key>Minute</key><integer>0</integer></dict>
  </array>
</dict></plist>
PLIST
plutil -lint "$plist"
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "Installed $label"
