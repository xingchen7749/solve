# Solve 的 Docker Compose 部署

`web` 只提供官网静态文件和只读的 `/versions.json`。只有 `updater` 可写入共享卷，它启动时立即检查 [GitHub Releases](https://github.com/xingchen7749/solve/releases)，成功后每 15 分钟检查一次，失败后 60 秒重试。两个容器均以非 root 身份运行，文件系统只读，临时目录和更新卷除外。没有 Docker socket、数据库或签名私钥。项目名为 `solve`，与 SolveTrail 的容器、网络和数据卷独立。

## 宝塔首次部署

1. 在域名服务商给 `solve.xingchen7749.xyz` 添加指向宝塔服务器公网 IPv4 的 A 记录。已有 `train` 解析和站点保持原样。
2. 在宝塔终端运行 `uname -m`、`docker version`、`docker compose version`。以下命令以有 Docker 权限的账号运行。确认宿主机 8081 端口空闲。需要换端口时，在 Compose 项目目录的 `.env` 文件中写入 `SOLVE_PORT=18081`，同步调整下文的代理和验证地址。
3. 将代码或部署包放到独立目录，如 `/opt/solve-compose`。避免把镜像、配置或部署目录放在任何网站的公开目录里。下方两种方法任选一种。

### 方法 A · 已拿到 Linux x86_64 离线包

将 `solve-compose-linux-amd64.tar.gz` 上传至服务器的 `/opt`。若已有同名目录，先检查原部署，不要直接覆盖。

```bash
cd /opt
tar -xzf solve-compose-linux-amd64.tar.gz
cd solve-compose
bash install.sh
```

安装脚本检查文件摘要，导入两个镜像，用包内官网快照 website.zip 和 releases.json 初始化数据卷，再启动服务。离线导入只安装官网快照，版本信息等待首次在线同步。脚本只用于新部署。后续启动在同一目录执行 `docker compose up -d --no-build --pull never`。如果初始化阶段中断且已导入镜像，检查错误后可继续执行下列两条命令。

```bash
docker compose run --rm --no-deps --pull never -T -v "$PWD/seed:/seed:ro" updater python sync_release.py seed
docker compose up -d --no-build --pull never
```

### 方法 B · 从含 compose.yaml 的源码构建

在项目根目录执行。首次构建需要访问 Docker Hub，无需在宿主机安装 Java、Python 或 Android SDK。首次同步需要访问 GitHub。

```bash
docker compose config --quiet
docker compose up -d --build
docker compose logs --tail 30 updater
```

### 配置域名

1. 确认终端中 `curl -fsS http://127.0.0.1:8081/download/` 返回下载页。若首次同步未完成，查看下方日志。
2. 宝塔「网站 → 添加站点」新建 `solve.xingchen7749.xyz` 纯静态站点，不建数据库、不建 FTP，不改 SolveTrail 站点。申请 SSL 证书并启用续签。保留站点的验证路径；有 DNS 验证条件时可优先使用。
3. 在该站点的「反向代理」中添加代理，代理目录为 `/`，目标 URL 为 `http://127.0.0.1:8081`，发送域名为 `$host`。保留原始路径，关闭代理缓存。检查站点已有的 CSS、JS、图片等正则规则，避免截走容器的静态资源。切勿引入旧宿主机方案的 root 或 location 片段。
4. 启用 HTTPS 和 HTTP 跳转，确认 80、443 对外开放。仅绑定本机的 8081 无需对公网开放。访问 [官网](https://solve.xingchen7749.xyz/)、[安装页](https://solve.xingchen7749.xyz/download/) 和 [更新日志](https://solve.xingchen7749.xyz/changelog/)。确认三个页面从同域 `/versions.json` 读取版本信息，浏览器不请求 api.github.com。下载按钮应指向 github.com/xingchen7749/solve 的正式版附件。外层代理应保留该 JSON 的 Cache-Control 响应头，避免额外缓存。
5. 持续同步需要允许访问 api.github.com、github.com 和 release-assets.githubusercontent.com。更新容器的健康检查依赖最近 45 分钟内一次成功的在线检查。离线时已同步的静态页面仍可用。

## 运维与验证

在 `compose.yaml` 所在目录运行。

```bash
docker compose ps
docker compose logs --tail 30 updater
docker compose exec -T updater python sync_release.py
docker compose exec -T web nginx -t
curl -fsS http://127.0.0.1:8081/versions.json
curl -fsS https://solve.xingchen7749.xyz/download/
curl -I https://solve.xingchen7749.xyz/downloads/Solve.apk
curl -fsSL --proto "=https" --proto-redir "=https" https://github.com/xingchen7749/solve/releases/latest/download/latest.json
```

旧的 `/downloads/` 路径应返回 404。迁移到版本缓存时，先在服务器使用新版部署文件执行 `docker compose up -d --build` 重建两个容器。确认 `/versions.json` 返回 200，核对 syncedAt、latest 和 releases 中对应 APK 的大小及摘要，再通过独立官网渠道发布新版页面。可回滚到直接查询 GitHub API 的官网快照，保留其 CSP 连接权限。原客户端需手动覆盖安装同签名新版一次。旧离线包包含旧镜像，不能用于本次迁移。

`solve_releases` 命名卷保存网站历史和回滚状态。已有的 APK 和清单不会被删除或继续分发。重建或重启容器不会清空命名卷。避免执行 `docker compose down -v`。迁移服务器时备份并恢复整个卷，保留 Linux 文件权限和软链接。

更新容器脚本和镜像需人工审核后重新构建。网站内容通过官网发布渠道自动更新。容器不执行发布附件中的程序。如果曾安装旧版 systemd 方案，先保留其数据，在新服务验证成功后将该域名切换到反向代理。只停用原 Solve 的 solve-sync.timer，勿改动 SolveTrail 的服务。

## 官网回滚

```bash
docker compose exec -T updater ls -1 /srv/solve/sites/
docker compose exec -T updater readlink /srv/solve/website
docker compose exec -T updater python sync_release.py rollback site-2-1
```

请使用已有的官网标签。回滚后官网自动更新暂停，不影响 GitHub 的 Android 发布。修复版发布后运行 `docker compose exec -T updater python sync_release.py resume` 恢复。

## 官网发布

- [官网工作流](../.github/workflows/website.yml) 在 main 上的官网或部署文件变化时构建，运行发布规则和浏览器测试，通过后生成 `site-运行序号-尝试序号` 预发布版及 website.zip。更新容器按序号选择最新快照，验证 GitHub 附件摘要、压缩包路径、大小和页面资源后，原子替换 website 软链接。Android 发版无需重建官网。
- 更新容器复用分页发布列表，另查 GitHub 指定的最新正式版。校验正式版标签、发布时间、APK 文件名、大小和摘要，确认最新版与列表一致后原子替换共享卷中的 `versions.json`。官网暂停或回滚不影响版本同步。限流、超时或数据校验失败时保留旧文件及同步时间。没有缓存时三个页面提供 GitHub 发布页入口。
## 本地验收

在项目根目录运行。浏览器测试使用合成清单和本机临时 HTTP 服务。可设置 CHROME_BIN 指向现有 Chrome，或在隔离 Python 环境安装 Playwright 与 Chromium。

```powershell
python -B -m unittest discover -s deploy
node --check website/main.js
python -m pip install playwright==1.56.0
python -m playwright install chromium
python deploy/check_site.py
python -m http.server 8765 --bind 127.0.0.1 --directory website
```

浏览器打开 http://127.0.0.1:8765/ 。单独预览静态目录时没有版本缓存，会显示 GitHub 发布页入口。使用 `python deploy/check_site.py` 测试合成缓存，或通过 Compose 验证实际同步。Windows 测试使用复制快照模拟目录切换，Linux CI 会运行实际软链接切换。
