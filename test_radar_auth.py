import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.responses import JSONResponse
from radar_auth import RadarAuth, REQUIRED_SCOPE

BASE = 'https://radar.example.test'
ISSUER = 'https://issuer.example.test/'
USER = 'test|allowed'

class AuthTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.badkey = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.calls = 0
        async def inner(scope, receive, send):
            self.calls += 1
            await JSONResponse({'inner': True})(scope,receive,send)
        self.app = RadarAuth(inner,base=BASE,issuer=ISSUER,audience=BASE+'/mcp',allowed_user=USER,
            jwks=SimpleNamespace(get_signing_key_from_jwt=lambda token:SimpleNamespace(key=self.key.public_key())))

    def token(self,key=None,**kwargs):
        c = {'iss':ISSUER,'aud':BASE+'/mcp','sub':USER,'exp':int(time.time())+300,'scope':REQUIRED_SCOPE}
        c.update(kwargs)
        return jwt.encode(c,key or self.key,algorithm='RS256')

    async def request(self,token=None,path='/mcp',method='POST',headers=None):
        if headers is None: headers = {} if token is None else {'Authorization':'Bearer '+token}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url=BASE) as client:
            return await client.request(method,path,headers=headers)

    async def test_valid(self):
        self.assertEqual((await self.request(self.token())).status_code,200);self.assertEqual(self.calls,1)
    async def test_missing(self):
        r=await self.request();self.assertEqual(r.status_code,401);self.assertIn('resource_metadata',r.headers['www-authenticate']);self.assertEqual(self.calls,0)
    async def test_signature(self): self.assertEqual((await self.request(self.token(key=self.badkey))).status_code,401)
    async def test_expired(self): self.assertEqual((await self.request(self.token(exp=int(time.time())-60))).status_code,401)
    async def test_issuer(self): self.assertEqual((await self.request(self.token(iss='https://other.test/'))).status_code,401)
    async def test_audience(self): self.assertEqual((await self.request(self.token(aud='https://council.example.test/mcp'))).status_code,401)
    async def test_wrong_subject(self): self.assertEqual((await self.request(self.token(sub='test|other'))).status_code,403)
    async def test_scope(self): self.assertEqual((await self.request(self.token(scope='consult:gemini'))).status_code,403)
    async def test_scope_list(self): self.assertEqual((await self.request(self.token(scope=[REQUIRED_SCOPE]))).status_code,403)
    async def test_metadata(self):
        r=await self.request(path='/.well-known/oauth-protected-resource/mcp',method='GET');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['resource'],BASE+'/mcp');self.assertEqual(self.calls,0)
    async def test_health(self): self.assertEqual((await self.request(path='/health',method='GET')).status_code,200)
    async def test_bad_scheme(self): self.assertEqual((await self.request(headers={'Authorization':'Basic abc'})).status_code,401)
    async def test_duplicate(self): self.assertEqual((await self.request(headers=[('Authorization','Bearer '+self.token()),('Authorization','Bearer '+self.token())])).status_code,401)
    async def test_other_path(self): self.assertEqual((await self.request(self.token(),path='/other')).status_code,404)
    def test_bad_config(self):
        with self.assertRaises(ValueError): RadarAuth(None,base=BASE,issuer=ISSUER,audience='wrong',allowed_user=USER)
    def test_missing_env(self):
        with patch.dict('os.environ',{'RENDER_EXTERNAL_URL':BASE},clear=True):
            with self.assertRaises(KeyError): RadarAuth.from_env(None)
