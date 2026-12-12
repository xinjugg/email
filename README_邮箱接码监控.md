# 邮箱接码监控（网页版 + 命令行版 + Telegram 版）

三个版本各自独立成文件夹，按需取用：

```
email-code-monitor\
├── cli\                       命令行版
│   ├── email_code_monitor.py  主脚本（接码引擎，Telegram 版也复用它）
│   └── run_monitor.bat        启动器（拖 txt 进去）
│
├── web\                       网页版（源文件）
│   ├── email_monitor.html     单文件网页，双击即用
│   ├── open_monitor.bat       启动器（直接打开 / 起本地服务器）
│   ├── start_lan.bat          局域网共享（其他设备也能访问）
│   ├── serve_lan.py           局域网服务器本体（自动找空闲端口）
│   └── allow_firewall.bat     一次性放行防火墙端口（需管理员）
│
├── docs\                       GitHub Pages 部署目录（自动生成，勿手改）
│   ├── index.html              = web\email_monitor.html
│   └── email_monitor.html      = web\email_monitor.html
│
├── telegram\                  Telegram Bot 版
│   ├── telegram_bot.py        机器人主程序
│   ├── bot_config.example.json  配置模板（复制成 bot_config.json 再填 token）
│   ├── bot_config.json        token 与权限配置（本地私有，不进 Git）
│   ├── start_bot.bat          启动器
│   └── bot_results\           导出结果（自动生成）
│
├── deploy\                    服务器部署（Docker）
│   ├── Dockerfile.web         nginx 静态站镜像
│   ├── Dockerfile.bot         Telegram Bot 镜像
│   ├── web-nginx.conf         容器内 nginx 配置
│   ├── nginx-host.conf        宿主机 Nginx 反代样例
│   ├── deploy.sh              一键部署脚本
│   └── README_服务器部署.md    详细部署步骤
│
├── docker-compose.yml         编排 web + bot 两个容器
├── .dockerignore              避免敏感文件进镜像
├── sync_docs.bat              把 web 的 HTML 同步到 docs（供 Pages 部署）
├── sync_to_github.bat         一键同步 docs + 提交 + 推送到 GitHub
├── README_邮箱接码监控.md      本说明
└── .gitignore                 排除 token、结果文件等敏感内容
```

三种用法，接码逻辑完全一致：

| 版本 | 入口 | 说明 |
|---|---|---|
| **Telegram 版** | `telegram\start_bot.bat` | 手机上发账号、点按钮接码、收到验证码自动推送 |
| **网页版** | `web\email_monitor.html` | 双击即用，图形界面，含表格、统计、导出、响铃 |
| **网页版（在线）** | `https://xinjugg.github.io/email/` | GitHub Pages 托管，任何设备浏览器直接打开 |
| 命令行版 | `cli\run_monitor.bat` | 无界面，适合挂机/服务器运行 |

