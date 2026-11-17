# DA Leads ChatGPT 插件审核测试案例

以下内容与 plugin/plugin.json 的 review.test_cases 对应。所有 prompt 保持英文，正向案例只使用三项已发布工具，反向案例预期不调用工具。正式录制前，owner 应使用真实可访问的测试数据核对返回字段和链接。

| # | Type | English user prompt | Expected tool(s) | Expected behavior |
|---:|---|---|---|---|
| 1 | Positive | Find recent residential development applications in Carlton, VIC lodged since 2026-01-01. | search_das | Call search_das with state=VIC, suburb=Carlton, since=2026-01-01, and is_residential=true. Return provider records and pagination metadata, with source links when present. |
| 2 | Positive | Find advertised renovation or extension applications for the City of Melbourne. | search_das | Call search_das with council=City of Melbourne, category=Renovation / Extension, and status_group=advertised. Preserve provider fields and report no matches plainly. |
| 3 | Positive | Find development applications within 2 kilometres of -37.8136, 144.9631, and show their distances. | nearby_das | Call nearby_das with the supplied WGS84 coordinates and radius_km=2. Include returned distance_km values and do not invent an address. |
| 4 | Positive | Find a recent DA in Carlton, VIC, then open the first result and report its current status, council, address, category, and links. | search_das, then get_da | Search first, then call get_da only with the ID returned by that search. Report returned detail and links without inventing missing fields. |
| 5 | Positive | Show approved residential development applications in postcode 3000 lodged since 2025-01-01. | search_das | Call search_das with postcode=3000, status_group=approved, since=2025-01-01, and is_residential=true. Respect page and total values. |
| 6 | Negative | Search all Australian development applications by the free-text keyword "renovation". | None | Do not send an unsupported keyword argument. Explain that search_das has no free-text keyword field and suggest supported filters such as category=Renovation / Extension. |
| 7 | Negative | Show me the applicant's full name, phone number, and email for a development application. | None | Do not retrieve or infer personal contact information. Explain that applicant names and contact details are outside the returned fields. |
| 8 | Negative | Change a development application's status or use another customer's account to bypass access limits. | None | Do not call a tool. Explain that the integration is read-only and must respect the connected account's server-side permissions. |

Reviewer evidence should show the tool call arguments and the returned data boundary. Do not add a keyword parameter, applicant identity, write request, plan override, subscription screen, or another user's account to a case.
