#!/bin/bash
# 安装 macOS launchd 每日 08:30 和 20:30 自动巡检任务
set -e
PLIST="$HOME/Library/LaunchAgents/com.gds.hefei-chem-radar.plist"
SCRIPT="/Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar/scripts/run_daily.sh"
LOG_DIR="/Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar/logs"
mkdir -p "$LOG_DIR"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.gds.hefei-chem-radar</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${SCRIPT}</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict>
      <key>Hour</key>
      <integer>8</integer>
      <key>Minute</key>
      <integer>30</integer>
    </dict>
    <dict>
      <key>Hour</key>
      <integer>20</integer>
      <key>Minute</key>
      <integer>30</integer>
    </dict>
  </array>
  <key>StandardOutPath</key>
  <string>${LOG_DIR}/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>${LOG_DIR}/launchd.err.log</string>
  <key>RunAtLoad</key>
  <false/>
</dict>
</plist>
EOF

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "已安装并启用 launchd 定时任务：com.gds.hefei-chem-radar（每日 08:30 与 20:30）"
launchctl list | grep hefei-chem-radar || true
