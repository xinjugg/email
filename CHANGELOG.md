# 更新日志

本文件记录各版本的功能变更。

## 2026-12-12

### 新增

- **支持第三种接码接口（api.okotp.com）**
  - 账号行示例：
    `lieselotteshackle@gmail.com----https://api.okotp.com/api/order/code?orderItemId=...&sign=...&parseCode=true`
  - 已收到：`{"code":0,"message":"success","data":{"code":"39821",...}}` → 验证码取 `data.code`
  - 等待中：`{"code":520,"message":"Waiting for verification code"}` → `520` 登记为等待码
  - 邮箱失效：`{"code":521,"message":"Email dead"}` → `521` 登记为失效码，文案 `email dead` 兜底
  - 命令行 / 网页 / Telegram 三端同时生效

### 变更

- **接口文案字段兼容 `msg` 与 `message`**
  - A/B 系用 `msg`，C 系用 `message`；新增 `payload_msg()` / `payloadMsg()` 统一读取
  - 失效判定、等待判定、日志与 CSV 的 `msg` 列都走同一函数，以后新增接口不用改逻辑
- `INVALID_MSG_HINTS` 增加 `email dead` / `email is dead`

### 说明

- C 系的跨域策略是**回显请求的 Origin**（实测 `null`、`http://127.0.0.1:8899`、
  `https://xinjugg.github.io` 均原样返回），因此 `file://` 双击、局域网、GitHub Pages
  三种打开方式都能直接读取，无需后端
- `requestId`（UUID）属元数据，不会被误当成验证码
- `.env` 的 `NO_PROXY` 增加 `api.okotp.com` / `okotp.com`，`deploy.sh` 的自动补齐列表同步更新
  （已有 `.env` 不会自动改，需手工加）

## 2026-12-11

### 新增

- **支持新的接码接口格式（b2u.me / bhdata 短链）**
  - 账号行示例：`WilcoxGertrudis18@outlook.com----https://b2u.me/dNb8Qk`
  - 已收到：`{"code":0,"data":{"result":"26104","id":"1526-77-Inbox"}}` → 验证码取 `data.result`
  - 等待中：`{"code":7,"msg":"没有发现匹配的邮件。"}` → 判定为等待，不是失效
  - `data.id`（如 `1526-77-Inbox`）属元数据，其中的数字不会被误当验证码
  - 命令行 / 网页 / Telegram 三端同时生效（引擎只有一份，网页版为同规则 JS 实现）

### 说明

- 短链会 302 跳 3 次（`b2u.me/xxxx` → `b2u.me/api/...` → `bsh.bhdata.com:30015/...`），
  脚本与浏览器都会自动跟随；最终响应带 `Access-Control-Allow-Origin: *`，网页版可直读
- 成功码（A 系 `200`、B 系 `0`）只作参考，判定仍以「能否签出验证码」为准：
  `code:0` 但 `data.result` 为 `null` 时继续等，不误报
- 新增「A 系 / B 系」判定说明与「以后遇到新接口怎么加」清单到 README

### 部署

- **`NO_PROXY` 补全新接口域名**：加入 `b2u.me`、`bsh.bhdata.com`、`bhdata.com`
  - 否则 Bot 的取码请求会被 `HTTP_PROXY` 带进代理，白白多一跳，还受代理节点稳定性影响
  - `deploy/deploy.sh` 自动补齐时改用统一变量写入完整列表；`.env.example` 同步注明
  - 注意：脚本只在 `NO_PROXY` 缺失时才补，**已有的 `.env` 需手工更新**

## 2026-12-10（下午）

### 实际部署记录

已部署到阿里云服务器（Alibaba Cloud Linux 4，深圳）：
- 公网访问：<http://47.112.165.9/>
- 代码目录：`/opt/email-code-monitor`
- 容器：`ecm-web`（网页）、`ecm-bot`（Telegram）、`ecm-proxy`（SOCKS5→HTTP）
- 宿主机 Nginx：宝塔面板，配置在 `/www/server/panel/vhost/nginx/email-code-monitor.conf`

