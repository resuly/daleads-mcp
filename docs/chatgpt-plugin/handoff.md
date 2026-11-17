# DA Leads ChatGPT 插件候选包交接

准备日期：2026-10-04。当前交付物是可换发布账号的 portable Agent Plugins 候选包，状态是 candidate_only。本次没有连接 ChatGPT 账号、没有进入 OpenAI dashboard、没有部署生产端点、没有提交审核，也没有创建新的云资源或付费动作。

## 本次已完成

- plugin/plugin.json 使用根级 portable manifest，插件稳定名为 daleads-da-search，展示名为 DA Leads，发布方默认写作 Limon Tech。
- plugin/mcp.json 只有一个 streamable-http MCP server，服务名为 daleads-da-search，候选地址为 https://daleads.com.au/integrations/chatgpt/mcp。
- plugin/skills/daleads-da-search/SKILL.md 只指导 search_das、get_da、nearby_das。它明确说明 search_das 不接受 keyword，也不允许个人信息、写操作或权限绕过。
- 审核元数据含 5 个正向与 3 个反向英文案例。案例覆盖支持的状态、地域、日期、类别、住宅过滤与 WGS84 附近搜索。
- 复用了 ../da_leads/static/img/pwa-icon-192.png、pwa-icon-512.png 和 static/favicon.svg。192/512 PNG 为方形、满足官方至少 48px 的图标形态；32px favicon SVG 仅作为来源资产保留，没有拿来当上架图标。DA Leads 仓库根部未找到单独的许可证文件，素材为该产品仓库已跟踪的品牌文件，最终对外使用仍由产品所有者确认。
- scripts/build_chatgpt_plugin.py 在构建临时副本时替换端点和发布方，不改源 plugin/。默认生成 candidate ZIP、SHA-256 校验文件和 readiness JSON；报告始终把生产部署、录屏和 ready_to_submit 标为未完成。
- tests/test_plugin_package.py 校验 portable 结构、三工具范围、5+3 案例、图标尺寸、ZIP 根路径、校验和、发布方替换、禁止占位/凭据以及源文件不被改写。
- 主代理已在产品侧完成 OAuth/会话桥的本地技术准备：授权码 S256、resource 与 iss 校验、15 分钟 access token、30 天 refresh token 轮换与 revoke、0600 SQLite 中只存 token 摘要和 DA 用户/key ID；不存原 API key 或密码。过期记录在 authorize/token 操作中清理。生产 host、真实 client、域名验证和 ChatGPT 真账号仍未接入。

## 构建与验证

从插件仓库运行：

~~~bash
PATH=/Users/bwwan3/Documents/GitHub/da_leads/.venv/bin:$PATH \
bash /Users/bwwan3/Documents/GitHub/limon-ops/bin/py \
/Users/bwwan3/Documents/GitHub/daleads-mcp-chatgpt-plugin/scripts/build_chatgpt_plugin.py \
--endpoint https://daleads.com.au/integrations/chatgpt/mcp \
--publisher-name "Limon Tech" \
--output-dir /tmp/daleads-chatgpt-plugin
~~~

如果只是更换执行 ChatGPT/OpenAI dashboard 操作的账号、但仍由 Limon Tech 作为公司发布方，保持 publisher-name 不变，并在 dashboard 选择最终的 organization/project 与已验证 Developer identity。只有法律发布主体或展示名确实变化时才替换 publisher-name；正式端点变更时替换 endpoint。输出 ZIP 的根部应直接包含 plugin.json、mcp.json、skills/ 和 assets/，不应多一层 plugin/。

~~~
PATH=/Users/bwwan3/Documents/GitHub/da_leads/.venv/bin:$PATH \
bash /Users/bwwan3/Documents/GitHub/limon-ops/bin/py \
-m pytest /Users/bwwan3/Documents/GitHub/daleads-mcp-chatgpt-plugin/tests/test_plugin_package.py
~~~

## 主代理接手事项

已实现接入点、实际环境变量、复测和回滚步骤见 [host-integration.md](host-integration.md)。2026-10-04 全套本地测试 **114 passed**；桌面授权与手机取消浏览器流程已通过。以上使用模拟身份与 API 响应，真实 ChatGPT 接入仍待验收。

1. 由代码负责人把本地 OAuth/会话桥挂到 DA 站点的 /integrations/chatgpt，并确认安装顺序位于现有 SessionMiddleware 之后；生产开关必须显式设置 DALEADS_CHATGPT_PLUGIN_ENABLED=1。
2. 配置 issuer、store 和 CLIENTS_JSON。CLIENTS_JSON 只允许精确 client ID 到 redirect URI 的映射，不能用通配符；当前设计采用预配置 public OAuth client，token endpoint authentication 为 none，不启用 DCR/CIMD 自动发现。最终 callback 由账号 owner 在 dashboard 复制并核对。
3. 由代码负责人完成真实 host 的 HTTPS Streamable HTTP 验证，确保只暴露 search_das、get_da、nearby_das，且 search_das 仍不能增加 keyword 参数。
4. 由 Bo 确认 OAuth 会话存储、令牌保护、日志脱敏、删除与公开保留政策；本批只记录已有实现证据，不猜测法律文本中的额外期限。
5. 在真实已登录连接上执行 test-cases.md 的 8 个案例，录制 recording-script.md，得到 reviewer 可访问的 HTTPS 录屏地址。没有录屏地址前不要在 manifest 中填示例 URL。
6. 在 OpenAI dashboard 选择已经验证的 Developer identity，完成域名验证、MCP 连接扫描、工具 issue 处理与 Review details。审核凭据只填 dashboard 的安全表单，不进入 ZIP。
7. Bo 批准生产认证边界与公开隐私补充后，再把真实实现信息写入公开页面并提交。

发布方、账单账户、OpenAI organization/project/plugin_asdk_app 等 ID 由最后执行 dashboard 操作的人在安全界面填写，本交接不记录这些值。stdio 入口和既有行为保持；主代理的请求级 ContextVar/override 属于服务端批次，包装脚本不会复制或修改这些源文件。

官方依据：[Package your plugin](https://developers.openai.com/plugins/build/plugins) 与 [Upload and submit your plugin](https://developers.openai.com/plugins/deploy/submission)。
