import argparse, json, re, shutil, subprocess, tempfile, unittest, urllib.parse
from pathlib import Path
from xml.etree import ElementTree as ET
from unittest.mock import patch
from server import Provider, DEMO, DEMO_ID, DEMO_CH, Unavailable, ventry, centry, single, NS, ROOT

class V102(unittest.TestCase):
 def test_legacy_entry_ids(self):
  root=ET.fromstring(single(ventry(DEMO,'http://localhost:8765')))
  ns={'a':'http://www.w3.org/2005/Atom','yt':'http://gdata.youtube.com/schemas/2007','m':'http://search.yahoo.com/mrss/'}
  self.assertEqual(root.find('a:id',ns).text.rsplit(':',1)[1],DEMO_ID)
  group=root.find('m:group',ns)
  names=[e.tag.split('}',1)[-1] for e in group]
  self.assertLess(names.index('content'),names.index('description'))
  self.assertEqual(root.find('m:group/yt:uploaderId',ns).text,DEMO_CH)
  ch=ET.fromstring(single(centry({'id':DEMO_CH,'title':'Channel'},'http://localhost:8765')))
  self.assertEqual(ch.find('a:id',ns).text.rsplit(':',1)[1],DEMO_CH)
 def test_primary_parser_contract(self):
  # Reproduce the original VideoRequestCallback's exact marker and split sequence.
  origin='http://localhost:8765';url=origin+'/stream/'+DEMO_ID+'.mp4?itag=18&compat=1'
  raw=json.dumps({'url_encoded_fmt_stream_map':'itag=18&url='+urllib.parse.quote(url,safe='')+'&sig=compat','formats':[{'url':url,'itag':18}]})
  marker='"url_encoded_fmt_stream_map":';i=raw.index(marker);start=raw.index('"',i+len(marker)+1)+1;end=raw.index('"',start+50)
  fields=dict(tuple(x.split('=')[:2]) for x in raw[start:end].split('&'))
  self.assertEqual(fields['itag'],'18');self.assertEqual(urllib.parse.unquote(fields['url'])+'&signature='+fields['sig'],url+'&signature=compat')
  self.assertEqual(re.search(r'"url": "(?P<link>[^"]+itag=(?P<fmt>\d+)[^"]+)"',raw).group('link'),url)
 def test_refresh_cache(self):
  p=Provider(argparse.Namespace(demo=False,fallback=True,remux=False,max_minutes=10,tv_clients='tv_samsung'))
  base={'url':'https://rr1.googlevideo.com/videoplayback','protocol':'https','ext':'mp4','vcodec':'avc1.42001e','acodec':'mp4a.40.2','height':360,'fps':30}
  with patch.object(p,'extract',side_effect=[{'formats':[base]},{'formats':[dict(base,url=base['url']+'?new=1')]}]) as e:
   self.assertEqual(p.streams(DEMO_ID)[18][0]['url'],base['url']);self.assertEqual(p.streams(DEMO_ID)[18][0]['url'],base['url']);self.assertEqual(p.streams(DEMO_ID,refresh=True)[18][0]['url'],base['url']+'?new=1');self.assertEqual(e.call_count,2)
 def test_tv_fallback_no_formats(self):
  p=Provider(argparse.Namespace(demo=False,fallback=True,remux=False,max_minutes=10,tv_clients='tv_samsung'))
  base={'url':'https://rr1.googlevideo.com/videoplayback','protocol':'https','ext':'mp4','vcodec':'avc1.42001e','acodec':'mp4a.40.2','height':360,'fps':30}
  with patch.object(p,'extract',side_effect=[{'formats':[]},{'formats':[base]}]) as e:
   self.assertEqual(p.streams(DEMO_ID)[18][0],base);self.assertEqual(e.call_args_list[0].kwargs['client'],'tv_samsung');self.assertNotIn('client',e.call_args_list[1].kwargs)
 @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg unavailable')
 def test_remux_fixture(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);video=d/'v.mp4';audio=d/'a.m4a'
   subprocess.run(['ffmpeg','-loglevel','error','-y','-i',str(ROOT/'demo.mp4'),'-an','-c','copy',str(video)],check=True)
   subprocess.run(['ffmpeg','-loglevel','error','-y','-i',str(ROOT/'demo.mp4'),'-vn','-c','copy',str(audio)],check=True)
   p=Provider(argparse.Namespace(demo=False,cache_mb=32,max_minutes=10));p.files=d
   # No remote access: exercise ffmpeg and validation on local sample files.
   with patch.object(p,'info',return_value={'duration':8}):
    result=p.remux(DEMO_ID,18,({'url':str(video)},{'url':str(audio)}));self.assertTrue(result.exists());self.assertFalse(list(d.glob('*.part.mp4')))
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(result)]));self.assertEqual({x['codec_name'] for x in probe['streams']},{'h264','aac'})

if __name__=='__main__':unittest.main(verbosity=2)