> **关于共用引擎**：Telegram 版内部 import `cli\email_code_monitor.py` 作为接码引擎，
> 全项目只保留这一份，改逻辑只需改 `cli\` 下那一个文件。移动 `telegram\` 目录时
> 保持它与 `cli\` 同级即可；脚本会自动在 `..\cli` 里找，找不到会给出明确提示。

> **关于 docs 目录**：`docs\` 是 GitHub Pages 的发布目录，内容由 `web\email_monitor.html`
> 自动复制生成。**不要直接编辑 docs 里的文件**，改 `web\email_monitor.html` 后运行
> `sync_docs.bat`（或直接跑 `sync_to_github.bat`，它会自动先同步再推送）。

网页版是**单文件、纯离线**的：不需要装任何东西，不需要 Node/Python/服务器，
用浏览器打开就能跑（接口允许跨域，浏览器可直接请求）。

---

## Telegram 版

用你自己在 Telegram 创建的 Bot（直接调用官方 `api.telegram.org`，不经过任何第三方中转）。

### 只需三步

**1. 拿到 token**

在 Telegram 里找 `@BotFather` → 发送 `/newbot` → 起名 → 它会给你一串形如
`123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxx` 的 token。

> 你之前已经建好了 bot，直接在 BotFather 里 `/mybots` → 选中你的 bot → `API Token` 就能看到。

**2. 填进配置**

打开 `telegram\bot_config.json`，把 token 粘到 `"token"` 字段：

```json
{
  "token": "123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "api_base": "https://api.telegram.org",
  "owner_chat_id": null,

  "share_mode": "owner_only",
  "invite_codes": {},
  "users": {},
  "blocked_chat_ids": [],
  "pending_approvals": {},

  "limits": {
    "max_accounts": 50,
    "max_runs_per_day": 10,
    "max_concurrent": 8,
    "min_interval": 2,
    "allow_param_set": false,
    "allow_export": true
  },

  "defaults": { "interval": 5, "workers": 8, "start_at": 1,
                "request_timeout": 20, "max_errors": 0 }
}
```

`owner_chat_id` 保持 `null` 即可——**第一个给机器人发消息的人会自动成为主人**，
之后其他人使用要按分享模式放行。想手动指定就填自己的数字 chat id（发 `/myid` 可查）。

> 里面只有 token 必须手填，其余留默认就行。`share_mode`、`users`、`limits`
> 这些会被 `/share`、`/invite`、`/limits` 命令自动改写，不用手改。

**3. 启动**

双击 `telegram\start_bot.bat`，或命令行运行：

```bat
cd telegram
python telegram_bot.py
```

看到 `已连接：@你的bot` 就成功了。窗口**必须一直开着**（关掉机器人就下线）。

### 在 Telegram 里怎么用

给机器人发 `/start`，它会回一份说明。然后：

1. **导入账号**：直接把 `.txt` 文件发给机器人，或者把账号文本粘进对话框发过去
   ```
   abc@gmail.com----https://api.xxx.com/code?orderId=123
   ```
   机器人会回「已导入 N 个账号」，并弹出两个按钮：`▶ 串行接码` / `▶ 并发接码`。

2. **点按钮开始**。串行模式下会：
   - 逐个邮箱接码
   - **收到验证码立即推送**给你（带响铃提示和验证码大字）
   - 自动切到下一个邮箱
   - 底部常驻 `↷ 跳过当前` / `🔄 重取验证码` / `⏸ 暂停` / `📊 进度` 按钮

3. **看结果**：`/codes` 列出全部验证码，`/export` 直接把 CSV 文件发给你。

4. **暂停后继续**：点 `⏸ 暂停` 会停下当前邮箱但**保留进度**，
   汇总消息里会出现 `▶ 继续接码` 按钮，点一下就能从中断处接着跑。
   如果还有未完成的邮箱，`/status` 会显示「⏸ 已暂停」并提示剩余数量。

5. **重新获取验证码**：已经拿到码的邮箱，后面可能还需要新码。
   接码过程中点底部的 `🔄 重取验证码`，或发 `/refetch` 命令，
   机器人会列出所有「收到过码」的邮箱，点其中一个即可重新获取。

   - **串行模式**：当前邮箱处理完这一步后，任务自动**跳转**到目标邮箱重取；
     取到新码后自动**回到原来的邮箱**继续接码，原进度不丢。
   - **并发模式**：直接加进队列独立跑，不影响其他邮箱。
   - **成功判据**：新码必须与旧码**不同**，而且要**连续两次读到同一个新码**
     才确认成功（避免接口缓存/抖动拿到旧码）。确认后推送新码并覆盖旧码。
   - 也可以直接指定序号：`/refetch 3` 重取第 3 个邮箱。

### 命令一览

| 命令 | 作用 |
|---|---|
| `/start` `/help` | 使用说明 |
| `/run seq` | 串行接码（收到自动下一个） |
| `/run con` | 并发接码（同时轮询） |
| `/status` | 查看进度（当前邮箱、已收/跳过/等待数、用时） |
| `/skip` | 跳过当前邮箱（串行模式） |
| `/stop` | 暂停接码（可随时继续） |
| `/codes` | 列出已收到的验证码 |
| `/refetch` | 列出可重新获取的邮箱（已收到过码的） |
| `/refetch 3` | 直接重新获取第 3 个邮箱的验证码 |
| `/export` | 导出 CSV 结果文件 |
| `/list` | 查看已导入账号及各自状态 |
| `/set 间隔 3` | 轮询间隔（秒） |
| `/set 并发 16` | 并发数 |
| `/set 起始 5` | 串行从第 5 个邮箱开始 |
| `/set 超时 30` | 总时长（分钟，0=不限） |
| `/set 重试 5` | 连续失败几次放弃（0=不放弃） |
| `/clear` | 清空账号 |
| `/myid` | 查看自己的 chat id |

> **关于暂停**：`/stop` 和按钮上的 `⏸ 暂停` 都是**暂停**，不是终止。
> 暂停后当前邮箱会退回「待继续」状态，其余邮箱保持原样；
> 点汇总消息里的 `▶ 继续接码`（或再发 `/run seq`）就会从中断处接着跑，
> 已经收到的验证码、已跳过的账号都不会重来。
> 只有把账号重新导入才会重置。

### 常见问题

- **连不上 / 401**：检查 token 有没有粘全、有没有多余空格；国内网络访问
  `api.telegram.org` 可能需要代理，可把 `api_base` 改成你自己的反代地址。
- **机器人没反应**：确认 `telegram\start_bot.bat` 窗口还开着；看看控制台有没有报错。
- **收不到推送**：先在 Telegram 里给机器人发条消息，确认它能回话。
- **多个人同时用**：每个 chat 有独立的账号列表和运行状态，互不干扰。

---

## 分享给别人用（权限控制）

默认是**只有你自己能用**，任何人都进不来。要让别人也能用，用 `/share` 打开分享。

### 四种分享模式

| 模式 | 命令 | 说明 |
|---|---|---|
| 仅自己用（默认） | `/share owner_only` | 最安全，只有你能操作 |
| 需审批 | `/share approval` | 陌生人发 `/start` 会给你发申请，你 `/approve` 放行 |
| 凭邀请码 | `/share invite` | 只有拿到你生成的邀请码才能进（推荐） |
| 完全公开 | `/share public` | 任何人发 `/start` 都能用受限功能 |

推荐用 `invite`：既能控制谁能进，又能随时收口。

```text
/share invite      切到邀请码模式
/invite 5          生成一个可用 5 次的邀请码
/invite 5 24h      生成 24 小时内有效、可 5 次的邀请码
```

生成后机器人会给你一段邀请码，还有一条 `https://t.me/你的bot?start=码` 的链接。
对方点开链接或把码发给机器人就能进——你手机会收到「新用户通过邀请码加入」的通知。

