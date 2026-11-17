# DA Leads ChatGPT 插件隐私补充草稿

这份文字是供 Bo 和主代理根据真实实现审阅的草稿，不是已经发布的法律文本。它只描述本批已经确定的产品边界；公开政策中的 OAuth 会话存储与数据保留细节必须以真实生产配置和安全证据为准。

## 产品用途与范围

DA Leads ChatGPT 插件用于通过远程 MCP 连接查询和读取发展申请。正式连接只应公开 search_das、get_da 和 nearby_das 三项只读工具：

- search_das 接收已支持的州、council、类别、suburb、postcode、日期、状态、住宅过滤和分页参数。它没有自由文本 keyword 参数。
- get_da 读取一个发展申请 ID。
- nearby_das 接收 WGS84 纬度、经度、半径、类别、日期、状态和分页参数。

插件不创建、修改、删除或购买任何东西，不处理插件内数字订阅、sale 或 upgrade。安装插件不授予 DA Leads API 权益；返回内容仍由连接账号和服务端 entitlement、rights 与数据源规则决定。

## 信息范围

为了执行用户请求，正式实现可能向 DA Leads MCP host 发送上述工具实际接受的筛选参数和记录 ID。服务返回的字段以实际 provider response 为准，可能包括申请地址、suburb、postcode、council、州、类别、日期、状态、坐标、距离、来源链接和文件链接。插件不应索取、显示或推断申请人的姓名、电话、电子邮件或其他个人联系方式。

用户通过现有付费 DA Leads 账号完成 OAuth 2.1 登录时，服务只应在该账号已有的服务端权限内返回结果。插件安装本身不扩大访问范围，不能跨账号查看资料，也不能绕过计划或权限限制。

## 认证与会话

候选 issuer 为 https://daleads.com.au/integrations/chatgpt，候选 MCP endpoint 为 https://daleads.com.au/integrations/chatgpt/mcp。这两个地址在正式部署、OAuth discovery、回调、令牌交换和 DA 会话桥完成前都不能被公开文本写成已上线事实。

主代理的本地技术准备采用授权码 S256、resource 与 iss 校验、15 分钟 access token、30 天 refresh token 轮换与 revoke。token store 只应在 0600 SQLite 中保存 token 摘要及 DA 用户/key ID，不保存原 API key 或密码；authorize/token 操作会清理过期记录。这些实现事实仍需在生产 host 与真实 ChatGPT 流程中验证。

OAuth 会话保存位置、令牌类型、加密方式、轮换、日志脱敏、删除流程和公开保留期限必须以最终实现和安全审阅证据为准。本草稿不承诺任何尚未确认的保存期限、删除 SLA 或存储供应商。Bo 确认后，才把这些事实写入隐私政策和 dashboard 提交材料。

## 上架前核对

1. 以真实登录流程证明现有付费账号可以授权，并核对拒绝、注销、过期和无权限响应。
2. 检查请求日志、错误日志和录屏不包含密码、API key、OAuth secret、cookie、内部 ID 或未授权的个人信息。
3. 根据真实 session bridge 设计补充收集、用途、共享方、保存和删除表述。
4. 由 Bo 审核公开隐私政策、条款和 support URL，再上传最终 package。

公开页面目前已有 [DA Leads Privacy Policy](https://daleads.com.au/privacy) 和 [Terms of Service](https://daleads.com.au/terms)；本补充不能代替产品侧对真实 ChatGPT OAuth 实现的法律与安全审核。
