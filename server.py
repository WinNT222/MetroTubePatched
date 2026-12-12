#!/usr/bin/env python3
"""MetroTube WP7.5 compatibility bridge. Public videos only, no Google API key."""
import argparse, collections, hmac, concurrent.futures, datetime, hashlib, html, io, json, logging, os, re, shutil, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT=Path(__file__).resolve().parent
VID=re.compile(r'^[A-Za-z0-9_-]{11}$'); CHAN=re.compile(r'^UC[A-Za-z0-9_-]{22}$'); PLAY=re.compile(r'^[A-Za-z0-9_-]{12,100}$')
NS='xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://gdata.youtube.com/schemas/2007" xmlns:media="http://search.yahoo.com/mrss/" xmlns:openSearch="http://a9.com/-/spec/opensearch/1.1/" xmlns:gd="http://schemas.google.com/g/2005"'
DEMO_ID='DemoMetro01'; DEMO_CH='UCMetroTubeDemoChannel00'; DEMO_PL='PLMetroTubeDemo2026'; DEMO={'id':DEMO_ID,'title':'MetroTube compatibility test','description':'Offline test video. This is a locally generated sample, not a YouTube upload.','channel':'MetroTube test','channel_id':DEMO_CH,'duration':8,'view_count':1,'like_count':0,'upload_date':'20261212'}
LOG=logging.getLogger('metro')
class Unavailable(Exception):pass
class ExpiredStream(Unavailable):pass

def text(x):
 # XML 1.0 does not allow control characters or unpaired surrogates.
 return escape(''.join(c for c in str('' if x is None else x) if c in '\t\r\n' or 0x20<=ord(c)<=0xd7ff or 0xe000<=ord(c)<=0xfffd or 0x10000<=ord(c)<=0x10ffff))
def attr(x):return quoteattr(''.join(c for c in str(x or '') if c in '\t\r\n' or 0x20<=ord(c)<=0xd7ff or 0xe000<=ord(c)<=0xfffd or 0x10000<=ord(c)<=0x10ffff))
def tag(n,x):return '<'+n+'>'+text(x)+'</'+n+'>'
def number(x):
 try:return max(0,min(2147483647,int(x or 0)))
 except (ValueError,TypeError,OverflowError):return 0