### 他们能用什么、不能用什么

这是重点。对方加入后**只能**用这些命令：

| 能用 | 功能 |
|---|---|
| `/run seq` `/run con` | 开始接码 |
| `/status` `/skip` `/stop` | 看进度、跳过、停止 |
| `/codes` `/export` | 看验证码、导出自己的 CSV |
| `/list` `/clear` | 管理自己的账号列表 |
| `/myid` `/help` | 看自己的 ID、看帮助 |

**他们绝对不能**（代码里是硬拦截，不是藏起来）：

| 被禁止 | 原因 |
|---|---|
| `/share` | 不能改分享模式 |
| `/invite` | 不能自己造邀请码 |
| `/users` `/ban` `/kick` | 不能看/管其他用户 |
| `/limits` | 不能改任何上限 |
| `/stats` `/broadcast` | 不能看全局或群发 |
| `/set` | 默认不能改参数（可用 `/limits 改参数 on` 放开） |
| 你的数据和会话 | 每人独立 session，看不到别人的账号和验证码 |

越权尝试会被直接拒绝，并在你的服务器日志里记一行「越权拦截」，你也能随时发现。

### 对方的使用上限

加入的人不是无限的，默认每人：

| 限制 | 默认值 | 改法 |
|---|---|---|
| 单次导入账号数 | 50 | `/limits 账号数 50` |
| 每天接码次数 | 10 | `/limits 次数 10`（0=不限） |
| 并发模式下最多线程 | 8 | `/limits 并发 8` |
| 轮询间隔下限 | 2 秒 | `/limits 最短间隔 2` |
| 能否改参数 | 关 | `/limits 改参数 on` |
| 能否导出 CSV | 开 | `/limits 导出 off` |

超过就提示「今天的接码次数已用完」，第二天自动重置。

### 管理命令（只有你能用）

| 命令 | 作用 |
|---|---|
| `/share` | 查看 / 切换分享模式 |
| `/invite [次数] [时长]` | 生成邀请码，如 `/invite 5 24h` |
| `/users` | 用户列表、每人剩余额度、待审批申请 |
| `/approve ID` `/deny ID` | 批准 / 拒绝（approval 模式用） |
| `/ban ID` `/unban ID` | 禁用 / 解禁某人 |
| `/kick ID` | 彻底移除某人及其会话数据 |
| `/limits` | 查看 / 修改普通用户上限 |
| `/stats` | 全局统计（用户数、运行中、累计次数） |
| `/broadcast 内容` | 给所有用户群发通知 |

示例流程：

```text
/share invite        ← 开启邀请制
/invite 5            ← 生成 5 个名额的邀请码
/users               ← 看谁在用、谁还剩多少额度
/ban 123456789       ← 有人捣乱就禁掉
/limits 次数 5       ← 收紧每人每天的接码次数
```

### 安全建议

- **不要用 `public`**，除非你确定只想给一小撮人用又懒得管邀请码。`public` 意味着任何知道你 bot 名字的人都能用。
- 分享出去后定期 `/users` 看一眼，不认识的直接 `/kick`。
- `telegram\bot_config.json` 里有 token 和所有用户信息，**别外传、别提交到 git**。
- 机器人在服务器上跑，别人只能通过命令操作，拿不到你的文件系统。

---

## 网页版

### 打开方式

直接双击 `web\email_monitor.html`，或双击 `web\open_monitor.bat`（可选 1 直接打开 / 2 起本地服务器）。

> 如果浏览器对 `file://` 有限制（个别环境），选 2 用 `http://127.0.0.1:8899` 打开即可。

### 局域网共享（手机/平板/其他电脑使用）

如果想让**同一条 Wi-Fi 下的其他设备**也能用，用局域网模式启动：

1. 双击 `web\start_lan.bat`
2. 窗口会列出本机局域网地址，形如：
   ```
   http://192.168.20.56:8899/email_monitor.html
   ```
3. 在手机/平板/另一台电脑的浏览器里打开这个地址即可

页面上所有功能都能用：导入账号、串行/并发接码、跳过、暂停、重取验证码、导出——
因为整个界面和逻辑都跑在各自设备的浏览器里，只有那个 HTML 文件是从你这台机器下载的。

**端口会自动避开占用**：默认用 8899；如果 8899 已被别的程序（或上次没关干净的残留）
占着，启动器会自动往上找空闲端口（8900、8901…），窗口里会打印实际使用的端口和地址。
**以窗口里显示的 URL 为准**，不要自己拼 8899。

