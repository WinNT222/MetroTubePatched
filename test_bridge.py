import argparse, json, os, re, socket, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from server import DEMO_ID, DEMO_CH, DEMO_PL, Provider, NS
ROOT=Path(__file__).resolve().parent
AT={'a':'http://www.w3.org/2005/Atom','yt':'http://gdata.youtube.com/schemas/2007','media':'http://search.yahoo.com/mrss/','open':'http://a9.com/-/spec/opensearch/1.1/'}
class Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
  cls.origin='http://127.0.0.1:'+str(port);cls.proc=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--bind','127.0.0.1','--port',str(port),'--public-url',cls.origin,'--demo'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(50):
   try:urllib.request.urlopen(cls.origin+'/health',timeout=.2).close();break
   except OSError:time.sleep(.1)
  else:raise RuntimeError('demo server did not start')
 @classmethod
 def tearDownClass(cls):cls.proc.terminate();cls.proc.wait(timeout=5)
 def get(self,path,headers=None,method='GET'):
  return urllib.request.urlopen(urllib.request.Request(self.origin+path,headers=headers or {},method=method),timeout=5)
 def feed(self,path):
  with self.get(path) as r:return ET.fromstring(r.read())
 def test_search_and_entry(self):
  root=self.feed('/feeds/api/videos?q=MetroTube&start-index=1&max-results=10');e=root.find('a:entry',AT);self.assertIsNotNone(e);self.assertEqual(e.find('media:group/yt:videoid',AT).text,DEMO_ID);self.assertEqual(e.find('media:group/media:content',AT).get('{'+AT['yt']+'}format'),'1');self.assertEqual(self.feed('/feeds/api/videos/'+DEMO_ID).tag,'{'+AT['a']+'}entry')
 def test_browse(self):
  for path in ['/feeds/api/standardfeeds/US/most_popular','/feeds/api/standardfeeds/top_rated','/feeds/api/playlists/PL33B40BCEFC842DD7','/feeds/api/users/'+DEMO_CH+'/uploads','/feeds/api/playlists/'+DEMO_PL]:
   self.assertIsNotNone(self.feed(path).find('a:entry',AT),path)
 def test_comments_channel_playlist(self):
  for path in ['/feeds/api/videos/'+DEMO_ID+'/comments','/feeds/api/channels?q=demo','/feeds/api/playlists/snippets?q=demo']:
   self.assertIsNotNone(self.feed(path).find('a:entry',AT),path)
  self.assertEqual(self.feed('/feeds/api/users/'+DEMO_CH).find('a:title',AT).text,'MetroTube test')
 def test_playback_and_range(self):
  with self.get('/watch?v='+DEMO_ID+'&nomobile=1') as r:
   raw=r.read().decode();j=json.loads(raw);url=j['formats'][0]['url'];self.assertRegex(raw,r'"url": "[^"]+itag=18[^"]+"');self.assertIn('url_encoded_fmt_stream_map',j)
  path=url[len(self.origin):]
  with self.get(path,{'Range':'bytes=0-1'}) as r:self.assertEqual(r.status,206);self.assertEqual(len(r.read()),2);self.assertTrue(r.headers['Content-Range'].startswith('bytes 0-1/'))
  with self.get(path,method='HEAD') as r:self.assertEqual(int(r.headers['Content-Length']),(ROOT/'demo.mp4').stat().st_size);self.assertEqual(r.read(),b'')
  with self.get(path) as r:self.assertEqual(r.read(),(ROOT/'demo.mp4').read_bytes())
 def test_thumbnails(self):
  with self.get('/img/vi/'+DEMO_ID+'/hqdefault.jpg') as r:self.assertEqual(r.headers['Content-Type'],'image/jpeg');self.assertTrue(r.read().startswith(b'\xff\xd8'))
 def test_login_rejected(self):
  with self.get('/auth/disabled') as r:self.assertIn(b'No passwords',r.read())
  with self.assertRaises(urllib.error.HTTPError) as c:self.get('/feeds/api/users/default/favorites')
  self.assertEqual(c.exception.code,401)
 def test_format_selection(self):
  p=Provider(argparse.Namespace(demo=False,remux=False,max_minutes=15));base={'url':'https://rr1.googlevideo.com/videoplayback','protocol':'https','ext':'mp4','vcodec':'avc1.42001e','acodec':'mp4a.40.2','height':360}
  result=p.available({'formats':[base,dict(base,has_drm=True,height=720),dict(base,url='https://example.com/video',height=720),dict(base,vcodec='vp9',height=720)]});self.assertEqual(result[18][0],base);self.assertNotIn(22,result);self.assertNotIn(36,result)
if __name__=='__main__':unittest.main(verbosity=2)
