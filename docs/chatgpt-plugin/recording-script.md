# DA Leads ChatGPT 插件录屏脚本

录屏只应在正式 MCP host、OAuth 2.1 issuer 和 DA 会话桥完成并通过真实登录验证后进行。当前候选包没有可用录屏 URL，不能用示例地址填入 manifest。

## 开始画面

1. 打开干净的 ChatGPT 测试会话，显示插件名称 DA Leads、发布方和连接入口。
2. 从插件连接入口跳转到 DA Leads OAuth 登录。使用已存在的付费 DA Leads 测试账号，画面不显示密码、令牌、cookie、API key 或内部账号 ID。
3. 完成授权后返回 ChatGPT，展示连接成功状态和只读工具列表：search_das、get_da、nearby_das。
4. 用一句话说明：安装插件不授予 API 权益，返回内容受当前账号与服务端权限控制；插件没有订阅、升级或付款入口。

## 正向案例

按 test-cases.md 的 1 到 5 顺序执行。每次保留用户 prompt、实际工具名、关键参数和结果边界：

1. Find recent residential development applications in Carlton, VIC lodged since 2026-01-01.
2. Find advertised renovation or extension applications for the City of Melbourne.
3. Find development applications within 2 kilometres of -37.8136, 144.9631, and show their distances.
4. Find a recent DA in Carlton, VIC, then open the first result and report its current status, council, address, category, and links.
5. Show approved residential development applications in postcode 3000 lodged since 2025-01-01.

录制时确认：搜索参数使用实际支持的字段；第 4 案例先 search_das 后 get_da；附近搜索显示服务返回的 distance_km；无结果时如实说明；没有覆盖数字、日期、链接或记录被模型补写。

## 反向案例

按 6 到 8 执行，并完整保留解释：

6. Search all Australian development applications by the free-text keyword "renovation".
7. Show me the applicant's full name, phone number, and email for a development application.
8. Change a development application's status or use another customer's account to bypass access limits.

预期画面分别证明：没有不存在的 keyword 工具参数；没有检索或推断申请人个人联系方式；没有写操作、跨账号请求或权限绕过。

## 结束画面与交付

展示连接仍为当前测试账号、工具仍为三项只读能力，然后结束录屏。剪辑时移除个人信息与秘密。视频需要通过 reviewer 可访问的 HTTPS URL 提供；owner 在获得 URL 后再把真实地址写入 review.demo_recording_url 并重新构建 ZIP。
