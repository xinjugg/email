# 服务器部署指南

目标：在 Alibaba Cloud Linux 4 上用 Docker 跑**网页版**和 **Telegram Bot**，
做到「服务器在运行，Bot 就一直在线」。

已确认的环境：Alibaba Cloud Linux 4 LTS 64 位、Nginx 1.30.8、Docker（含 compose 插件）。

---

## 一、架构说明

```
                  公网 / 你的域名
                         │
                 ┌───────▼────────┐
                 │ 宿主机 Nginx    │  80 / 443（已有，负责反代和 HTTPS）
                 └───────┬────────┘
                         │ proxy_pass 127.0.0.1:8080
                 ┌───────▼────────┐
                 │  ecm-web 容器   │  nginx:alpine，托管 docs/ 静态页
                 └────────────────┘

                 ┌────────────────┐
                 │  ecm-bot 容器   │  python:3.12-slim，长轮询 Telegram
                 │  restart:       │  挂载 bot_config.json + bot_results
                 │  unless-stopped │
                 └────────────────┘
```

- **web 容器不直接对外**，只监听 `127.0.0.1:8080`，由你已装好的宿主 Nginx 代理出去。
  这样域名、HTTPS、证书都统一在宿主 Nginx 上管理，Docker 只管静态文件。
- **bot 容器**设置 `restart: unless-stopped`，服务器重启、容器崩溃、进程退出都会自动拉起。
- Bot 的真实配置（含 token）**不打进镜像**，用 volume 挂载，避免镜像里泄露密钥。

---

## 二、三条命令部署

登录服务器（SSH），然后：

```bash
# 1. 装 git（如果还没有）
dnf install -y git

# 2. 拉取仓库并部署（web + bot）
mkdir -p /opt && cd /opt
git clone --depth=1 https://github.com/xinjugg/email.git email-code-monitor
cd email-code-monitor
sudo bash deploy/deploy.sh --with-nginx
```

第一次运行会**停在这里**，因为还没有填 Bot token：

```
[注意] Bot token 还没填，本次只启动网页版
```

填 token：

```bash
vi /opt/email-code-monitor/telegram/bot_config.json
```

把这一行：

```json
"token": "PUT_YOUR_BOT_TOKEN_HERE",
```

改成 BotFather 给你的真实 token，保存后重跑：

```bash
sudo bash /opt/email-code-monitor/deploy/deploy.sh
```

看到 `bot 已启动` 就成了。

---

## 二·五、国内服务器：让 Bot 能访问 Telegram

如果服务器在**中国大陆**，`api.telegram.org` 会被网络阻断（典型现象：Bot 日志停在
`获取机器人信息中...`，或者一直刷 `getUpdates 出错`）。这时需要给 Bot 配一个代理。

### 做法：在 `.env` 里填 SOCKS5 节点

```bash
cd /opt/email-code-monitor

cat > .env <<'EOF'
PROXY_URL=socks5://用户名:密码@主机:端口
EOF

chmod 600 .env
sudo bash deploy/deploy.sh
```

`deploy.sh` 会自动：

1. 补齐 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY` 三个派生变量
2. 启动 `proxy` 边车容器（gost，把 SOCKS5 转成 HTTP 代理）
3. 给 `bot` 容器注入代理环境变量并重建

`NO_PROXY` 里已经排除了接码接口域名，所以接码请求仍走直连（更快，也避免浪费代理流量）。

> `.env` 已在 `.gitignore` 里，**凭据不会进仓库**。
> 想确认生效：`docker compose logs -f bot`，出现
> `已连接：@你的bot` 和 `开始监听消息` 就说明通了。

### 验证代理是否可用（可选）

```bash
# 直接在服务器上通过节点访问 Telegram
curl -sS --socks5-hostname "socks5://用户:密码@主机:端口" \
     -m 20 https://api.telegram.org/ -o /dev/null -w "%{http_code}\n"
