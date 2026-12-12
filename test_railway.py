import os, sys, socket, subprocess, time, unittest, urllib.request, urllib.error, json, tempfile, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from railway_start import args_from_env
from server import DEMO_ID, trusted_image, trusted_video
ROOT=Path(__file__).resolve().parent
TOKEN='test_only_abcdefghijklmnopqrstuvwxyz'
class RailwayTests(unittest.TestCase):
 def test_env_auto_detection(self):
  args=args_from_env({'PORT':'8765','RAILWAY_TCP_PROXY_DOMAIN':'example.proxy.rlwy.net','RAILWAY_TCP_PROXY_PORT':'12345','METROTUBE_ACCESS_TOKEN':TOKEN,'METROTUBE_DEMO':'1'})
  self.assertEqual(args[args.index('--public-url')+1], 'http://example.proxy.rlwy.net:12345/m/'+TOKEN)
  self.assertIn('--demo',args);self.assertIn('--fallback',args);self.assertNotIn('--setup',args);self.assertIn('--remux',args)
 def test_setup_and_public_opt_in(self):
  env={'METROTUBE_PUBLIC_URL':'http://example.proxy.rlwy.net:12345'}
  self.assertIn('--setup',args_from_env(env)); self.assertNotIn('--setup',args_from_env(dict(env,METROTUBE_ALLOW_PUBLIC='1')))
  with self.assertRaises(ValueError):args_from_env(dict(env,METROTUBE_ACCESS_TOKEN='short'))
 def test_url_validation(self):
  self.assertTrue(trusted_video('https://rr1.googlevideo.com/videoplayback'));self.assertTrue(trusted_image('https://i.ytimg.com/vi/a/default.jpg'))
  for url in ['http://rr1.googlevideo.com/x','https://rr1.googlevideo.com.evil.net/x','https://rr1.googlevideo.com:8080/x','https://user@rr1.googlevideo.com/x','https://127.0.0.1/x']:
   self.assertFalse(trusted_video(url),url)
 def exercise(self,setup=False):
  with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
  base='http://127.0.0.1:'+str(port);prefix='/m/'+TOKEN
  env={k:v for k,v in os.environ.items() if not k.startswith(('METROTUBE_','RAILWAY_'))};env.update(PORT=str(port),METROTUBE_DEMO='1',METROTUBE_PUBLIC_URL=base)
  if not setup:env['METROTUBE_ACCESS_TOKEN']=TOKEN
  proc=subprocess.Popen([sys.executable,str(ROOT/'railway_start.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  def get(path,headers=None,method='GET'):return urllib.request.urlopen(urllib.request.Request(base+path,headers=headers or {},method=method),timeout=4)
  try:
   for i in range(50):
    try:
     with get('/health') as r:health=json.load(r)
     break
    except OSError:time.sleep(.1)
   else:self.fail('launcher failed')
   self.assertEqual(health['configured'],not setup)
   with self.assertRaises(urllib.error.HTTPError) as e:get('/watch?v='+DEMO_ID)
   self.assertEqual(e.exception.code,503 if setup else 404)
   if setup:return
   with get(prefix+'/feeds/api/videos?q=MetroTube') as r:
    raw=r.read();ET.fromstring(raw);self.assertIn((base+prefix+'/watch?v='+DEMO_ID).encode(),raw)
   with get(prefix+'/watch?v='+DEMO_ID) as r:j=json.load(r)
   url=j['formats'][0]['url'];self.assertTrue(url.startswith(base+prefix+'/stream/'))
   with get(url[len(base):],{'Range':'bytes=0-1'}) as r:self.assertEqual(r.status,206);self.assertEqual(len(r.read()),2)
   with get(prefix+'/img/vi/'+DEMO_ID+'/hqdefault.jpg') as r:self.assertTrue(r.read().startswith(b'\xff\xd8'))
   with self.assertRaises(urllib.error.HTTPError) as e:get(prefix+'wrong/watch?v='+DEMO_ID)
   self.assertEqual(e.exception.code,404)
  finally:proc.terminate();proc.wait(timeout=5)
 def test_beta_http_and_video_range(self):self.exercise()
 def test_setup_http(self):self.exercise(setup=True)
if __name__=='__main__':unittest.main(verbosity=2)
