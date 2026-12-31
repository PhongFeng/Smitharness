# Smitharness 部署手册

## 1. 服务器（Ubuntu + Go + PostgreSQL + Nginx）

1. 编译服务端：`cd server && go build -o smitharness-server ./cmd/smitharness-server`
2. 安装服务与 Nginx 片段：`sudo bash deploy/install-server.sh /path/to/smitharness-server`
3. 发布官网与控制台静态包：`sudo bash deploy/publish-web.sh /path/to/repo /path/to/console-dist.tgz 3`
4. 验证：`curl -fsS https://smitharness.agentrib.com/healthz` 返回 `{"status":"ok"}`。
5. （可选 · Unreal 5.9 大产物外置存储）在 `/etc/smitharness/server.env` 中追加 S3/R2 或自建 Garage 兼容凭据（纯 Go SigV4 直传直下；`deploy/nginx-smitharness.conf` 已内置 `location ^~ /smitharness-builds/` 反代 `127.0.0.1:3900`）：
   - `SMITHARNESS_S3_ENDPOINT=http://127.0.0.1:3900`（或 Cloudflare R2 端点 `https://<account>.r2.cloudflarestorage.com`）
   - `SMITHARNESS_S3_REGION=garage`（或 R2 `auto`）
   - `SMITHARNESS_S3_BUCKET=smitharness-builds`
   - `SMITHARNESS_S3_ACCESS_KEY_ID=...`
   - `SMITHARNESS_S3_SECRET_ACCESS_KEY=...`
   - `SMITHARNESS_S3_PUBLIC_ENDPOINT=https://smitharness.agentrib.com`（浏览器与算力节点直连访问的公开根地址）

## 2. 算力节点（Python 3.12 + 游戏引擎 + 建模工具）

1. 系统标准目录安装：
   - `/Applications/Godot.app`（及对应官方 Export Templates 至 `~/Library/Application Support/Godot/export_templates/<ver>/`）
   - Node 22+（构建 `engine/` 启用 Smitharness Engine）
   - （可选 · Unreal 5.9 原生节点）Unreal Engine 5.9 + Git LFS + `ffmpeg`，并在 `config.yaml` 的 `unreal:` 段配置 `engine_root`、`ddc_dir`、`platforms` 与 `mcp_port`
   - `/Applications/Blender.app`（Blender 5.3；实时 Blender MCP 由 `BlenderMCPManager` 在 `blender_3d` 任务期间按需启停，无需常驻 LaunchAgent）
   - `/Applications/Google Chrome.app`
   - 已登录的 Codex CLI、Qoder CN CLI、Antigravity CLI (`agy`) 与 Claude Code CLI (`claude`)
2. 独立 Python 3.12 虚拟环境：`~/.smitharness/venv`，安装 `agent/`（`uv pip install -e ~/.smitharness/repo/agent`）。
3. 配置 `~/.smitharness/config.yaml`（参考 `deploy/agent.example.yaml`），保存节点令牌至 `~/.smitharness/node.token`（`chmod 600`）。
4. 可选配置 GitHub 自动建仓与推送：
   - 将 `~/.ssh/smitharness_github.pub` 添加到 GitHub 账号 SSH Keys（用于 `git push`）。
   - 如需控制台一键自动建仓，将带 `Repository: Administration (Read & Write)` 权限的 Fine-grained PAT 写入 `~/.smitharness/github.token`（`chmod 600`）。
5. 探测工具链：`~/.smitharness/venv/bin/smitharness-agent check --config ~/.smitharness/config.yaml`
6. 加载常驻 LaunchAgent：`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.smitharness.agent.plist`
