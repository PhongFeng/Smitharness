# Smitharness v2 部署手册

## 1. 服务器（`agentrib` · Ubuntu + Go + PostgreSQL + Nginx）

1. 编译服务端：`cd server && go build -o smitharness-server ./cmd/smitharness-server`
2. 安装服务与 Nginx 片段：`sudo bash deploy/install-server.sh /path/to/smitharness-server`
3. 发布官网与控制台静态包：`sudo bash deploy/publish-web.sh /path/to/repo /path/to/console-dist.tgz 3`
4. 验证：`curl -fsS https://smitharness.agentrib.com/healthz` 返回 `{"status":"ok","version":"2.0.0"}`。

## 2. 算力节点（`mac-mini` · Apple Silicon + Python 3.12 + Godot 4 + Blender 4.5 LTS）

1. 系统标准目录安装：
   - `/Applications/Godot.app`（及对应官方 Export Templates 至 `~/Library/Application Support/Godot/export_templates/<ver>/`）
   - `/Applications/Blender.app`（Blender 4.5 LTS）
   - `/Applications/Google Chrome.app`
   - 已登录的 Codex CLI 与 Qoder CN CLI
2. 独立 Python 3.12 虚拟环境：`~/.smitharness/venv`，安装 `agent/`（`uv pip install -e ~/.smitharness/repo/agent`）。
3. 配置 `~/.smitharness/config.yaml`（参考 `deploy/agent.example.yaml`），保存节点令牌至 `~/.smitharness/node.token`（`chmod 600`）。
4. 可选配置 GitHub 自动建仓与推送：
   - 将 `~/.ssh/smitharness_github.pub` 添加到 GitHub 账号 SSH Keys（用于 `git push`）。
   - 如需控制台一键自动建仓，将带 `Repository: Administration (Read & Write)` 权限的 Fine-grained PAT 写入 `~/.smitharness/github.token`（`chmod 600`）。
5. 探测工具链：`~/.smitharness/venv/bin/smitharness-agent check --config ~/.smitharness/config.yaml`
6. 加载常驻 LaunchAgent：`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.smitharness.agent.plist`