> 端口探测由 `serve_lan.py` 用 Python 自己完成（实际尝试绑定），比批处理里
> 解析 `netstat` 文本可靠得多——尤其不会在 Windows 上把「被占用的端口」误判成空闲。

**手动指定端口**：`start_lan.bat 9000`

> 如果换过端口，防火墙放行时也要带同一个端口：`allow_firewall.bat 8900`

**如果其他设备打不开**（最常见的坑）：Windows 防火墙拦住了。两种解法：

- 启动服务器时如果弹出「允许访问」对话框，勾选 **专用网络** 并允许
- 或者右键 **以管理员身份运行** `web\allow_firewall.bat`，一次性放行端口

放行后可以随时移除：

```bat
netsh advfirewall firewall delete rule name="Email Code Monitor (port 8899)"
```

**⚠️ 安全提示**：局域网模式会让**同一网络下的任何人**都能打开这个页面。但**他们看不到你的数据**
（原因见下一节）。仍然建议只在**你信任的家庭/办公网络**里用，用完关掉那个命令行窗口。

**为什么用 localhost 不行**：`open_monitor.bat` 里的服务器只绑定 `127.0.0.1`，
只有本机能访问；`start_lan.bat` 绑定 `0.0.0.0`，监听所有网卡，局域网才连得进来。

### 每台设备的数据是彼此隔离的

**这是架构本身保证的**，不是靠权限控制：

- 账号列表、验证码、运行状态全部只存在**各自设备的浏览器内存**里
- 页面直接向接码接口发请求，**从不把数据发送给提供网页的那台服务器**
- 那台服务器只做一件事：把同一个 `email_monitor.html` 文件发给每台设备
- 浏览器存储（localStorage）按「设备 + 浏览器」隔离，A 设备写的 B 设备读不到

所以：A 导入的邮箱、A 收到的验证码，B 打开页面后**完全看不到**，B 看到的是一张空表。
每台设备互不干扰，各接各的码。

页面右上角会显示 **`本机 · XXXXXXXX`** —— 这是该设备首次打开时生成的随机标识，
用来让你确认「现在看到的是我自己的会话」。

**同一台电脑被多人共用时**，再加三层保护（都在左侧面板）：

| 选项 | 默认 | 作用 |
|---|---|---|
| 记住账号文本 | **关** | 关闭时账号文本不写入本机存储，刷新后不恢复 |
| 离开时自动清除 | 关 | 勾选后关掉页面即抹掉本机所有数据 |
| 清空按钮 | — | 同时抹掉内存中的账号和本机已保存的数据 |

> 之前版本会把输入框内容无条件存进 localStorage，而且「清空」不会删它——
> 同一台机器换人用，刷新后上一个人的邮箱会重新出现。这个漏洞已修复。

### 界面功能

**左侧 —— 导入与配置**

- 粘贴账号，或点击/拖拽 `.txt` 文件导入（也支持整个页面拖入）
- 自动解析 `邮箱----链接`，格式同命令行版；空行、`#` 注释、重复账号自动处理
- 选择 **串行接码** / **并发接码**
- 参数：轮询间隔、起始邮箱（串行）、并发数（并发）、总时长、请求超时、失败放弃次数

**右侧 —— 运行与结果**

- 实时表格：序号 / 邮箱与链接 / 状态 / 验证码 / 尝试次数 / 到件时间 / 备注 / 操作
- 当前正在接码的那一行会高亮，收到验证码的行会闪绿
- 顶部统计：总数、已收到、手动跳过、等待中、未开始、失败超时
- 底部日志：带时间戳的滚动记录
- 收到验证码时：**响铃** + 弹窗提示 + 状态栏/标签页标题提示

**按钮**

| 按钮 | 作用 |
|---|---|
| ▶ 开始接码 | 开始，串行模式下自动逐个推进 |
| ↷ 跳过当前 | 仅串行模式可用，跳过当前邮箱到下一个（快捷键 `Enter`） |
| 🔄 重取 | 每行的操作列，对**已收到码**的邮箱重新获取一次（见下） |
| ■ 停止 | 立即停止（快捷键 `Esc`） |
| 导出 CSV | 全量明细，UTF-8-BOM，Excel 直接打开 |
| 导出结果 | 仅成功的行，`邮箱----验证码----链接` |
| 复制验证码 | 把已收到的 `邮箱----验证码` 复制到剪贴板 |

**串行模式行为**：从起始邮箱开始 → 收到验证码立即切下一个 → 等待期间可随时
`Enter` 跳过 → 全部处理完自动结束。和命令行版 `-s` 完全一致。

**重新获取验证码**：表格每行「操作」列有 `🔄 重取` 按钮，只有已经收到过验证码的
邮箱才可点（没有码的行是灰的）。适合「这个邮箱后面还需要新验证码」的场景。

- **串行模式运行中**：当前邮箱处理完这一步后，任务自动**跳转**到目标邮箱重取；
  取到新码后自动**回到原来的邮箱**继续接码，原进度不丢。
- **并发模式运行中 / 空闲时**：直接开独立任务处理，不影响其他邮箱。
- **成功判据**：新码必须与旧码**不同**，且**连续两次读到同一个新码**才确认
  （排除接口缓存/抖动拿到旧码）。确认后推送新码、覆盖旧码并更新表格。
