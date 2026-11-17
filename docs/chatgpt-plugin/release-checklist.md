# DA Leads ChatGPT 插件发布清单

状态基线：本地候选包已能构建；生产连接、ChatGPT 真账号、域名验证、录屏与公开提交均未完成。每一项都要留下可复核证据后再勾选。

## 本地代码与包

- [x] 根级 plugin/plugin.json 使用 Agent Plugins schema，稳定名为 daleads-da-search。
- [x] 根级 plugin/mcp.json 使用 streamable-http，只声明一个 DA Leads server。
- [x] 插件说明只承诺 search_das、get_da、nearby_das，并明确 search_das 不支持 keyword。
- [x] 5 个正向、3 个反向英文审核案例已写入 manifest，并与 docs/chatgpt-plugin/test-cases.md 一致。
- [x] commerce 为 false；插件没有数字订阅、sale 或 upgrade 流程。
- [x] 品牌图标为 DA Leads 仓库已有方形 PNG，未用 imagegen 生成新品牌图。
- [x] 构建脚本能替换发布方和端点，生成 ZIP、SHA-256 与 readiness JSON。
- [x] ZIP 内没有凭据、账号 ID、OAuth secret、示例域名、占位词或 apps/.app.json/hooks。
- [x] 本批包装脚本不改现有 stdio 配置和服务源文件；主代理的服务端兼容改动由其批次单独验证。

## 生产服务与认证

- [ ] 候选 MCP host 已部署，并用真实 HTTPS Streamable HTTP 请求验证。
- [ ] MCP server 只暴露 search_das、get_da、nearby_das，工具 schema 与 package 案例一致。
- [ ] OAuth 2.1 issuer https://daleads.com.au/integrations/chatgpt 已挂载，且通过 authorization-server discovery、回调、令牌交换、会话桥和注销路径验证。
- [ ] 本地 OAuth 技术实现的 S256、resource 与 iss 校验、15 分钟 access token、30 天 refresh 轮换与 revoke 已在生产配置中核对。
- [ ] SQLite token store 的 0600 权限、token 摘要存储、过期清理与错误日志脱敏已有部署证据；没有存原 API key 或密码。
- [ ] 已证明现有付费 DA Leads 账号能够登录并只得到其服务端权限允许的结果。
- [ ] 已验证安装插件不授予 API entitlement，不可调用个人信息字段，不可执行写操作或跨账号访问。
- [ ] OAuth 会话存储、令牌轮换、日志脱敏、删除和公开保留期限已由 Bo 根据真实实现确认；公开隐私文本没有超出证据。
- [ ] 生产监控、失败告警、速率限制和回滚路径已记录在产品侧部署材料中。

## OpenAI dashboard 与审核

- [ ] 使用已验证的 Limon Tech Developer identity 或 Bo 批准的替换发布身份。
- [ ] 完成 DA Leads 域名验证，且网站、支持、隐私和条款 URL 可从审核环境访问。
- [ ] 上传构建出来的 candidate ZIP，确认 metadata & skills 检查无未处理 issue。
- [ ] 在 MCPs 中连接真实端点，完成认证并等待 tool scan；修复阻塞问题后重新扫描。
- [ ] 8 个案例在真实连接上逐一跑通；反向案例证明不会调用不适用工具。
- [ ] 录屏脚本完成，视频 URL 对 reviewer 可访问；视频不包含密钥、个人信息或未授权账户画面。
- [ ] Reviewer credentials 只在 dashboard 的 Review details 安全表单录入。
- [ ] Bo 确认生产认证边界、隐私补充与公开文案后，再提交审核。
- [ ] 审核通过后由 owner 选择 publish 时机，并保存 package version、scan 和 publication 证据。

官方字段与提交流程以 [Package your plugin](https://developers.openai.com/plugins/build/plugins) 和 [Upload and submit your plugin](https://developers.openai.com/plugins/deploy/submission) 为准。上传成功不等于可以提交；本地 readiness 报告把部署和录屏分开记录。
