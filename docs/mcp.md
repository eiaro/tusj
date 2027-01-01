# Connect an MCP client to Tusj

Tusj can serve Model Context Protocol tools at `http://<tusj-host>:8000/mcp`.
The optional endpoint runs inside the existing backend with stateless Streamable HTTP and JSON responses.
It is disabled by default.

Tusj is designed for trusted private networks. Do not expose Tusj directly to the public internet, even when token authentication is enabled. For remote access, use a trusted VPN or an appropriately secured access gateway. Use HTTPS when transmitting authentication tokens over untrusted networks.

[Shared token authentication](../README.md#shared-token-authentication) is disabled by default.
When enabled, send `Authorization: Bearer <token>` with every MCP request, including initialization.
The shared token grants full application access, including REST administration.
To require it only for MCP, set [`auth.scope: mcp`](../README.md#token-only-for-mcp).
Without authentication, anyone who can reach the backend can use its configured plugins,
read inventory data and submit jobs.
Keep port 8000 off the public internet. Host and Origin checks help protect browsers
against DNS rebinding, but a native client can set its own headers. Restrict access at
the network boundary and require confirmation in your client before printing.

## Enable the endpoint

Add this section to `config.yaml`, replacing the example with the exact hostname or
IP address and port clients will use. Restart the backend after editing.

```yaml
mcp:
  enabled: true
  allowed_hosts:
    - "tusj.local:8000"
    - "192.168.1.42:8000"
```

Loopback addresses (`localhost`, `127.0.0.1` and `[::1]` on port 8000) are allowed
automatically. Native clients can omit Origin. If sent, it must be an HTTP origin
for an allowed host and port. No extra port, service or Compose change is needed.
Remove the section or set `enabled: false` and restart to disable MCP.

## Claude Desktop with mcp-remote

Enable MCP above and [generate and configure the shared token](../README.md#shared-token-authentication).
Install Node.js on the client. Store the following single line in a private file readable
only by your user, replacing the placeholder with your token.

```text
Authorization: Bearer YOUR_GENERATED_TOKEN
```

Add this entry to `claude_desktop_config.json`. Replace the host and absolute header file
path. On Windows, use an absolute path such as `C:/Users/you/.tusj-header`.

```json
{
  "mcpServers": {
    "tusj": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote@0.18.3", "http://tusj.local:8000/mcp",
        "--transport", "http-only", "--allow-http",
        "--header-file", "/Users/you/.tusj-header", "--silent"
      ]
    }
  }
}
```

Use `--allow-http` only on a trusted private LAN. For HTTPS, change the URL and remove
that flag. The [mcp-remote header file](https://github.com/punkpeye/mcp-remote#custom-headers)
keeps the token out of process arguments. Restart Claude Desktop after changing the file.
Confirm that `list_printers` works before submitting a job.

## Connect without authentication

Choose Streamable HTTP and enter `http://tusj.local:8000/mcp`. For clients using
the following JSON format, add the server to your client settings.

```json
{
  "mcpServers": {
    "tusj": {"type": "http", "url": "http://tusj.local:8000/mcp"}
  }
}
```

For example, using the official Python SDK from the backend requirements, preview
a quick label on a configured printer whose ID is `png`.

```python
import asyncio
import base64
from pathlib import Path
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def preview():
    async with streamable_http_client("http://tusj.local:8000/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            print((await client.call_tool("list_printers", {})).structuredContent)
            result = await client.call_tool("preview_label", {
                "label_type": "quick_label.text", "values": {"title": "Workshop"}, "printer": "png"
            })
            print(result.structuredContent)
            if not result.isError:
                image = next(c for c in result.content if c.type == "image")
                Path("preview.png").write_bytes(base64.b64decode(image.data))

asyncio.run(preview())
```

## Tools

- `list_label_types` returns active labels, fields, lookup and validation information,
  media requirements and resolved printer defaults. Names can include translations.
- `list_printers` returns printer IDs, configured media, availability and the system default.
  Availability is a connection check and cannot confirm the loaded roll.
- `search_label_options` accepts a label type, lookup field, query and optional `lang`.
  For example, with InvenTree configured, use
  `{"label_type":"inventree.part","field":"part","query":"R-10K"}`.
  Pass the returned option's `value` as `values.part`.
- `preview_label` returns native PNG content and `dimensions_mm` without submitting a job.
  Use `lang` for the label language (`en` or `nb`). Omit `printer` to use the
  label, plugin or system default in that order.
- `print_label` takes the same arguments and optional `copies` (1–50, default 1).
  To try it safely, explicitly select a **Save as image** printer. Check Recent prints
  for the returned job ID. A `saved` result means a PNG was written. A `sent`
  result confirms transmission only. If the connection drops or the outcome is
  unknown, check the printer and job history before deciding whether to submit again.
  Never automatically retry a print submission.
