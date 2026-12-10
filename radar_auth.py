"""OAuth resource protection; no secrets in source."""
import os
from urllib.parse import urlsplit
import jwt
from jwt import PyJWKClient
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

REQUIRED_SCOPE = 'read:radar'


def https_origin(value):
    p = urlsplit(value)
    if (p.scheme != 'https' or not p.hostname or p.username or p.password
            or p.path not in ('', '/') or p.query or p.fragment):
        raise ValueError('Expected HTTPS origin without path or credentials')
    return value.rstrip('/')


class RadarAuth:
    def __init__(self, inner, *, base, issuer, audience, allowed_user, jwks=None):
        self.inner = inner
        self.base = https_origin(base)
        self.issuer = https_origin(issuer) + '/'
        self.resource = self.base + '/mcp'
        self.metadata = self.base + '/.well-known/oauth-protected-resource/mcp'
        if audience != self.resource or not allowed_user.strip():
            raise ValueError('Invalid OAuth audience or missing allowed user')
        self.audience = audience
        self.allowed_user = allowed_user
        self.jwks = jwks if jwks is not None else PyJWKClient(
            self.issuer + '.well-known/jwks.json', timeout=10)

    @classmethod
    def from_env(cls, inner):
        base = os.environ.get('RENDER_EXTERNAL_URL') or os.environ['RADAR_BASE_URL']
        return cls(inner, base=base, issuer=os.environ['OAUTH_ISSUER'],
                   audience=os.environ['OAUTH_AUDIENCE'],
                   allowed_user=os.environ['ALLOWED_USER_ID'])

    def verify(self, token):
        signing_key = self.jwks.get_signing_key_from_jwt(token)
        return jwt.decode(token, signing_key.key, algorithms=['RS256'],
                          audience=self.audience, issuer=self.issuer,
                          options={'require': ['exp', 'iss', 'aud', 'sub']})

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            await self.inner(scope, receive, send)
            return
        if scope['type'] != 'http':
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            return
        path = scope['path']
        if scope['method'] in ('GET', 'HEAD'):
            if path == '/health':
                await JSONResponse({'status': 'ok'})(scope, receive, send)
                return
            if path in ('/.well-known/oauth-protected-resource',
                        '/.well-known/oauth-protected-resource/mcp'):
                await JSONResponse({'resource': self.resource,
                    'authorization_servers': [self.issuer],
                    'scopes_supported': [REQUIRED_SCOPE],
                    'bearer_methods_supported': ['header']})(scope, receive, send)
                return
        challenge = f'Bearer resource_metadata="{self.metadata}", scope="{REQUIRED_SCOPE}"'
        try:
            headers = [v for k, v in scope['headers'] if k.lower() == b'authorization']
            if len(headers) != 1 or len(headers[0]) > 16384:
                raise ValueError('Missing or invalid authorization')
            scheme, token = headers[0].decode('ascii').split(' ', 1)
            if scheme.lower() != 'bearer' or not token:
                raise ValueError('Invalid bearer token')
            claims = await run_in_threadpool(self.verify, token)
        except Exception:
            await JSONResponse({'error': 'Unauthorized'}, status_code=401,
                headers={'WWW-Authenticate': challenge})(scope, receive, send)
            return
        if not isinstance(claims, dict) or claims.get('sub') != self.allowed_user:
            await JSONResponse({'error': 'Access denied'}, status_code=403)(scope, receive, send)
            return
        raw = claims.get('scope')
        scopes = raw.split() if isinstance(raw, str) else []
        if REQUIRED_SCOPE not in scopes:
            await JSONResponse({'error': 'Insufficient scope'}, status_code=403,
                headers={'WWW-Authenticate': challenge + ', error="insufficient_scope"'})(scope, receive, send)
            return
        if path != '/mcp':
            await JSONResponse({'error': 'Not found'}, status_code=404)(scope, receive, send)
            return
        await self.inner(scope, receive, send)