def date(v):
 raw=v.get('upload_date') or v.get('release_date')
 try:return datetime.datetime.strptime(raw,'%Y%m%d').strftime('%Y-%m-%dT00:00:00.000Z')
 except (TypeError,ValueError):pass
 try:return datetime.datetime.fromtimestamp(v.get('timestamp') or v.get('release_timestamp'),datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
 except (TypeError,ValueError,OverflowError,OSError):return '1970-01-01T00:00:00.000Z'

def channel_id(c):
 c=str(c or '')
 if CHAN.fullmatch(c):return c
 if re.fullmatch(r'[A-Za-z0-9_-]{22}',c):return 'UC'+c
 if re.fullmatch(r'@[A-Za-z0-9_.-]{1,100}',c):return c
 return ''

def author(v):return v.get('channel') or v.get('uploader') or v.get('title') or 'Unknown channel'
def ventry(v,o,pos=None):
 i=v['id'];c=channel_id(v.get('channel_id') or v.get('uploader_id'));name=author(v);title=v.get('title') or i;d=date(v);desc=v.get('description') or '';view=number(v.get('view_count'));likes=number(v.get('like_count'));duration=number(v.get('duration'));thumb=o+'/img/vi/'+i+'/hqdefault.jpg';watch=o+'/watch?v='+i
 # The original streaming XmlReader reads media:group children in document order.
 return '<entry>'+tag('id','tag:youtube.com,2008:video:'+i)+tag('published',d)+tag('updated',d)+tag('title',title)+ '<author>'+tag('name',name)+tag('uri',o+'/feeds/api/users/'+c)+tag('yt:userId',c)+'</author>'+('<yt:position>'+str(pos)+'</yt:position>' if pos else '')+'<link rel="alternate" href='+attr('https://www.youtube.com/watch?v='+i)+'/>'+'<link rel="http://gdata.youtube.com/schemas/2007#video.related" href='+attr(o+'/feeds/api/videos/'+i+'/related')+'/>'+'<gd:comments><gd:feedLink href='+attr(o+'/feeds/api/videos/'+i+'/comments')+' countHint="0"/></gd:comments><media:group>'+tag('media:title',title)+'<media:credit role="uploader" yt:display='+attr(name)+'>'+text(c)+'</media:credit>'+'<media:content url='+attr(watch)+' type="application/x-shockwave-flash" yt:format="1" duration="'+str(duration)+'"/>'+tag('media:description',desc)+'<media:thumbnail url='+attr(thumb)+' width="480" height="360"/><yt:duration seconds="'+str(duration)+'"/>'+tag('yt:videoid',i)+tag('yt:uploaded',d)+tag('yt:uploaderId',c)+'</media:group><yt:statistics viewCount="'+str(view)+'" favoriteCount="0"/><yt:rating numLikes="'+str(likes)+'" numDislikes="0"/><yt:accessControl action="comment" permission="denied"/><yt:accessControl action="rate" permission="denied"/></entry>'

def centry(c,o):
 i=channel_id(c.get('channel_id') or c.get('id') or c.get('uploader_id'));name=c.get('channel') or c.get('uploader') or c.get('title') or i;thumb=o+'/channel-image/'+urllib.parse.quote(i,safe='');d=date(c)
 return '<entry>'+tag('id','tag:youtube.com,2008:user:'+i)+tag('published',d)+tag('updated',d)+tag('title',name)+'<author>'+tag('name',name)+tag('uri',o+'/feeds/api/users/'+i)+tag('yt:userId',i)+'</author>'+tag('yt:username',i)+tag('yt:firstName',name)+tag('yt:aboutMe',c.get('description'))+tag('yt:location','')+'<yt:statistics viewCount="'+str(number(c.get('view_count')))+'" subscriberCount="'+str(number(c.get('channel_follower_count')))+'"/><media:thumbnail url='+attr(thumb)+'/><gd:feedLink rel="http://gdata.youtube.com/schemas/2007#user.uploads" href='+attr(o+'/feeds/api/users/'+i+'/uploads')+' countHint="'+str(number(c.get('playlist_count')))+'"/></entry>'

def pentry(v,o):
 i=v['id'];c=channel_id(v.get('channel_id') or v.get('uploader_id'));d=date(v)
 return '<entry>'+tag('id','tag:youtube.com,2008:playlist:'+i)+tag('published',d)+tag('updated',d)+tag('title',v.get('title') or i)+tag('summary',v.get('description'))+'<author>'+tag('name',author(v))+tag('yt:userId',c)+'</author>'+tag('yt:countHint',number(v.get('playlist_count') or v.get('n_entries')))+tag('yt:playlistId',i)+'</entry>'

def comment_entry(v,o,video):
 i=str(v.get('id') or 'comment');c=channel_id(v.get('author_id'));d=date(v)
 return '<entry>'+tag('id',o+'/feeds/api/videos/'+video+'/comments/'+urllib.parse.quote(i,safe=''))+tag('published',d)+tag('updated',d)+tag('content',v.get('text'))+'<author>'+tag('name',v.get('author') or 'YouTube user')+tag('uri',o+'/feeds/api/users/'+c)+tag('yt:userId',c)+'</author></entry>'

def atom(entries,start=1,total=None,limit=10,next_url=None):
 total=len(entries) if total is None else total
 return '<?xml version="1.0" encoding="utf-8"?><feed '+NS+'>'+tag('id','MetroTube')+tag('updated','1970-01-01T00:00:00.000Z')+tag('title','MetroTube')+tag('openSearch:totalResults',total)+tag('openSearch:startIndex',start)+tag('openSearch:itemsPerPage',limit)+('<link rel="next" href='+attr(next_url)+'/>' if next_url else '')+''.join(entries)+'</feed>'
def single(entry):return '<?xml version="1.0" encoding="utf-8"?>'+entry.replace('<entry>','<entry '+NS+'>',1)

class Cache:
 def invalidate(self,key):
  with self.lock:self.data.pop(key,None)
 def __init__(self,limit=256):self.data=collections.OrderedDict();self.limit=limit;self.lock=threading.RLock();self.inflight={}
 def get(self,key,ttl,fn):
  with self.lock:
   v=self.data.get(key)
   if v and v[0]>time.monotonic():self.data.move_to_end(key);return v[1]
   future=self.inflight.get(key);leader=future is None
   if leader:future=concurrent.futures.Future();self.inflight[key]=future
  if not leader:return future.result(timeout=180)
  try:
   value=fn()
   with self.lock:
    self.data[key]=(time.monotonic()+ttl,value);self.data.move_to_end(key)
    while len(self.data)>self.limit:self.data.popitem(last=False)
   future.set_result(value);return value
  except BaseException as e:future.set_exception(e);raise
  finally:
   with self.lock:self.inflight.pop(key,None)

class Provider:
 def __init__(self,args):self.a=args;self.cache=Cache(32);self.images=Cache(16);self.slots=threading.BoundedSemaphore(2);self.mux_slot=threading.BoundedSemaphore(1);self.files=ROOT/'cache';self.files.mkdir(exist_ok=True)
 def extract(self,url,flat=False,limit=30,comments=False,client=None):
  import yt_dlp
  opts={'quiet':True,'no_warnings':True,'skip_download':True,'socket_timeout':20,'retries':1,'extractor_retries':1,'playlistend':limit,'extract_flat':'in_playlist' if flat else False,'noplaylist':not flat,'getcomments':comments,'cachedir':False,'ignoreerrors':False,'ignore_no_formats_error':True,'extractor_args':{'youtube':{'max_comments':['20','20','0','0']}}}
  if client and client!='default':opts['extractor_args']['youtube']['player_client']=client.split(',')
  if shutil.which('node'):opts['js_runtimes']={'node':{'path':shutil.which('node')}}
  try:
   if not self.slots.acquire(timeout=10):raise Unavailable('Extractor busy; retry shortly')
   try:
    with yt_dlp.YoutubeDL(opts) as y:return y.extract_info(url,download=False) or {}
   finally:self.slots.release()
  except Exception as e:
   message=str(e).lower()
   reason='account or IP verification required' if 'sign in' in message or 'bot' in message else 'video unavailable' if 'unavailable' in message else 'upstream extraction failed'
   LOG.warning('YouTube extraction: %s (%s)',reason,type(e).__name__)
   raise Unavailable('YouTube: '+reason) from e
 def listing(self,url,limit=40):
  data=self.cache.get(('list',url,limit),300,lambda:self.extract(url,True,limit));return [x for x in (data.get('entries') or []) if x]
 def search(self,q,limit,kind='video'):
  if self.a.demo:return [DEMO] if kind=='video' and (not q or 'test' in q.lower() or 'metro' in q.lower() or 'mango' in q.lower() or 'popular' in q.lower() or 'video' in q.lower()) else ([{'id':DEMO_CH,'title':'MetroTube test','channel_id':DEMO_CH}] if kind=='channel' else [{'id':DEMO_PL,'title':'Demo playlist','channel_id':DEMO_CH,'playlist_count':1}] if kind=='playlist' else [])
  q=q.strip()[:160] or 'popular videos';limit=min(100,max(1,limit))
  if kind=='video':return [x for x in self.listing('ytsearch%d:%s'%(limit,q),limit) if VID.fullmatch(str(x.get('id',''))) and x.get('ie_key') not in ('YoutubeTab','YoutubePlaylist')]
  code='EgIQAg==' if kind=='channel' else 'EgIQAw=='
  url='https://www.youtube.com/results?'+urllib.parse.urlencode({'search_query':q,'sp':code})
  entries=self.listing(url,limit)
  if kind=='channel':return [x for x in entries if channel_id(x.get('id') or x.get('channel_id')) and not VID.fullmatch(str(x.get('id','')))]
  return [x for x in entries if PLAY.fullmatch(str(x.get('id',''))) and not CHAN.fullmatch(str(x.get('id',''))) and not VID.fullmatch(str(x.get('id','')))]
 def info(self,i,comments=False):
  if self.a.demo:
   if i!=DEMO_ID:raise Unavailable('Unknown demo video')
   return dict(DEMO,comments=[{'id':'demo1','author':'Offline test','text':'Comments view test. This comment is synthetic.'}])
  if not VID.fullmatch(i):raise Unavailable('Invalid video ID')
  def load():
   if comments:return self.extract('https://www.youtube.com/watch?v='+i,comments=True)
   try:return self.extract('https://www.youtube.com/watch?v='+i,comments=comments,client=self.a.tv_clients)
   except Unavailable:
    if not self.a.fallback:raise
    return self.extract('https://www.youtube.com/watch?v='+i,comments=comments)
  return self.cache.get(('info',i,comments),480,load)
 def channel(self,i):
  if self.a.demo:return {'id':DEMO_CH,'channel_id':DEMO_CH,'title':'MetroTube test','description':'Offline test channel','playlist_count':1}
  i=channel_id(i)
  if not i:raise Unavailable('Invalid channel ID')
  url='https://www.youtube.com/'+('channel/'+i if i.startswith('UC') else i)+'/videos'
  return self.cache.get(('channel',i),600,lambda:self.extract(url,True,1))
 def uploads(self,i,limit,kind='videos'):
  if self.a.demo:return [DEMO] if kind=='videos' else self.search('',limit,'playlist')
  i=channel_id(i)
  if not i:raise Unavailable('Invalid channel ID')
  return self.listing('https://www.youtube.com/'+('channel/'+i if i.startswith('UC') else i)+'/'+kind,limit)
 def playlist(self,i,limit):
  if self.a.demo:return [DEMO]
  if not PLAY.fullmatch(i):raise Unavailable('Invalid playlist ID')
  return [x for x in self.listing('https://www.youtube.com/playlist?list='+i,limit) if VID.fullmatch(str(x.get('id',''))) and x.get('ie_key') not in ('YoutubeTab','YoutubePlaylist')]
 def available(self,v):
  # Never use formats marked DRM, manifests/SABR, or unrecognised hosts.
  def safe(f):
   u=urllib.parse.urlsplit(f.get('url') or '')
   return (f.get('has_drm') in (None,False) and f.get('protocol') in ('https','http') and trusted_video(f.get('url') or ''))
  formats=[f for f in v.get('formats',[]) if safe(f)]
  isavc=lambda f:str(f.get('vcodec','')).startswith(('avc1','h264')) and number(f.get('fps'))<=30
  isaac=lambda f:str(f.get('acodec','')).startswith(('mp4a','aac'))
  progressive=[f for f in formats if isavc(f) and isaac(f) and f.get('ext')=='mp4' and number(f.get('height'))<=720 and 0<number(f.get('height'))]
  audio=sorted([f for f in formats if f.get('vcodec')=='none' and isaac(f)],key=lambda f:number(f.get('abr')),reverse=True)
  video=[f for f in formats if isavc(f) and f.get('acodec')=='none' and 0<number(f.get('height'))<=720]
  out={}
  for itag,lo,h in [(36,1,240),(18,241,360),(22,361,720)]:
   direct=sorted([f for f in progressive if lo<=number(f.get('height'))<=h],key=lambda f:(number(f.get('height')),str(f.get('vcodec','')).startswith(('avc1.42','avc1.4d')), -number(f.get('tbr'))),reverse=True)
   split=sorted([f for f in video if lo<=number(f.get('height'))<=h],key=lambda f:(number(f.get('height')),str(f.get('vcodec','')).startswith(('avc1.42','avc1.4d')), -number(f.get('tbr'))),reverse=True)
   if direct and (not split or not audio or not self.a.remux or number(direct[0].get('height'))>=number(split[0].get('height'))):out[itag]=(direct[0],None)
   elif split and audio and self.a.remux and shutil.which('ffmpeg') and 0<number(v.get('duration'))<=self.a.max_minutes*60:out[itag]=(split[0],audio[0])
   elif direct:out[itag]=(direct[0],None)
  return out
 def streams(self,i,refresh=False):
  if self.a.demo:return {18:(None,None)} if i==DEMO_ID else {}
  if refresh:
   self.cache.invalidate(('info',i,False));self.cache.invalidate(('fallback',i))
  v=self.info(i);out=self.available(v)
  if not out and self.a.fallback:
   v=self.cache.get(('fallback',i),480,lambda:self.extract('https://www.youtube.com/watch?v='+i));out=self.available(v)
  if not out:raise Unavailable('No compatible public non-DRM H.264/AAC MP4 available. Try another video or enable remuxing.')
  return out
 def remux(self,i,itag,pair):
  f,a=pair;target=self.files/(i+'-'+str(itag)+'.mp4')
  with self.mux_slot:
   if target.exists():os.utime(target,None);return target
   max_bytes=self.a.cache_mb*1024*1024
   # Reserve at least half the bounded cache for the temporary file.
   cap=min(max_bytes//2,96*1024*1024)
   for p in sorted(self.files.glob('*.mp4'),key=lambda p:p.stat().st_mtime):
    if sum(x.stat().st_size for x in self.files.glob('*.mp4'))+cap<=max_bytes:break
    try:p.unlink()
    except OSError:pass
   temp=self.files/(i+'-'+str(itag)+'.part.mp4')
   def inp(fmt):
    h=fmt.get('http_headers') or {};headers=''.join(k+': '+str(v).replace('\r','').replace('\n','')+'\r\n' for k,v in h.items() if k.lower() in ('user-agent','referer','origin','accept','accept-language'))
    return (['-rw_timeout','20000000']+(['-headers',headers] if headers else []) if fmt['url'].startswith('https://') else [])+['-i',fmt['url']]
   cmd=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y']+inp(f)+inp(a)+['-map','0:v:0','-map','1:a:0','-c','copy','-movflags','+faststart','-fs',str(cap),str(temp)]
   try:
    subprocess.run(cmd,check=True,timeout=150,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if not temp.exists() or temp.stat().st_size>=cap-1024*1024:raise Unavailable('Video exceeds cache size limit')
    # Reject partial/truncated MP4s instead of serving corrupt playback.
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(temp)],timeout=12))
    length=float(info['format'].get('duration') or 0); expected=number(self.info(i).get('duration'))
    codecs={x.get('codec_name') for x in info.get('streams',[])}
    if not {'h264','aac'}<=codecs or length<=0 or (expected and length<expected-max(2,expected*.03)):raise Unavailable('Incomplete or incompatible video')
    temp.replace(target);return target
   except (subprocess.SubprocessError,OSError) as e:raise Unavailable('Could not mux this video') from e
   finally:
    if temp.exists():temp.unlink(missing_ok=True)

