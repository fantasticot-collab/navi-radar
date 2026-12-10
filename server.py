"""Navi Radar authentication-only test. No external observation calls."""
import os
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from radar_auth import RadarAuth

port = int(os.getenv('PORT', '8000'))
mcp = FastMCP('Navi Radar', host='0.0.0.0', port=port,
              stateless_http=True, json_response=True)

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                    idempotentHint=True, openWorldHint=False))
def radar_status() -> dict:
    """Check authenticated Navi Radar connectivity; no observation API calls."""
    return {'status': 'ok', 'version': '0.2.2-auth-test',
            'mode': 'authentication_test', 'observation_api_calls': 0}

app = RadarAuth.from_env(mcp.streamable_http_app())
if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=port, access_log=False)