```

返回 `302` 或 `200` 说明节点可用。

> 免费/共享节点可能偶发失败，Bot 自身有退避重试，偶尔报错不影响使用。
> 如果失败频繁，换一个更稳的节点。

---

## 三、必须做的两件网络配置

### 1. 阿里云安全组放行端口

控制台 → 实例 → 安全组 → 入方向 → 手动添加：

| 端口 | 授权对象 | 用途 |
|---|---|---|
| 80 | 0.0.0.0/0 | HTTP |
| 443 | 0.0.0.0/0 | HTTPS（配了证书才需要） |

**不放行 80，外网一定打不开页面**，这是最常见的问题。

### 2. 宿主机 Nginx 反代

`deploy.sh --with-nginx` 会自动识别三种常见布局并写对位置：

| 环境 | 配置目录 |
|---|---|
| 宝塔面板（`/www/server/panel`） | `/www/server/panel/vhost/nginx/email-code-monitor.conf` |
| RHEL / CentOS / Alinux | `/etc/nginx/conf.d/email-code-monitor.conf` |
| Debian / Ubuntu | `/etc/nginx/sites-enabled/email-code-monitor.conf` |

写入后会先 `nginx -t` 校验，通过才 reload（宝塔环境优先用
`/www/server/nginx/sbin/nginx`）。

手动配置的话参考 `deploy/nginx-host.conf`，核心是把 `server_name` 改成你的域名
（没有域名就保留 `_`），并让 `listen 80 default_server;` 命中未匹配的请求：

```nginx
server {
    listen 80 default_server;
    server_name _;                    # ← 有域名就改成域名

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

> 宝塔用户也可以不用脚本：在「网站 → 添加站点」建一个站点，再进站点设置 →
> 反向代理 → 目标 URL 填 `http://127.0.0.1:8080`，效果一样，而且面板里可管。

---

## 四、HTTPS（建议）

```bash
dnf install -y certbot python3-certbot-nginx
certbot --nginx -d your-domain.com
```

前提：域名的 A 记录已指向本机公网 IP，且安全组放行 80/443。
certbot 会自动改 Nginx 配置并配置自动续期。

---

## 五、把本地已有的 Bot 配置迁过来（推荐）

你本地 `telegram/bot_config.json` 里已经有 token、用户名单、权限上限等数据。
直接复制过去，比重新填省事，也不会丢用户：

在**本地 Windows** 上执行（把 `服务器IP` 换掉）：

```powershell
scp "E:\DSHWork\email-code-monitor\telegram\bot_config.json" root@服务器IP:/opt/email-code-monitor/telegram/bot_config.json
```

然后在服务器上修正属主（容器以 uid 10001 运行）：

```bash
cd /opt/email-code-monitor
chown 10001:10001 telegram/bot_config.json
chmod 600 telegram/bot_config.json
docker compose restart bot
```

> ⚠️ **同一个 token 只能有一个地方在轮询**。服务器上的 Bot 启动后，
> 请把你**本机 Windows 上的机器人窗口关掉**（`start_bot.bat`）。
> 否则两边同时 `getUpdates`，Telegram 会返回 409 Conflict，日志里会刷错误。

---

## 六、日常运维

所有命令都在 `/opt/email-code-monitor` 下执行：

```bash
cd /opt/email-code-monitor

docker compose ps                 # 查看两个容器状态
docker compose logs -f bot        # 跟踪 Bot 日志（Ctrl+C 退出）
docker compose logs --tail=100 web
docker compose restart bot        # 单独重启 Bot
docker compose down               # 停止并移除容器
docker compose up -d              # 重新启动

# 更新代码并重新部署（推荐用脚本，会拉最新代码 + 重建）
sudo bash deploy/deploy.sh
```

想确认 Bot 真的在线：日志里出现

```
已连接：@你的bot（名字）
开始监听消息（Ctrl+C 退出）...
```

就说明它在正常轮询。

---

## 七、改了代码后怎么更新

```bash
sudo bash /opt/email-code-monitor/deploy/deploy.sh
```

脚本会：`git fetch + reset --hard origin/main` → 重建镜像 → 重启容器。

> 注意 `reset --hard` 会丢弃服务器上对**已跟踪文件**的本地修改。
> `telegram/bot_config.json` 是被 gitignore 的，不受影响，放心。

---

## 八、常见问题

**1. 浏览器打开是 404**

- web 容器在跑吗：`docker compose ps`，`ecm-web` 应该是 `Up`
- 本机自测：`curl -I http://127.0.0.1:8080/`
- Nginx 配了吗：`curl -I http://127.0.0.1/`
- 安全组放行 80 了吗

**2. Bot 没反应 / 日志刷 409 Conflict**

同一个 token 有第二个进程在跑。关掉本机 `start_bot.bat`，再 `docker compose restart bot`。

**3. Bot 日志报 401 Unauthorized**

token 填错了或带多余空格。重新检查 `telegram/bot_config.json` 里的 `token` 字段。

**4. Bot 容器起不来，日志报 Permission denied**

配置或结果目录属主不对：

```bash
cd /opt/email-code-monitor
chown -R 10001:10001 telegram/bot_results telegram/bot_config.json
docker compose restart bot
```

**5. 页面能打开，但接码一直失败**

页面是**浏览器直接请求接码接口**的，服务器本身不参与。请在**浏览器**里检查
是否能访问接码接口域名（开发者工具 Network 面板看请求状态）。

**6. 想改端口**

网页容器端口在 `docker-compose.yml` 里，也可以用环境变量：

```bash
WEB_BIND=127.0.0.1 docker compose up -d web    # 只改监听地址
```

改容器端口需要编辑 `docker-compose.yml` 的 `ports` 段，同时同步改宿主 Nginx 的 `proxy_pass`。

**7. 时区不对**

两个镜像都内置了 `tzdata` 并设置 `TZ=Asia/Shanghai`，正常应为东八区。
若仍不对，检查 `docker compose exec bot date`。

---

## 九、安全提醒

- `telegram/bot_config.json` 含 Bot token，**权限保持 600，不要提交进 git**（已在 `.gitignore` 里）。
- 如果 token 曾经外泄，去 BotFather 用 `/revoke` 换新 token，然后更新配置并重启容器。
- 网页是**公开可访问**的，但每台设备的邮箱和验证码只存在各自浏览器里，
  页面不会把数据回传给服务器，所以不会互相看到。
- 不要把 8080 直接暴露到 `0.0.0.0` 并跳过 Nginx——那样会绕过 HTTPS 和访问控制。

---

## 十、文件清单

| 文件 | 作用 |
|---|---|
| `docker-compose.yml` | 编排 web + bot 两个服务 |
| `.dockerignore` | 排除 .git、真实配置、结果文件，避免进镜像 |
| `deploy/Dockerfile.web` | nginx 静态站镜像 |
| `deploy/Dockerfile.bot` | Python Bot 镜像（无第三方依赖，不装 pip 包） |
| `deploy/web-nginx.conf` | 容器内 nginx 站点配置（gzip、禁用缓存、安全头） |
| `deploy/nginx-host.conf` | 宿主机 Nginx 反代配置样例 |
| `deploy/deploy.sh` | 一键部署脚本 |
