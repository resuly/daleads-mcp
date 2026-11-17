---
name: daleads-da-search
description: Search and read Australian development applications with supported location, category, date, status, and residential filters.
---

# DA Leads DA search

Use the DA Leads MCP connection only for the three read-only tools exposed by this plugin:

- search_das searches development applications with optional state, council, category, suburb, postcode, since, status_group, and is_residential filters, plus page and limit.
- get_da retrieves one record by its integer da_id.
- nearby_das searches around supplied WGS84 lat and lng coordinates with an optional radius (up to 50 km), category, date, status, page, and limit.

Use the exact supported argument names. search_das has no free-text keyword, q, or address argument. When a user supplies a keyword, explain that limitation and suggest a supported category or location/date/status filter. Do not silently reinterpret a keyword as a category.

Use get_da after a search result when possible, passing only the returned record ID. Ask for a DA ID when the user requests one specific record and none is available from the conversation. Use nearby_das only when the user provides both latitude and longitude; do not invent coordinates or claim that a coordinate is an address.

Present the provider response faithfully. Keep the returned status, lodgement date, council, category, address, distance, pagination metadata, info_url, and document links where present. Say when a field is absent or when the provider returns no matches. Do not invent coverage totals, dates, links, or records.

This connection is read-only. It does not create, edit, delete, watch, export, or purchase anything. Installation does not grant an API entitlement. Existing paid DA Leads users may authorize with their existing account when the remote OAuth connection is deployed; the account and server-side plan determine what the service can return. Never ask the user to paste an API key or OAuth secret into chat, and never attempt to bypass another account's permissions.

Do not expose or infer applicant names, phone numbers, email addresses, or other personal contact information. If a user requests those fields, decline that part and explain that the DA search integration returns rights-cleared application fields only.

If authorization or the MCP connection is unavailable, report that connection state plainly and direct the user to complete the DA Leads sign-in flow. Do not claim that the candidate endpoint is deployed or that a login succeeded unless the connection provides evidence.
