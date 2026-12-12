#!/usr/bin/env python3
"""Railway environment -> the existing WP7.5 bridge. No cloud credentials needed."""
import os, re, sys
from urllib.parse import urlsplit
from server import main

def enabled(name, default='0'):
    return os.environ.get(name, default).strip().lower() in ('1','true','yes','on')

def args_from_env(env):
    port = env.get('PORT') or '8765'
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError('PORT must be a TCP port number')
    base = env.get('METROTUBE_PUBLIC_URL','').strip().rstrip('/')
    if not base:
        host = env.get('RAILWAY_TCP_PROXY_DOMAIN','')
        proxy_port = env.get('RAILWAY_TCP_PROXY_PORT','')
        if host and proxy_port:
            base = 'http://' + host + ':' + proxy_port
    token = env.get('METROTUBE_ACCESS_TOKEN','').strip()
    if token and not re.fullmatch(r'[A-Za-z0-9_-]{24,128}', token):
        raise ValueError('METROTUBE_ACCESS_TOKEN must be 24-128 URL-safe characters')
    allow_public = env.get('METROTUBE_ALLOW_PUBLIC','0').lower() in ('1','true','yes','on')
    if base:
        u = urlsplit(base)
        if u.scheme != 'http' or not u.hostname or u.port is None or u.username or u.password or u.path or u.query or u.fragment:
            raise ValueError('METROTUBE_PUBLIC_URL must be http://HOST:PORT, without a path')
    setup = not base or not (token or allow_public)
    if setup:
        print('Setup mode: add Railway TCP Proxy and METROTUBE_ACCESS_TOKEN (or explicit METROTUBE_ALLOW_PUBLIC=1). Redeploy after configuration.', flush=True)
    origin = (base or 'http://127.0.0.1:'+port) + ('/m/'+token if token else '')
    args = ['--bind','0.0.0.0','--port',port,'--public-url',origin,
            '--tv-clients',env.get('METROTUBE_TV_CLIENTS','tv_samsung,tv'),
            '--max-workers',env.get('METROTUBE_MAX_WORKERS','12'),
            '--cache-mb',env.get('METROTUBE_CACHE_MB','96'),
            '--max-minutes',env.get('METROTUBE_MAX_MINUTES','10')]
    for key,flag,default in [('METROTUBE_DEMO','--demo','0'),('METROTUBE_FALLBACK','--fallback','1'),('METROTUBE_REMUX','--remux','0')]:
        if env.get(key,default).lower() in ('1','true','yes','on'):args.append(flag)
    if setup:args.append('--setup')
    return args

if __name__ == '__main__':
    try:sys.argv=[sys.argv[0]]+args_from_env(os.environ)
    except ValueError as e:sys.exit(str(e))
    main()
