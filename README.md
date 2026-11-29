# 合肥高中化学考编每日情报雷达

> 为高中化学教师编（本科应用化学 `070302` + 硕士物理化学 `070304` + 高中化学教资）量身定制的每日自动采集、专业排雷、舒适度评级与静态站发布系统。

## 快速使用

### 1. 日常自动运行
已通过 macOS `launchd`（`com.gds.hefei-chem-radar`）配置为每天 **08:30** 与 **20:30** 自动执行：
- 抓取 T1 市/省/区县官网 + 自动下载解析 `.xlsx`/`.docx` 岗位表附件
- 抓取 T2 微信公众号（WeWe-RSS 精准盯 10 个核心号 + `opencli` 兜底）
- 抓取 T3 垂直汇总网交叉防漏
- 自动执行专业代码排雷、舒适度星级评级、红/黄/蓝灯分级
- 重新生成静态网站 `docs/index.html` 并自动推送到 GitHub Pages
- 同步当日考情日报至 Obsidian：`个人生活系统/合肥教师考编/每日考情/`
- 若发现新的 🔴 红灯重要公告或信源异常，立即推送飞书群卡片

### 2. 手动运行一次
```bash
bash /Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar/scripts/run_daily.sh
```

### 3. 开启 WeWe-RSS 精准订阅 10 个核心公众号（推荐，15-60 分钟准实时）
```bash
bash /Users/gds/Desktop/antigravitu_project/hefei-chem-teacher-radar/scripts/start_wewe_rss.sh
```
浏览器打开 `http://127.0.0.1:4000`：
1. 输入授权码：`hefei-chem-radar`
2. 「账号管理」→「添加账号」，用微信扫码登录微信读书
3. 「公众号源」→「添加」，依次粘贴以下 10 个公众号的任意一篇文章链接：
   - 官方/必盯：`合肥市教育局发布`、`安徽省教育厅`、`合肥发布`、`合肥本地宝`、`安徽教师招考网`
   - 考情/数据：`正说教师`、`师出教育`、`合肥华图教师`、`安徽中公教师考试`、`山香教招总部`

### 4. 配置飞书群红灯推送（建好群后随时接入）
1. 在飞书新建一个群（拉入你和老婆），群设置 → 群机器人 → 添加「自定义机器人」→ 复制 Webhook 地址。
2. 复制 `.env.example` 为 `.env`，填入：
   ```env
   FEISHU_WEBHOOK_URL=你的飞书Webhook地址
   ```
3. 下次巡检发现新红灯公告时会自动推送交互卡片（未配置前，卡片预览保存在 `data/feishu_preview.json`）。

### 5. 每年 5 月下旬报名季：切换“报名冲刺模式”
修改 `.env` 中的 `RADAR_MODE=sprint`，并将 `launchd` 时间改为 `11:15` 与 `17:15`（紧跟官网 11:00 / 17:00 每日两次报名人数统计）。
