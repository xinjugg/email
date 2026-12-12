#!/usr/bin/env bash
# ===========================================================================
#  邮箱接码监控 —— 服务器一键部署脚本
#
#  适用：Alibaba Cloud Linux 4 / CentOS / Rocky / Ubuntu（已装 docker + git）
#
#  用法：
#      sudo bash deploy/deploy.sh                      # 部署（web + bot）
#      sudo bash deploy/deploy.sh --with-nginx         # 同时安装宿主机 Nginx 反代
#      sudo bash deploy/deploy.sh --with-nginx --server-name example.com
#
#  说明：
#    * 代码会克隆/更新到 /opt/email-code-monitor（可用 APP_DIR 覆盖）
#    * web 容器只监听 127.0.0.1:8080，由宿主机 Nginx 对外
#    * bot 容器 restart: unless-stopped，服务器开机即自动在线
#    * 首次运行会从模板生成 telegram/bot_config.json，需要你填 Bot token
# ===========================================================================

set -euo pipefail

APP_DIR="${APP_DIR:-/opt/email-code-monitor}"
REPO_URL="${REPO_URL:-https://github.com/xinjugg/email.git}"
BRANCH="${BRANCH:-main}"
BOT_UID=10001
BOT_GID=10001

WITH_NGINX=0
SERVER_NAME=""

C_OK="\033[1;32m"
C_INFO="\033[1;36m"
C_WARN="\033[1;33m"
C_ERR="\033[1;31m"
C_OFF="\033[0m"

log()  { printf "\n${C_INFO}==> %s${C_OFF}\n" "$*"; }
ok()   { printf "${C_OK}[OK] %s${C_OFF}\n" "$*"; }
warn() { printf "${C_WARN}[注意] %s${C_OFF}\n" "$*"; }
die()  { printf "\n${C_ERR}[错误] %s${C_OFF}\n" "$*" >&2; exit 1; }

usage() {
  sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --with-nginx)   WITH_NGINX=1; shift ;;
    --server-name)  SERVER_NAME="${2:-}"; shift 2 ;;
    -h|--help)      usage; exit 0 ;;
    *)              die "未知参数：$1（用 --help 查看用法）" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "请用 root 运行：sudo bash deploy/deploy.sh"

# ---------------------------------------------------------------- 依赖检查
log "检查依赖"
command -v docker >/dev/null 2>&1 || die "未找到 docker"
command -v git    >/dev/null 2>&1 || die "未找到 git，请先安装：dnf install -y git"

if docker compose version >/dev/null 2>&1; then
  COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE="docker-compose"
  warn "检测到旧版 docker-compose，建议升级到 compose 插件"
else
  die "未找到 docker compose（请安装 docker-compose-plugin）"
fi
docker info >/dev/null 2>&1 || die "docker 服务未运行：systemctl start docker"
ok "docker / git / compose 就绪"

# ---------------------------------------------------------------- 取代码
log "准备代码目录：$APP_DIR"
if [ -e "$APP_DIR" ] && [ ! -d "$APP_DIR/.git" ]; then
  die "$APP_DIR 已存在但不是 git 仓库，请先移走它，或设置 APP_DIR 指向别的目录"
fi

mkdir -p "$(dirname "$APP_DIR")"
if [ -d "$APP_DIR/.git" ]; then
  log "更新已有仓库到 origin/$BRANCH"
  git -C "$APP_DIR" fetch --depth=1 origin "$BRANCH"
  git -C "$APP_DIR" reset --hard "origin/$BRANCH"
else
  log "克隆仓库"
  git clone --depth=1 -b "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
ok "代码就绪：$(git rev-parse --short HEAD) $(git log -1 --pretty=%s)"

# ---------------------------------------------------------------- Bot 配置
log "检查 Bot 配置"
CFG="$APP_DIR/telegram/bot_config.json"
mkdir -p "$APP_DIR/telegram/bot_results"

NEED_TOKEN=0
if [ ! -f "$CFG" ]; then
  cp "$APP_DIR/telegram/bot_config.example.json" "$CFG"
  NEED_TOKEN=1
  ok "已从模板生成 $CFG"
elif grep -q 'PUT_YOUR_BOT_TOKEN_HERE' "$CFG"; then
  NEED_TOKEN=1
fi

# 容器里以 uid 10001 运行，配置和结果目录要给对应权限
chown "$BOT_UID:$BOT_GID" "$CFG" 2>/dev/null || chmod 600 "$CFG"
chmod 600 "$CFG" 2>/dev/null || true
chown -R "$BOT_UID:$BOT_GID" "$APP_DIR/telegram/bot_results" 2>/dev/null || true

if [ "$NEED_TOKEN" -eq 1 ]; then
  warn "Bot token 还没填，本次只启动网页版"
fi

# ---------------------------------------------------------------- 代理（可选）
# 国内服务器访问不了 api.telegram.org。若 .env 里配了 PROXY_URL，
# 就启用 proxy 边车容器，并给 bot 注入 HTTP(S)_PROXY 环境变量。
ENV_FILE="$APP_DIR/.env"
HAS_PROXY=0
PROFILE_ARG=""

# 往 .env 追加一行；若文件末尾缺换行，先补一个，避免两行被拼成一行
ensure_env_line() {
  local line="$1"
  if [ -s "$ENV_FILE" ] && [ -n "$(tail -c 1 "$ENV_FILE" 2>/dev/null)" ]; then
    printf '\n' >> "$ENV_FILE"
  fi
  printf '%s\n' "$line" >> "$ENV_FILE"
}