- 重取期间按钮显示 `…`，完成后恢复。

**数据持久化**：账号文本、模式、各项参数存在浏览器 localStorage，刷新不丢；
表格运行时结果只在内存中，刷新后需重新开始（导出请用按钮）。

**注意**：响铃需要浏览器允许播放声音；部分浏览器要求先与页面交互一次
（点「开始接码」即满足）。`file://` 下复制走的是兼容方案，也基本可用。

---

## 命令行版

### 两种工作模式

| 模式 | 行为 | 适用场景 |
|---|---|---|
| **串行 `-s`** | 从第一个邮箱开始；收到验证码**自动切到下一个**；等待时按 `Enter` / `s` **手动跳过**当前邮箱，按 `q` 退出 | 一个账号一个账号地接码，最常用 |
| **并发**（默认） | 所有邮箱同时轮询，谁先来收谁的 | 批量一次性收码 |

串行模式的操作键：

- `Enter` 或 `s` —— 跳过当前邮箱，直接接下一个
- `q` —— 停止接码并保存已有结果
- `Ctrl+C` —— 随时中断

> 说明：串行模式下每个邮箱前会显示 `▶ 开始接码 第 N/M 个：邮箱`，收到验证码后
> 自动进入下一个，被跳过的邮箱在结果文件里标记为 `skipped`（备注“手动跳过”）。

串行模式还可用 `--start N` 指定从第几个邮箱开始（例如断点续接）。

## 账号文件格式

每行一个账号，邮箱与链接用 `----` 分隔（也支持空格、逗号、制表符等任意分隔）：

```
rodrigueziuw343@gmail.com----https://api.online-disposablemail.com/api/latest/code?orderId=2128670957729816578
turnerver273@gmail.com----https://api.online-disposablemail.com/api/latest/code?orderId=2128670957729816579
WilcoxGertrudis18@outlook.com----https://b2u.me/dNb8Qk
lieselotteshackle@gmail.com----https://api.okotp.com/api/order/code?orderItemId=2131617281608192000&sign=RWKJh3EQTHdp2yUWg_61e618IuoBWOIlnMTZJynDbDI&parseCode=true
```

空行、`#` 开头的注释行、没解析出邮箱或链接的行会自动跳过并提示。

> **链接可以是短链**（如上例的 `b2u.me`）。服务端会 302 跳到真正的接码接口，
> 脚本和网页都会自动跟随跳转，不用你手动还原成真实地址。
> 这类短链实测会跳 3 次（`b2u.me/xxxx` → `b2u.me/api/...` → `bsh.bhdata.com:30015/...`），
> 最终响应带 `Access-Control-Allow-Origin: *`，所以**网页版也能直接读**，
> 但每轮轮询会多消耗 2 次跳转请求，账号多时建议适当调大轮询间隔。

## 命令行快速开始

先进入 `cli` 目录（脚本按自身位置定位，任意目录下用绝对路径也行）：

```bat
cd cli

:: 串行接码（推荐，逐邮箱，收到自动下一个，Enter 跳过）
python email_code_monitor.py accounts.txt -s

:: 从第 5 个邮箱开始接
python email_code_monitor.py accounts.txt -s --start 5

:: 并发模式（默认）
python email_code_monitor.py accounts.txt

:: 或者把 txt 拖到 cli\run_monitor.bat 上，会先让你选模式
```

> `cli\run_monitor.bat` 必须保存为 **纯 ASCII / GBK 编码**。若用 UTF-8 保存，cmd 会按 GBK
> 解析导致中文乱码、变量名被截断（典型报错 `'鐢ㄦ硶:' 不是内部或外部命令`）。
> 当前版本已改为纯英文提示，不会再出现该问题。

常用参数：

| 参数 | 说明 | 默认 |
|---|---|---|
| `-s, --sequential` | 串行接码：逐个邮箱，收到自动下一个，Enter/s 跳过，q 退出 | 关 |
| `--start N` | 串行模式从第 N 个邮箱开始（1 起） | 1 |
| `-i, --interval` | 每个账号的轮询间隔（秒） | 5 |
| `-w, --workers` | 并发线程数（仅并发模式） | 8 |
| `-t, --timeout` | 总监控时长（分钟），0 = 一直监控 | 0 |
| `--request-timeout` | 单次请求超时（秒） | 20 |
| `--max-errors` | 单账号连续失败多少次后放弃，0 = 不放弃 | 0 |
| `--once` | 只查一轮就退出 | 关 |
| `-o, --out-dir` | 结果输出目录 | 当前目录 |
| `-q, --quiet` | 只输出收到验证码等关键信息 | 关 |

示例：

```bat
:: 3 秒一轮，16 并发，最多监控 30 分钟
python email_code_monitor.py accounts.txt -i 3 -w 16 -t 30

:: 只体检一遍，看哪些还没收到
python email_code_monitor.py accounts.txt --once
```

## 判定逻辑

引擎同时适配三类接口，判定规则一致，只有字段名和状态码不同。

