"""Catch the actual Streamlit/Starlette response ordering incompatibility."""
import unittest,asyncio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import Response
from starlette.routing import Route
from streamlit.web.server.starlette.starlette_gzip_middleware import MediaAwareGZipMiddleware

class WebCompatibility(unittest.TestCase):
    def test_static_identity_response_starts_before_its_body(self):
        async def icon(request):
            return Response(b'fixture-image',media_type='image/png',headers={'Content-Encoding':'identity'})
        app=Starlette(routes=[Route('/favicon.png',icon)],middleware=[Middleware(MediaAwareGZipMiddleware)])
        messages=[]
        async def run():
            async def send(message):messages.append(message)
            async def receive():return {'type':'http.request','body':b'','more_body':False}
            scope={'type':'http','method':'GET','path':'/favicon.png','raw_path':b'/favicon.png',
                   'query_string':b'','root_path':'','headers':[(b'accept-encoding',b'gzip')],
                   'scheme':'http','server':('test',80),'client':('test',1234),'http_version':'1.1',
                   'asgi':{'version':'3.0'}}
            await app(scope,receive,send)
        asyncio.run(run())
        self.assertEqual(messages[0]['type'],'http.response.start')
        self.assertEqual(messages[0]['status'],200)
        self.assertEqual(b''.join(m.get('body',b'') for m in messages[1:]),b'fixture-image')