### 修复

- **Bot 启动时连接 Telegram 支持自动重试**
  - 代理节点偶发失败时，`getMe` 单次失败会导致进程退出、容器反复重启
  - 改为指数退避重试（10 次，最长约 2.5 分钟），401 仍立即报错退出
  - `deleteWebhook` / `setMyCommands` 的异常收敛为不致命

- **`.env` 末尾缺换行导致代理地址与下一个变量拼接**
  - `deploy.sh` 追加派生变量前先检查文件末尾换行
  - 否则 `PROXY_URL` 与 `HTTP_PROXY` 会拼成一行，gost 报 `none node available`

### 新增

- **SOCKS5 代理边车容器**（`deploy` 增强）
  - `docker-compose.yml` 增加 `proxy` 服务（gost，SOCKS5 → HTTP），用 compose profile 控制
  - `bot` 容器注入 `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY`，urllib 自动走代理
  - `NO_PROXY` 排除接码接口域名，接码请求仍走直连
  - 新增 `.env.example`；凭据放 `.env`（已 gitignore，不进仓库）

## 2026-12-10

### 新增

- **云服务器 Docker 部署套件**
  - `docker-compose.yml`：编排 web（nginx 静态站）+ bot（Telegram）两个服务
  - `deploy/Dockerfile.web`：nginx:alpine，托管 `docs/` 页面，内置 gzip 与安全响应头
  - `deploy/Dockerfile.bot`：python:3.12-slim，仅标准库无 pip 依赖，非 root 运行
  - `deploy/deploy.sh`：一键拉代码 → 建镜像 → 启动容器 → 可选配置宿主机 Nginx 反代
  - `deploy/nginx-host.conf`：宿主机 Nginx 反代样例（含 HTTPS/certbot 说明）
  - `deploy/README_服务器部署.md`：完整部署与排错文档

### 设计要点

- web 容器只监听 `127.0.0.1:8080`，外部统一由宿主机 Nginx 反代，复用已有 Nginx 与证书
- bot 容器 `restart: unless-stopped`，服务器开机即自动拉起，无需手动启动
- Bot token 不打进镜像：`bot_config.json` 与 `bot_results/` 用 volume 挂载，
  并在 `.dockerignore` 中排除
- `.gitattributes` 增加 `*.sh`/`Dockerfile*`/`*.yml` 强制 LF，避免 Linux 上
  `$'\r': command not found`

## 2026-12-07（下午）

### 新增

