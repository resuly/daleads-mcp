# DA Leads ChatGPT 插件部署草稿配置

这是给主代理和代码负责人的实施草稿，不是生产凭据。当前没有 organization、project、account、plugin_asdk_app、client 或 secret ID，也没有从 .env 读取任何值。

~~~yaml
plugin_name: daleads-da-search
display_name: DA Leads
publisher_name: Limon Tech
transport: streamable-http
mcp_endpoint_candidate: https://daleads.com.au/integrations/chatgpt/mcp
oauth_issuer_candidate: https://daleads.com.au/integrations/chatgpt
exposed_tools:
  - search_das
  - get_da
  - nearby_das
oauth_scope: da:read
deployment_state: not_deployed
oauth_state: local_technical_preparation_complete_production_not_deployed
review_recording_state: not_provided
~~~

## 实现边界

MCP host 需要实际提供 HTTPS Streamable HTTP，并把三项工具的名称、参数和只读行为与 plugin/mcp.json、plugin.json 和 test-cases.md 对齐。search_das 不得通过新增 keyword 或自由文本地址参数扩大本批范围。

主代理本地 OAuth 技术准备包括授权码 S256、resource 与 iss 校验、固定 da:read scope、15 分钟 access token、30 天 refresh token 轮换与 revoke、0600 SQLite token store，以及只保存 token 摘要和 DA 用户/key ID 的边界。生产 host 必须在现有 DA 站 SessionMiddleware 之后挂载 /integrations/chatgpt，并显式设置 DALEADS_CHATGPT_PLUGIN_ENABLED=1。

生产配置需要提供 issuer、store 和 CLIENTS_JSON。CLIENTS_JSON 只允许精确 client ID 到 redirect URI 的映射，不能用通配符；当前设计采用预配置 public OAuth client，token endpoint authentication 为 none，不启用 DCR/CIMD 自动发现。固定 scope 为 da:read；最终 callback 由账号 owner 在 dashboard 复制并核对。实际挂载、环境变量和复测步骤见 [host-integration.md](host-integration.md)。

## 构建时配置

正式 host 确认后，用构建参数替换候选地址。构建脚本仍会在 readiness report 中标注 endpoint_deployment.status=not_deployed，因为本地构建不能证明线上认证、工具扫描或录屏已完成：

~~~bash
PATH=/Users/bwwan3/Documents/GitHub/da_leads/.venv/bin:$PATH \
bash /Users/bwwan3/Documents/GitHub/limon-ops/bin/py \
/Users/bwwan3/Documents/GitHub/daleads-mcp-chatgpt-plugin/scripts/build_chatgpt_plugin.py \
--endpoint https://daleads.com.au/integrations/chatgpt/mcp \
--publisher-name "Limon Tech" \
--output-dir /tmp/daleads-chatgpt-plugin
~~~

实际执行必须替换成已部署且由 Bo 批准的 HTTPS host；不要把示例域名、凭据或 ID 写进 manifest、ZIP 或日志。

## 上线顺序

1. 代码负责人部署远程 host 与 OAuth 2.1 服务，完成端到端真实登录和只读权限验证。
2. 在 ChatGPT dashboard 完成 developer identity 与域名验证，再连接 MCP 并扫描工具。
3. 用真实测试账号完成 8 个案例，录制 reviewer 可访问的演示。
4. 由 Bo 确认隐私补充、认证边界和公开文案。
5. 用最终 publisher name 与 endpoint 重建 ZIP，保存 SHA-256 和 readiness report，输入 dashboard 的 reviewer details 后提交。

此草稿不触发生产部署、云资源创建、付费、账号操作或审核提交；stdio 入口和既有行为继续保持。