class Handler(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.0';server_version='MangoTubeBridge/1.0.2'
 @property
 def p(self):return self.server.provider
 @property
 def origin(self):return self.server.origin
 def log_message(self,fmt,*args):
  # Never log search queries, beta tokens or account headers.
  LOG.info('%s %s',self.command,args[1] if len(args)>1 else '-')
 def reply(self,status,body=b'',typ='text/plain; charset=utf-8',headers=None):
  if isinstance(body,str):body=body.encode('utf-8')
  self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
  for k,v in (headers or {}).items():self.send_header(k,str(v))
  self.end_headers()
  if self.command!='HEAD' and body:self.wfile.write(body)
 def xml(self,s):self.reply(200,s,'application/atom+xml; charset=utf-8')
 def do_HEAD(self):self.do_GET()
 def do_POST(self):self.reply(403,'Google account changes are not supported by this bridge.')
 def do_DELETE(self):self.do_POST()
 def do_PUT(self):self.do_POST()
 def do_GET(self):
  try:self.route()
  except (BrokenPipeError,ConnectionResetError):pass
  except Unavailable as e:LOG.warning('Upstream request unavailable');self.reply(503,str(e))
  except Exception:LOG.warning('Bridge request failed');self.reply(502,'Compatibility bridge request failed.')
 def route(self):
  if len(self.path)>4096:return self.reply(414)
  u=urllib.parse.urlsplit(self.path);path=u.path;prefix=self.server.prefix
  if path=='/health':return self.reply(200,json.dumps({'ok':True,'version':'1.0.2','node':bool(shutil.which('node')),'ffmpeg':bool(shutil.which('ffmpeg')),'configured':not self.p.a.setup,'demo':self.p.a.demo,'tv_clients':self.p.a.tv_clients,'fallback':self.p.a.fallback,'remux':self.p.a.remux}),'application/json')
  if self.p.a.setup:return self.reply(503,'Configure the Railway TCP proxy and beta access setting first.')
  if prefix:
   if not hmac.compare_digest(path[:len(prefix)].encode('utf-8'),prefix.encode('utf-8')) or not path.startswith(prefix+'/'):return self.reply(404)
   path=path[len(prefix):]
  path=urllib.parse.unquote(path);q=urllib.parse.parse_qs(u.query,max_num_fields=64);get=lambda k,d='':q.get(k,[d])[0];o=self.origin
  if path=='/health':return self.reply(200,'OK')
  if path=='/':return self.reply(200,'MangoTube compatibility bridge. Use the patched XAP. /health')
  if path=='/auth/disabled' or path.startswith('/o/oauth2'):
   return self.reply(200,'<html><body><h2>Google sign-in unavailable</h2><p>MetroTube 2026 works with public videos only. No passwords or credentials are collected. Close this page to continue.</p></body></html>','text/html; charset=utf-8')
  if path.startswith('/legacy/'):return self.reply(204)
  if path.startswith('/unsupported/'):return self.reply(403,'Legacy signature service disabled.')
  if path=='/watch':
   i=get('v');
   if not VID.fullmatch(i):return self.reply(400,'Invalid video ID')
   available=self.p.streams(i);formats=[];maps=[]
   for itag in available:
    url=o+'/stream/'+i+'.mp4?itag='+str(itag)+'&compat=1';
    if itag in (18,36):formats.append({'url':url,'itag':itag})
    maps.append('itag='+str(itag)+'&url='+urllib.parse.quote(url,safe='')+'&sig=compat')
   return self.reply(200,json.dumps({'url_encoded_fmt_stream_map':','.join(maps),'formats':formats},ensure_ascii=True),'text/html; charset=utf-8')
  if path.startswith('/stream/'):
   i=path.rsplit('/',1)[-1].removesuffix('.mp4');itag=number(get('itag','18'))
   if not VID.fullmatch(i):return self.reply(400,'Invalid video ID')
   if self.p.a.demo:
    if i!=DEMO_ID:return self.reply(404)
    return self.local_file(ROOT/'demo.mp4','video/mp4')
   streams=self.p.streams(i);pair=streams.get(itag)
   if not pair:return self.reply(404,'Quality unavailable')
   if pair[1]:return self.local_file(self.p.remux(i,itag,pair),'video/mp4')
   try:return self.proxy_video(pair[0])
   except ExpiredStream:
    # Refresh an expired signed URL once; never bypass access restrictions.
    pair=self.p.streams(i,refresh=True).get(itag)
    if not pair:raise Unavailable('Video quality no longer available')
    if pair[1]:return self.local_file(self.p.remux(i,itag,pair),'video/mp4')
    return self.proxy_video(pair[0])
  if path.startswith('/img/vi/'):
   parts=path.split('/');i=parts[3] if len(parts)==5 else '';img=parts[-1]
   if not VID.fullmatch(i) or img not in ('default.jpg','mqdefault.jpg','hqdefault.jpg','sddefault.jpg'):return self.reply(404)
   if self.p.a.demo:return self.local_file(ROOT/'demo.jpg','image/jpeg')
   return self.image('https://i.ytimg.com/vi/'+i+'/'+img)
  if path.startswith('/channel-image/'):
   i=path.rsplit('/',1)[-1]
   if self.p.a.demo:return self.local_file(ROOT/'demo.jpg','image/jpeg')
   try:
    c=self.p.channel(i);url=c.get('thumbnail') or (c.get('thumbnails') or [{}])[-1].get('url')
    if url and (urllib.parse.urlsplit(url).hostname or '').endswith(('.ytimg.com','.googleusercontent.com')):return self.image(url)
   except Unavailable:pass
   return self.local_file(ROOT/'placeholder.jpg','image/jpeg')
  if not path.startswith('/feeds/api/'):return self.reply(404,'Unknown route')
  start=max(1,min(100,number(get('start-index','1'))));limit=max(1,min(50,number(get('max-results','10'))));want=min(100,start+limit+1);p=self.p;parts=path[len('/feeds/api/'):].strip('/').split('/');kind=parts[0]
  values=[];render=lambda v,idx:ventry(v,o);playlist=False
  if kind=='videos':
   if len(parts)==1:values=p.search(get('q'),want)
   elif VID.fullmatch(parts[1]):
    i=parts[1]
    if len(parts)==2:return self.xml(single(ventry(p.info(i),o)))
    if parts[2]=='comments':values=p.info(i,True).get('comments') or [];render=lambda v,idx:comment_entry(v,o,i)
    elif parts[2]=='related':
     v=p.info(i);values=[x for x in p.search((v.get('title') or '')[:100]+' '+author(v),want) if x.get('id')!=i]
    else:return self.reply(404)
   else:return self.reply(404)
  elif kind=='standardfeeds':
   # The 2013 most-popular/top-rated lists no longer exist. Search-backed discovery.
   category=get('category') or (parts[-1].split('_',2)[-1] if parts[-1].count('_')>1 else '')
   query=('popular '+category+' videos').strip();values=p.search(query,want)
   if 'top_rated' in path:values.sort(key=lambda v:number(v.get('like_count')),reverse=True)
   elif 'most_popular' in path:values.sort(key=lambda v:number(v.get('view_count')),reverse=True)
  elif kind=='channels':values=p.search(get('q'),want,'channel');render=lambda v,idx:centry(v,o)
  elif kind=='users' and len(parts)>=2:
   i=parts[1]
   if i=='default':return self.reply(401,'Google sign-in unavailable')
   if len(parts)==2:return self.xml(single(centry(p.channel(i),o)))
   if parts[2]=='uploads':values=[x for x in p.uploads(i,want) if VID.fullmatch(str(x.get('id',''))) and x.get('ie_key') not in ('YoutubeTab','YoutubePlaylist')]
   elif parts[2]=='playlists':values=[x for x in p.uploads(i,want,'playlists') if PLAY.fullmatch(str(x.get('id','')))];render=lambda v,idx:pentry(v,o)
   elif parts[2] in ('favorites','subscriptions','watch_later','newsubscriptionvideos'):values=[]
   else:return self.reply(404)
  elif kind=='playlists' and len(parts)>=2:
   i=parts[1]
   if i=='snippets':values=p.search(get('q'),want,'playlist');render=lambda v,idx:pentry(v,o)
   else:
    playlist=True;render=lambda v,idx:ventry(v,o,idx)
    if i=='PL33B40BCEFC842DD7':values=p.search('popular videos',want)
    else:values=p.playlist(i,want)
  else:return self.reply(404)
  order=get('orderby');
  if order=='viewCount':values.sort(key=lambda v:number(v.get('view_count')),reverse=True)
  elif order=='rating':values.sort(key=lambda v:number(v.get('like_count')),reverse=True)
  elif order=='published' and any(v.get('upload_date') for v in values):values.sort(key=date,reverse=True)
  selected=values[start-1:start-1+limit];nexturl=None
  if len(values)>start-1+limit:
   qq=dict(q);qq['start-index']=[str(start+limit)];nexturl=o+path+'?'+urllib.parse.urlencode(qq,doseq=True)
  return self.xml(atom([render(v,idx) for idx,v in enumerate(selected,start)],start,len(values),limit,nexturl))
 def image(self,url):
  def fetch():
   if not trusted_image(url):raise Unavailable('Invalid thumbnail host')
   req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'});
   with urllib.request.build_opener(RestrictedRedirect(trusted_image)).open(req,timeout=15) as r:
    if not r.headers.get('Content-Type','').startswith('image/'):raise Unavailable('Thumbnail not available')
    data=r.read(512*1024+1)
    if len(data)>512*1024:raise Unavailable('Thumbnail too large')
    return data,r.headers.get('Content-Type','image/jpeg')
  try:data,typ=self.p.images.get(('img',url),300,fetch);self.reply(200,data,typ)
  except (OSError,Unavailable):self.local_file(ROOT/'placeholder.jpg','image/jpeg')
 def local_file(self,path,typ):
  path=Path(path);size=path.stat().st_size;start=0;end=size-1;r=self.headers.get('Range');status=200
  if r:
   m=re.fullmatch(r'bytes=(\d*)-(\d*)',r.strip())
   if not m or not (m[1] or m[2]):return self.reply(416,headers={'Content-Range':'bytes */'+str(size)})
   if m[1]:start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
   else:start=max(0,size-int(m[2]))
   if start>end or start>=size:return self.reply(416,headers={'Content-Range':'bytes */'+str(size)})
   status=206
  with path.open('rb') as f:
   self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
   if status==206:self.send_header('Content-Range','bytes %d-%d/%d'%(start,end,size))
   self.end_headers()
   if self.command=='HEAD':return
   f.seek(start);left=end-start+1
   while left:
    data=f.read(min(left,65536))
    if not data:break
    self.wfile.write(data);left-=len(data)
 def proxy_video(self,f):
  headers={k:str(v) for k,v in (f.get('http_headers') or {}).items() if k.lower() in ('user-agent','referer','origin','accept','accept-language')};r=self.headers.get('Range')
  if r:
   if not re.fullmatch(r'bytes=\d*-\d*',r.strip()):return self.reply(416)
   headers['Range']=r
  req=urllib.request.Request(f['url'],headers=headers,method='HEAD' if self.command=='HEAD' else 'GET')
  try:remote=urllib.request.build_opener(RestrictedRedirect(trusted_video)).open(req,timeout=25)
  except urllib.error.HTTPError as e:
   if e.code in (403,410):raise ExpiredStream('Upstream video URL expired or denied') from e
   raise Unavailable('Upstream video HTTP '+str(e.code)) from e
  except OSError as e:raise Unavailable('Upstream video unreachable') from e
  with remote:
   self.send_response(remote.status);self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges',remote.headers.get('Accept-Ranges','bytes'))
   for key in ('Content-Length','Content-Range'):
    if remote.headers.get(key):self.send_header(key,remote.headers[key])
   self.end_headers()
   if self.command!='HEAD':
    try:shutil.copyfileobj(remote,self.wfile,65536)
    except (OSError,TimeoutError):pass

def trusted_host(url,suffixes):
 try:
  u=urllib.parse.urlsplit(url);host=(u.hostname or '').lower()
  return u.scheme=='https' and not u.username and not u.password and u.port in (None,443) and any(host.endswith(x) for x in suffixes)
 except ValueError:return False

def trusted_image(url):return trusted_host(url,('.ytimg.com','.googleusercontent.com'))
def trusted_video(url):return trusted_host(url,('.googlevideo.com',))

class RestrictedRedirect(urllib.request.HTTPRedirectHandler):
 def __init__(self,allowed):self.allowed=allowed
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if not self.allowed(newurl):raise Unavailable('Upstream redirected outside the allowed hosts')
  return super().redirect_request(req,fp,code,msg,headers,newurl)

class BoundedServer(ThreadingHTTPServer):
 daemon_threads=True
 request_queue_size=32
 def __init__(self,addr,handler,max_workers):
  self.workers=threading.BoundedSemaphore(max_workers);super().__init__(addr,handler)
 def get_request(self):
  sock,addr=super().get_request();sock.settimeout(30);return sock,addr
 def process_request(self,request,client_address):
  if not self.workers.acquire(blocking=False):
   try:request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nRetry-After: 5\r\nConnection: close\r\n\r\n')
   except OSError:pass
   finally:self.shutdown_request(request)
   return
  try:super().process_request(request,client_address)
  except BaseException:self.workers.release();raise
 def process_request_thread(self,request,client_address):
  try:super().process_request_thread(request,client_address)
  finally:self.workers.release()

def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--bind',default='0.0.0.0');ap.add_argument('--port',type=int,default=8765);ap.add_argument('--public-url',required=True,help='Same HTTP origin passed to patch.py');ap.add_argument('--demo',action='store_true');ap.add_argument('--tv-clients',default='tv_samsung');ap.add_argument('--fallback',action='store_true',help='Allow yt-dlp default clients if TV clients fail');ap.add_argument('--remux',action='store_true',help='Use FFmpeg for split H.264/AAC streams');ap.add_argument('--cache-mb',type=int,default=160);ap.add_argument('--max-minutes',type=int,default=15);ap.add_argument('--max-workers',type=int,default=12);ap.add_argument('--setup',action='store_true',help=argparse.SUPPRESS);args=ap.parse_args();origin=args.public_url.rstrip('/');u=urllib.parse.urlsplit(origin)
 if u.scheme!='http' or not u.hostname or (u.path and not re.fullmatch(r'/m/[A-Za-z0-9_-]{24,128}',u.path)) or u.query or u.fragment or u.username or u.password:ap.error('--public-url must be an HTTP origin with optional /m/TOKEN path')
 if not 2<=args.max_workers<=32:ap.error('--max-workers must be 2-32')
 if not 32<=args.cache_mb<=400:ap.error('--cache-mb must be 32-400')
 if not args.demo and not args.setup:
  try:import yt_dlp
  except ImportError:ap.error('Install yt-dlp first: python -m pip install -U "yt-dlp[default]"')
  if args.remux and not shutil.which('ffmpeg'):ap.error('--remux requires ffmpeg on PATH')
 logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s');s=BoundedServer((args.bind,args.port),Handler,args.max_workers);s.provider=Provider(args);s.origin=origin;s.prefix=u.path
 print('MangoTube 1.0.2 bridge:',u.netloc,'SETUP' if args.setup else 'DEMO' if args.demo else 'TV: '+args.tv_clients,flush=True)
 print('Listening on port',args.port,'; beta path:',bool(u.path),'; max workers:',args.max_workers,flush=True)
 print('Legacy HTTP is unencrypted. No Google credentials or API keys.',flush=True)
 try:s.serve_forever()
 except KeyboardInterrupt:pass
 finally:s.server_close()
if __name__=='__main__':main()
