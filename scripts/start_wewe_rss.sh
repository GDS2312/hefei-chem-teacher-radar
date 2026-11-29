#!/bin/bash
# 一键启动本地 WeWe-RSS（端口 4000，授权码 hefei-chem-radar）
set -e
PROJECT_DIR="/Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar"
cd "$PROJECT_DIR/wewe-rss"

if ! docker info >/dev/null 2>&1; then
  echo "Docker 未运行，正在拉起 Docker Desktop..."
  open -a Docker
  for i in $(seq 1 30); do
    sleep 2
    if docker info >/dev/null 2>&1; then
      break
    fi
  done
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker 仍未就绪，请等待 Docker Desktop 启动完成后重试。"
  exit 1
fi

docker compose up -d
echo ""
echo "WeWe-RSS 已启动！"
echo "1. 浏览器打开：http://127.0.0.1:4000"
echo "2. 输入授权码：hefei-chem-radar"
echo "3. 点击「账号管理」->「添加账号」，用微信扫码登录微信读书"
echo "4. 点击「公众号源」->「添加」，依次粘贴指南里的 10 个公众号任意一篇文章链接即可完成订阅。"
open "http://127.0.0.1:4000"
