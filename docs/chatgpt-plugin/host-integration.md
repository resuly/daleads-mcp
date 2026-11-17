# 服务端接入与复测

2026-10-04 本地候选实现；本文件没有授权生产部署。正式部署前按 `limon-ops/AGENTS.md` 对认证/隐私批次做一次独立 review，修 P0/P1，再向 Bo 展示实际 diff 和部署方案取得确认。

## 已实现的接入点

真源是独立 `daleads-mcp` 仓库的 `daleads_plugin/`，不要在 DA 产品仓库复制 `mcp_server.py`。本地工作树为 `daleads-mcp-chatgpt-plugin`、分支 `codex/chatgpt-plugin-prep`，基于 `067e3c235674d01b9b8cad85df6794526c67c244`。代码尚未 commit/push；交接源码 ZIP 同时保存已修改和新增文件，可在另一台机器继续。

产品部署批次需要在 DA 网站环境安装这份经过 review 的源码，然后在 `da_leads/app.py` 的 `app.add_middleware(SessionMiddleware, ...)` 后加入：

```python
from daleads_plugin.daleads_bridge import install as install_chatgpt_plugin
install_chatgpt_plugin(app)
```

这两行尚未写入产品工作树。`install` 默认关闭；启用后要求 issuer 与 DA `APP_URL` 同源。挂载组合保留宿主原 lifespan，服务借用现有签名 session 中的 user_id，只读取其已拥有、有效且明确含 `DA_LIST_API` 的 API key。多个合格 key 在授权页选择，不创建 key，不把网站 Pro 当作 API 权限，不使用管理员兜底 key。

运行时需要由部署负责人在安全环境设置：

| 环境变量 | 值的来源 |
|---|---|
| `DALEADS_CHATGPT_PLUGIN_ENABLED` | 显式设置为 `1` 才启用 |
| `DALEADS_PLUGIN_ISSUER` | 正式同源 HTTPS 前缀；候选为 `https://daleads.com.au/integrations/chatgpt` |
| `DALEADS_PLUGIN_STORE` | 服务用户可写的持久 SQLite 文件绝对路径；新建文件 0600，父目录应为该用户私有目录 |
| `DALEADS_PLUGIN_CLIENTS_JSON` | JSON 对象：预配置 public client ID 对应精确 callback URL 数组；从最终 OpenAI MCP 管理页核对，无通配符 |

固定 scope 是 `da:read`，resource 为 issuer 加 `/mcp`。token endpoint auth method 为 `none`，配合授权码 S256 PKCE；没有 DCR/CIMD 自动注册。授权回调带 `iss`。不用把 API key、密码或 token 写进配置样例、提交包、终端输出或交接文档。

本地 token store 只存 SHA-256 token 摘要、DA 用户/key ID 与授权元数据。access token 15 分钟，refresh token 每次换新、有效 30 天，重用已轮换 refresh 会撤销同一 family；revoke 也撤销 family。每个 MCP 请求重新核对原 key 权限。过期记录在 authorize/token 请求清理。生产保留政策、用户删除流程、备份保留、限流与日志脱敏要在正式部署批次补齐证据，不把本地行为当成公开法律承诺。

## 验证入口

运行本地测试和候选包构建时，进入源码根目录，使用该机器的 Python 环境；在 Limon Ops 机器上通过 `bash <limon-ops>/bin/py` 执行。需要 `pytest` 和项目依赖；浏览器预览还需要 `uvicorn`、Playwright 及 Chromium。

```text
bash <limon-ops>/bin/py scripts/restore_handoff_links.py
bash <limon-ops>/bin/py -m pytest -q
bash <limon-ops>/bin/py scripts/build_chatgpt_plugin.py --output-dir <temporary-directory>
bash <limon-ops>/bin/py scripts/preview_chatgpt_plugin.py
```

源码 ZIP 只保存 canonical skill 文件，解压后先用 `restore_handoff_links.py` 还原原仓库 `.agents/skills` 和 `.claude/skills` 的相对软链接。它不会覆盖任何现有文件或不同链接；在干净 Git 工作树中原链接已存在时可重复运行。Windows 要启用创建软链接的权限，沿用原仓库的环境要求。

预览只监听 `127.0.0.1:8151`，使用临时目录与模拟身份/响应，完全不访问生产账户/API。桌面 1512×772 DPR2 授权和手机 390×844 DPR2 取消均已实测。曾发现 `no-referrer` 使浏览器 POST 的 Origin 为 null；已改成 `same-origin`，保留严格 Origin 与 CSRF 校验，并重跑浏览器成功。

正式 HTTPS 应验证以下实际响应，而不是仅检查 HTTP 200：

- `/.well-known/oauth-authorization-server/integrations/chatgpt`：issuer、授权/token/revoke 端点、S256、scope、`iss` 支持。
- `/.well-known/oauth-protected-resource/integrations/chatgpt/mcp`：resource 与 authorization_servers 对齐。
- 未授权请求 `/integrations/chatgpt/mcp`：401 和可访问的 `WWW-Authenticate` discovery URL。
- 真实登录→授权→回调→token→initialize→tools/list→tools/call，只列三工具，带真实账户的现有权限与额度。
- 错误回调、错误 PKCE、跨用户/跨 key、过期/撤销、refresh 重用、无 API 权限、额度耗尽均被正确处理。
- 已有 stdio 的 36 工具及 DA 网站原登录/启动/页面路径正常，依赖锁定与 `pip check` 通过；实际生产环境版本需单独核对。

## 回滚与交接边界

关闭 `DALEADS_CHATGPT_PLUGIN_ENABLED` 并重启可停用挂载；必要时回滚这两行宿主接入及本批依赖。保留 SQLite 备份的处理需遵从确定后的保留/删除政策；不要直接删库。未部署时没有生产 token 需要迁移。

当前准备未改变收费、数据源、公开字段或 Project API 边界。提交包只含 portable manifest、远程地址、skill 和品牌素材，不含服务端代码或任何 OpenAI 账号绑定。源码交接 ZIP 只供实施者使用，不上传为 OpenAI 插件包。运行时 wheel 仍沿用基础仓库 0.4.1 版本，它是本地构建验收物；本轮不附送、不发布到 PyPI，后续正式软件 release 按已有版本合同统一处理。