if [ -f "$ENV_FILE" ] && grep -qE '^PROXY_URL=(socks5|socks5h|http)://' "$ENV_FILE"; then
  HAS_PROXY=1
  PROFILE_ARG="--profile proxy"
  # 补齐派生变量（已存在则不动）
  # 接码接口域名一律直连（不该走代理）：旧格式 disposablemail + 新格式 b2u.me/bhdata + okotp
  DIRECT_DOMAINS="api.online-disposablemail.com,online-disposablemail.com,b2u.me,bsh.bhdata.com,bhdata.com,api.okotp.com,okotp.com,127.0.0.1,localhost"
  grep -q '^HTTP_PROXY='  "$ENV_FILE" || ensure_env_line 'HTTP_PROXY=http://proxy:8080'
  grep -q '^HTTPS_PROXY=' "$ENV_FILE" || ensure_env_line 'HTTPS_PROXY=http://proxy:8080'
  grep -q '^NO_PROXY='    "$ENV_FILE" || ensure_env_line "NO_PROXY=$DIRECT_DOMAINS"
  grep -q '^no_proxy='    "$ENV_FILE" || ensure_env_line "no_proxy=$DIRECT_DOMAINS"
  chmod 600 "$ENV_FILE" 2>/dev/null || true
  ok "检测到 .env 里的 PROXY_URL，Bot 将通过代理访问 Telegram"
else
  [ -f "$ENV_FILE" ] && warn ".env 存在但 PROXY_URL 未配置，Bot 将直连 Telegram"
fi

# ---------------------------------------------------------------- 构建启动
log "构建镜像（首次会慢一些）"
$COMPOSE $PROFILE_ARG build

if [ "$HAS_PROXY" -eq 1 ]; then
  log "启动 proxy 容器（SOCKS5 -> HTTP）"
  $COMPOSE --profile proxy up -d proxy
  ok "proxy 已启动"
fi

log "启动 web 容器"
$COMPOSE up -d web
ok "web 已启动"

if [ "$NEED_TOKEN" -eq 0 ]; then
  log "启动 bot 容器"
  $COMPOSE up -d --force-recreate bot
  ok "bot 已启动"
fi

# ---------------------------------------------------------------- Nginx
if [ "$WITH_NGINX" -eq 1 ]; then
  log "配置宿主机 Nginx 反向代理"
  command -v nginx >/dev/null 2>&1 || die "未找到 nginx"

  # 三种常见布局：宝塔面板 / RHEL 系 / Debian 系
  if [ -d /www/server/panel/vhost/nginx ]; then
    NGX_DIR=/www/server/panel/vhost/nginx
    NGX_KIND="宝塔面板"
  elif [ -d /etc/nginx/conf.d ]; then
    NGX_DIR=/etc/nginx/conf.d
    NGX_KIND="RHEL 系"
  elif [ -d /etc/nginx/sites-enabled ]; then
    NGX_DIR=/etc/nginx/sites-enabled
    NGX_KIND="Debian 系"
  else
    die "没找到可用的 nginx 配置目录（已查宝塔 / conf.d / sites-enabled）"
  fi
  ok "检测到 nginx 布局：$NGX_KIND -> $NGX_DIR"

  TARGET="$NGX_DIR/email-code-monitor.conf"
  sed "s/server_name _;/server_name ${SERVER_NAME:-_};/" \
      "$APP_DIR/deploy/nginx-host.conf" > "$TARGET"
  ok "已写入 $TARGET（server_name=${SERVER_NAME:-_}）"

  # 宝塔自带二进制在 /www/server/nginx/sbin/nginx，优先用它校验/重载
  if [ -x /www/server/nginx/sbin/nginx ]; then
    NGX_BIN=/www/server/nginx/sbin/nginx
  else
    NGX_BIN=nginx
  fi

  "$NGX_BIN" -t || die "nginx 配置检查未通过，请查看上面的报错"
  if systemctl list-unit-files 2>/dev/null | grep -q '^nginx\.service'; then
    systemctl reload nginx
  else
    "$NGX_BIN" -s reload
  fi
  ok "nginx 已重载"
fi

# ---------------------------------------------------------------- 状态
sleep 2
log "容器状态"
$COMPOSE ps || true

echo
echo "============================================================"
echo " 部署完成"
echo "============================================================"
if [ "$WITH_NGINX" -eq 1 ]; then
  echo " 网页访问： http://${SERVER_NAME:-你的服务器IP}/"
else
  echo " 网页在本机： http://127.0.0.1:8080/"
  echo " 对外访问：   由宿主机 Nginx 反代到 127.0.0.1:8080"
  echo "              没配的话执行： sudo bash deploy/deploy.sh --with-nginx"
fi
echo
if [ "$NEED_TOKEN" -eq 1 ]; then
  echo " ⚠ Bot 尚未启动，请先填 token："
  echo "     vi $CFG"
  echo "   把 \"token\": \"PUT_YOUR_BOT_TOKEN_HERE\" 改成 BotFather 给的 token，"
  echo "   然后重跑： sudo bash $APP_DIR/deploy/deploy.sh"
else
  echo " Bot 已启动，服务器在线即在运行。看日志："
  echo "     cd $APP_DIR && $COMPOSE logs -f bot"
fi
if [ "$HAS_PROXY" -eq 1 ]; then
  echo " Bot 走代理：proxy 容器 -> $ENV_FILE 里的 PROXY_URL"
else
  echo " Bot 直连 Telegram（境外服务器可用；国内服务器需在 .env 配 PROXY_URL）"
fi
echo
echo " 常用命令（在 $APP_DIR 下执行）："
echo "     $COMPOSE ps                查看状态"
echo "     $COMPOSE logs -f bot       跟踪 Bot 日志"
echo "     $COMPOSE restart bot       重启 Bot"
echo "     $COMPOSE up -d --build     改了代码后重新部署"
echo
echo " ⚠ 阿里云安全组记得放行 80（或 443），否则外网打不开页面"
echo "============================================================"