### A 系：`online-disposablemail`（`data.code` 是验证码）

接口返回（等待状态）：

```json
{"code": 401, "msg": "Waiting to receive verification code", "data": null}
```

接口返回（已收到验证码，`data.code` 就是验证码）：

```json
{
  "code": 200,
  "msg": "Operation successful!",
  "data": {
    "code": "12340",
    "title": null,
    "content": null,
    "receiveTimestamp": "1796350040863"
  }
}
```

接口返回（邮箱已失效，**永久终态**）：

```json
{
  "code": 403,
  "msg": "The email is no longer valid and cannot be used",
  "data": null
}
```

### B 系：`b2u.me` / `bhdata`（`data.result` 是验证码）

接口返回（等待验证码中，`code` 为 `7`，且**没有 `data` 字段**）：

```json
{"code": 7, "msg": "没有发现匹配的邮件。"}
```

接口返回（已收到验证码，`code` 为 `0`，`data.result` 就是验证码）：

```json
{"code": 0, "data": {"result": "26104", "id": "1526-77-Inbox"}}
```

> `data.id`（如 `1526-77-Inbox`）是邮件/会话标识，属于元数据，
> 里面的数字**绝不会**被当成验证码。

### C 系：`api.okotp.com`（`data.code` 是验证码，文案字段叫 `message`）

账号链接形如：

```
lieselotteshackle@gmail.com----https://api.okotp.com/api/order/code?orderItemId=...&sign=...&parseCode=true
```

接口返回（等待验证码中，`code` 为 `520`，**没有 `data` 字段**）：

```json
{"code": 520, "message": "Waiting for verification code", "requestId": "c062834c-..."}
```

接口返回（已收到验证码，`code` 为 `0`，`data.code` 就是验证码）：

```json
{
  "code": 0,
  "message": "success",
  "data": {"code": "39821", "receiveTimestamp": "1797052850131"},
  "requestId": "870a134b-..."
}
```

接口返回（邮箱已失效，**永久终态**）：

```json
{"code": 521, "message": "Email dead", "requestId": "3d894495-..."}
```

> 这一系的文案字段是 **`message`** 而不是 `msg`，解析时两者都认；
> `requestId` 是 UUID 元数据，不会被当成验证码。
> 接口跨域策略是**回显任意 Origin**（含 `null`），所以 `file://` 双击、局域网、GitHub Pages
> 三种打开方式都能直接读，不需要后端。

### 规则

1. **能签出验证码 = 已收到**，立刻响铃 + 高亮打印，并停止轮询该账号。
2. **邮箱失效 = 立刻放弃该账号**（状态 `invalid`），不会继续请求，也不会占用进度。
   串行模式下会提示后自动跳到下一个邮箱；并发模式下其他账号照常进行。
3. 取不到验证码时一律继续轮询：`data` 为空、`code` 为 `401`（A 系）/ `7`（B 系）/ `520`（C 系）、
   文案含 wait，或 `data` 里暂时只有时间戳/空正文（接口解析尚未完成）都算**等待中**。
4. 这样可避免「`code` 变 200 但 `data.code` 还是 null」时误报成已收到；
   同理 B 系 `code` 变 `0` 但 `data.result` 还是 `null`、C 系 `code` 变 `0` 但 `data.code` 为空时，
   也都继续等，不算收到。
5. HTTP 层失败（超时、502 等）→ 记一次错误，下一轮继续重试。
6. 成功码只作参考、不作判据：A 系 `200`、B/C 系 `0` 都只是「接口说成功了」，
   真正判定仍看能否签出验证码 —— 只有 `code`/`result` 真出现数字才停下来。
7. 各家的「等待」文案都**不是**失效信号：B 系「没有发现匹配的邮件。」只是这一轮没匹配到，
   C 系「Waiting for verification code」同理，都不会被误判成 `invalid`。
8. 文案字段 `msg`（A/B 系）与 `message`（C 系）由同一个函数读取，展示、日志、失效判定都走它，
   以后新增接口无论用哪个字段名都不用再改逻辑。

**失效判定依据**：`code` 为 `403`/`404`/`410`（A 系）、`521`（C 系），或文案含
`no longer valid`、`cannot be used`、`does not exist`、`expired`、`email dead` 等字样。
两个条件任一命中即视为失效，即使接口换了 code 也能兜住。
（B 系短链本身失效时接口回 `{"code": 404, "msg": "unknown action."}`，同样按失效处理。）

> 失效是**永久**的：重新点开始也不会再请求这些账号，避免浪费配额和时间。
> 想重试就重新导入账号。

验证码提取优先级：`data.code`（A/C 系）→ `data.result`（B 系）→ `data` 里的
`verificationCode`/`otp`/`pin` 等字段 → `data.content`/`text`/`body` 正文中的数字 →
`data` 的其它字段 → `msg` / `message` 文案。
`receiveTimestamp`、`orderId`、`id`、`requestId` 等时间/ID 字段会被跳过，绝不会当验证码。
优先 6 位数字，其次 4/5/7/8 位。`receiveTimestamp`（毫秒）会转换成可读时间一并输出。