- **GitHub Pages 在线部署**
  - `docs\` 作为 Pages 发布目录，在线地址 `https://xinjugg.github.io/email/`
  - `docs\index.html` 与 `docs\email_monitor.html` 均为 `web\email_monitor.html` 的副本
  - `sync_docs.bat`：把 `web\email_monitor.html` 同步到 `docs\`，并逐字节校验一致
  - `sync_to_github.bat` 增加第 0 步：推送前自动刷新 `docs\`，避免线上版本落后

### 说明

- `docs\` 是生成产物，**不要手改**；源文件永远是 `web\email_monitor.html`
- 页面纯静态、无相对路径外链，Pages 上不会出现资源 404
- 接码接口允许跨域，HTTPS 页面可直接请求，无需额外后端

## 2026-12-07

### 修复

- **`start_lan.bat` 端口冲突导致全站 404**
  - 旧版写死 8899，端口被占用时服务器指向错误目录，所有路径都返回 404
  - 端口探测改为由新增的 `serve_lan.py` 完成：**实际尝试绑定**，失败就换下一个
  - 修掉一个 Windows 陷阱：带 `SO_REUSEADDR` 的 bind 会"成功"绑定已被占用的端口，
    导致误判为空闲；现在探测时故意不带该选项
  - 启动前校验 `serve_lan.py` 与 `email_monitor.html` 同在目录，缺失时明确报错
  - 输出改用行缓冲（`-u` + `line_buffering`），重定向到文件时也能看到提示
  - 窗口里打印真实端口与所有可用 URL；支持 `start_lan.bat 9000` 手动指定

### 新增

- **每台设备数据完全隔离（网页版）**
  - 账号、验证码、运行状态只存在各自设备的浏览器，服务器只发送静态 HTML
  - 页面从不向提供网页的服务器回传任何数据（已用测试断言校验）
  - 右上角显示 `本机 · XXXXXXXX` 随机设备标识，便于确认是自己的会话

- **同机多人使用的隐私保护**
  - 「记住账号文本」改为**默认关闭**：不再无条件把邮箱写进 localStorage
  - 新增「离开时自动清除」：关掉页面即抹掉本机全部数据
  - 「清空」按钮现在会真正抹除本机已保存的账号与参数

### 修复

- **隐私漏洞**：旧版会把输入框内容无条件存入 localStorage，且「清空」不删除它，
  导致同一台电脑换人使用、刷新页面后上一个人的邮箱重新出现

### 新增（局域网）

- `web\start_lan.bat`：绑定 `0.0.0.0` 启动，自动列出本机局域网地址
- `web\allow_firewall.bat`：放行防火墙端口（需管理员），已改为覆盖所有网络配置文件

## 2026-12-06

### 新增

- **重新获取验证码**
  - 已收到码的邮箱可以再取一次新码（后续验证可能需要）
  - 入口：接码时点 `🔄 重取验证码` 按钮，或 `/refetch` 命令
  - `/refetch` 列出所有收到过码的邮箱供选择，`/refetch 3` 可直接指定序号
  - **串行模式**：自动跳到目标邮箱重取，取到新码后回到原进度继续接码
  - **并发模式**：直接加入队列独立处理，不影响其他邮箱
  - **成功判据**：新码必须与旧码不同，且连续两次读到同一个新码才确认
    （防止接口缓存导致把旧码误判成新码）

### 网页版同步

- **重新获取验证码**：表格每行「操作」列新增 `🔄 重取` 按钮
  - 只有已收到验证码的邮箱可点，无码的行置灰
  - 串行模式运行中自动跳转，取到新码后回到原进度继续
  - 并发 / 空闲时独立任务处理，不影响其他邮箱
  - 同样采用「新码不同 + 连续两次一致」的确认规则
  - 重取期间按钮显示 `…`，完成后恢复

### 修复

- 网页版点「停止」后当前邮箱停留在「等待中」，现与 Telegram 版一致，
  改为标记 `已暂停`（待继续），重启接码能从断点恢复

## 2026-12-05

### 新增

- **Telegram 版分享与权限控制**
  - 四种分享模式：`owner_only`（默认）/ `approval`（需审批）/ `invite`（邀请码）/ `public`（公开）
  - 普通用户只能用接码相关命令，管理命令在入口硬拦截
  - 每人每日次数、单次账号数、并发数、最短间隔均可配置
  - 只响应私聊，避免被拉群滥用

- **暂停与续接**
  - 点「⏸ 暂停」保留进度，当前邮箱退回「待继续」而非放弃
  - 结束汇总区分「⏸ 已暂停」与「⏹ 接码结束」，并提供「▶ 继续接码」按钮

- **403 邮箱失效识别**
  - 接口返回 `code: 403` 或文案含 `no longer valid` / `cannot be used` 等，
    判定为 `invalid` 终态，立即停止该账号轮询，不再消耗配额
  - 串行模式自动跳到下一个邮箱，并发模式不影响其他账号

### 修复

- 串行接码暂停后无法继续的问题
- 邮箱失效被误判为「继续等待」的问题
- 同步脚本在「无改动但未推送」时误报「已是最新」

### 变更

- 三个版本归档到 `cli/`、`web/`、`telegram/` 独立目录
- 引擎文件 `email_code_monitor.py` 全项目只保留一份，Telegram 版按相对路径引用
- 批处理统一为 CRLF 换行，确保 cmd 解析稳定

## 初始版本

- 命令行版：串行 / 并发接码，支持跳过、暂停、导出 CSV/TXT
- 网页版：单文件离线，实时表格、统计、响铃、导出
- Telegram 版：手机端操作，收到验证码自动推送
