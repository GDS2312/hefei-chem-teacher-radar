#!/bin/bash
# 每日巡检 + 静态站构建 + 自动推送到 GitHub Pages（由 launchd 08:30 / 20:30 调用）
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:/Users/gds/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export HOME="/Users/gds"

PROJECT_DIR="/Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar"
LOG_DIR="$PROJECT_DIR/logs"
mkdir -p "$LOG_DIR"
DAY=$(date +%F)
LOG="$LOG_DIR/$DAY.log"
LOCK="$LOG_DIR/.running"

if [ -f "$LOCK" ] && [ $(( $(date +%s) - $(stat -f %m "$LOCK") )) -lt 1800 ]; then
  echo "$(date '+%F %T') 已有巡检任务在运行，跳过" >> "$LOG"
  exit 0
fi
touch "$LOCK"
trap 'rm -f "$LOCK"' EXIT

echo "===== $(date '+%F %T') 开始每日巡检 =====" >> "$LOG"
cd "$PROJECT_DIR" || exit 1

# 1. 运行采集 + 排雷 + 静态站构建 + Obsidian 同步 + 飞书推送（使用带 Playwright 的 homebrew python3）
/opt/homebrew/bin/python3 src/pipeline.py >> "$LOG" 2>&1
RC=$?
if [ $RC -ne 0 ]; then
  echo "$(date '+%F %T') pipeline 执行失败 (rc=$RC)" >> "$LOG"
  exit $RC
fi

# 2. 若已绑定 GitHub 远程仓库且 docs/ 有更新，则自动推送到 GitHub Pages
if git rev-parse --is-inside-work-tree >/dev/null 2>&1 && git remote get-url origin >/dev/null 2>&1; then
  # 推送 GitHub 时探测本机代理（若开了 Clash）
  for P in 7897 65532 7890; do
    if nc -z 127.0.0.1 $P 2>/dev/null; then
      export HTTP_PROXY="http://127.0.0.1:$P" HTTPS_PROXY="http://127.0.0.1:$P"
      break
    fi
  done
  git add docs/
  if ! git diff --cached --quiet; then
    git commit -m "chore: 每日考情自动更新 ($DAY $(date '+%H:%M'))" >> "$LOG" 2>&1
    git push origin main >> "$LOG" 2>&1 && echo "$(date '+%F %T') GitHub Pages 推送成功" >> "$LOG"
  else
    echo "$(date '+%F %T') docs/ 无变化，跳过 git push" >> "$LOG"
  fi
fi

# 3. 发送 macOS 系统通知
osascript -e 'display notification "合肥高中化学考编雷达已完成今日巡检并更新网页" with title "考编雷达"' >/dev/null 2>&1 || true
echo "===== $(date '+%F %T') 巡检结束 =====" >> "$LOG"