### 以后遇到新接口怎么加

解析逻辑在 `cli\email_code_monitor.py`（Telegram 版共用），网页版是同规则的 JS 副本。
新增一种格式只改这两处的小清单：

| 要改的 | 用途 | 例子 |
|---|---|---|
| `CODE_FIELDS` | 验证码可能出现的字段名 | B 系新增 `result` |
| `WAITING_API_CODES` | 表示「还在等」的接口 `code` | A 系 `401`、B 系 `7`、C 系 `520` |
| `INVALID_API_CODES` / `INVALID_MSG_HINTS` | 表示「永久失效」的 code / 文案 | `403/404/410/521`、`email dead` |
| `META_FIELDS` | 绝不能当验证码的字段 | `id`、`requestId`、`receiveTimestamp` |
| `payload_msg` / `payloadMsg` | 文案字段名（`msg` 还是 `message`） | C 系新增 `message` |

只要把新接口的返回样本按上表登记，三端（命令行 / 网页 / Telegram）就同时生效，
不需要改轮询、暂停、重取、导出这些逻辑。

## 串行接码流程

```
▶ 开始接码 第 1/20 个：a@gmail.com
  … a@gmail.com  等待验证码（第 1 次）   [Enter/s 跳过，q 退出]
  … a@gmail.com  等待验证码（第 2 次）

  █ 收到验证码 █
    a@gmail.com  验证码: 483920     ← 自动切换到下一个

▶ 开始接码 第 2/20 个：b@gmail.com
  … b@gmail.com  等待验证码（第 1 次）
  ↷ 手动跳过：b@gmail.com                ← 你按了 Enter

▶ 开始接码 第 3/20 个：c@gmail.com
```

状态含义（结果文件 `status` 列）：

| 状态 | 含义 |
|---|---|
| `received` | 已收到验证码 |
| `skipped` | 手动跳过（备注「手动跳过」） |
| `invalid` | 邮箱已失效（接口返回 403/521 等失效码，不再重试） |
| `pending` | 还没轮到（中途退出 / 到达时长上限） |
| `waiting` | 正在等待（中断时仍在此状态） |
| `timeout` | 超时或连续失败达到放弃阈值 |
| `error` | 最近一次请求出错 |

## 输出

每收到一个验证码会立刻落盘，结束后再写一次全量结果：

- `code_result_<时间戳>.txt` —— 只含成功的行，格式 `邮箱----验证码----链接`，方便直接复制。
- `code_result_<时间戳>.csv` —— 全量明细（状态、验证码、到件时间、api code、msg、HTTP 状态、
  请求次数、原始 data、首次/末次时间、备注），UTF-8-BOM，Excel 可直接打开。

控制台颜色：黄 `…` 等待中，绿 `█ 收到验证码 █` 成功，红 `✗` 请求失败，
`⊘` 邮箱已失效。失效账号不会写进结果 TXT（那里只放成功的），但 CSV 里
`status` 会标 `invalid` 并记录接口原始 msg。

## 注意

- 脚本/网页/机器人会**并发请求三方接口**，请自行控制并发与频率，避免给服务端造成压力。
- 账号与验证码属于敏感信息，结果文件不要随意外传。
- Bot token 等同于机器人控制权，不要泄露、不要提交到 git。
- 仅用于你拥有合法授权的账号。

## 文件清单

**cli\ —— 命令行版**

| 文件 | 用途 |
|---|---|
| `cli\email_code_monitor.py` | 主脚本，接码引擎（Telegram 版也复用它） |
| `cli\run_monitor.bat` | 启动器，拖 txt 进去，选串行/并发 |

**web\ —— 网页版**

| 文件 | 用途 |
|---|---|
| `web\email_monitor.html` | 单文件离线网页，**唯一源文件**，双击即用 |
| `web\open_monitor.bat` | 启动器（直接打开 / 起本地服务器） |
| `web\start_lan.bat` | 局域网共享启动器（手机/其他电脑可访问） |
| `web\serve_lan.py` | 局域网服务器本体，自动探测空闲端口 |
| `web\allow_firewall.bat` | 放行防火墙端口（需以管理员身份运行） |

**docs\ —— GitHub Pages 发布目录（自动生成，勿手改）**

| 文件 | 用途 |
|---|---|
| `docs\index.html` | 由 `web\email_monitor.html` 复制，对应站点根路径 `/` |
| `docs\email_monitor.html` | 同上，对应 `/email_monitor.html` |

**telegram\ —— Telegram Bot 版**

| 文件 | 用途 |
|---|---|
| `telegram\telegram_bot.py` | 机器人主程序 |
| `telegram\bot_config.example.json` | 配置模板（复制成 `bot_config.json` 再填 token） |
| `telegram\bot_config.json` | 机器人配置（本地私有，已被 .gitignore 排除） |
| `telegram\start_bot.bat` | 启动器（未填 token 时会自动打开配置） |
| `telegram\bot_results\` | 导出/导出的结果文件（运行后自动生成） |

---

## 部署到云服务器（Docker）

仓库里已内置完整部署套件，适用于已装 Docker + Nginx 的 Linux 服务器
（已在 Alibaba Cloud Linux 4 上验证配置）。

```bash
# 服务器上执行
dnf install -y git
git clone --depth=1 https://github.com/xinjugg/email.git /opt/email-code-monitor
cd /opt/email-code-monitor
sudo bash deploy/deploy.sh --with-nginx
```

首次运行会提示填 Bot token：

```bash
vi /opt/email-code-monitor/telegram/bot_config.json   # 把 token 换成真实值
sudo bash /opt/email-code-monitor/deploy/deploy.sh    # 重跑，启动 Bot
```

部署后：

- 网页：宿主机 Nginx（80/443）→ Docker nginx 容器（127.0.0.1:8080）
- Bot：独立容器，`restart: unless-stopped`，**服务器在线即自动运行**
- 记得在阿里云**安全组放行 80/443**

**完整步骤、HTTPS 配置、从本地迁移配置、排错清单**见
[`deploy/README_服务器部署.md`](deploy/README_服务器部署.md)。

> ⚠️ 同一个 Bot token 只能有一个地方在轮询。服务器上的 Bot 启动后，
> 请关掉本机 Windows 上的 `telegram\start_bot.bat`，否则会 409 Conflict。

---

## 同步到 GitHub

仓库地址：<https://github.com/xinjugg/email>

### 第一次推送

远程已配置好（`origin` 指向上面的仓库，分支 `main`）。在 GitHub 上把仓库建好后，
在本文件夹里执行一次：

```bat
git push -u origin main
```

会提示输入账号：用户名填 `xinjugg`，**密码填 Personal Access Token**（不是登录密码）。
token 在 GitHub → Settings → Developer settings → Personal access tokens 生成，
勾选 `repo` 权限即可。Windows 的 Git 凭据管理器会记住它，之后不用再输。

### 以后的同步

直接双击 `sync_to_github.bat`，它会自动完成：

1. **先刷新 `docs\`**（把 `web\email_monitor.html` 复制到 `docs\index.html` 和
   `docs\email_monitor.html`，并逐字节校验一致）
2. 检查敏感文件有没有被误跟踪
3. `git add` → 提交（可用参数自定义说明）→ 推送

```bat
:: 带自定义提交说明
sync_to_github.bat fix: 修复串行暂停问题
```

只想更新 docs 而不提交时，单独运行：

```bat
sync_docs.bat
```

也可以继续用常规 git 命令，两者不冲突——但记得改完 `web\email_monitor.html`
之后先跑一次 `sync_docs.bat`，否则线上页面不会更新。

### GitHub Pages 在线访问

仓库已按「`main` 分支的 `/docs` 目录」方式发布网页版，地址：

**<https://xinjugg.github.io/email/>**

- `docs\index.html` → 根路径 `/`
- `docs\email_monitor.html` → `/email_monitor.html`（两个地址都能用）

首次启用（只需做一次）：GitHub 仓库 → **Settings → Pages** →
Source 选 **Deploy from a branch** → Branch 选 **`main`**、目录选 **`/docs`** → Save。
等 1～2 分钟，Actions 里会出现一次部署记录，成功后即可访问。

> 页面是**纯静态单文件**，没有任何相对路径资源（已校验 0 个 `src`/`href` 外链），
> 所以在 Pages 上不会出现「样式或脚本 404」的问题。
>
> 接码接口本身允许跨域（`Access-Control-Allow-Origin: *`），
> 因此 HTTPS 页面可以直接请求它，不需要额外后端。

**更新线上页面的正确流程**：

```
改 web\email_monitor.html
        ↓
运行 sync_docs.bat（或直接 sync_to_github.bat）
        ↓
git push
        ↓
GitHub Pages 自动重新部署（约 1 分钟）
```

> ⚠️ **不要直接改 `docs\` 里的文件**。下次运行 `sync_docs.bat` 会把它们覆盖掉。
> `docs\` 是生成产物，源文件永远是 `web\email_monitor.html`。

**关于公开访问的隐私**：Pages 上的页面是公开的，任何拿到链接的人都能打开。
但每台设备的账号和验证码只存在**各自浏览器**里（页面不向任何服务器回传数据），
所以别人打开看到的是一张空表，看不到你的邮箱和验证码。

### 哪些文件不会上传

`.gitignore` 已排除以下内容，**它们只存在你本地**：

| 排除项 | 原因 |
|---|---|
| `telegram\bot_config.json` | 含真实 Bot token 和所有用户 chat id |
| `telegram\bot_results\` | 接码结果，含邮箱与验证码 |
| `code_result_*.csv/.txt` | 同上 |
| `__pycache__\`、`*.log` | 编译缓存与临时文件 |

> ⚠️ **token 泄露 = 机器人被接管**。首次提交前我已确认这些文件没有被跟踪。
> 如果以后你手动 `git add -f` 加了进去，请立刻到 BotFather 用 `/revoke` 换 token，
> 并用 `git rm --cached` 移除。
>
> 别人克隆这个仓库后，需要自己复制 `bot_config.example.json` 成 `bot_config.json`
> 并填入自己的 token 才能运行。
