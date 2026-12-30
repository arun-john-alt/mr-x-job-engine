#!/usr/bin/env python3
"""Conservative job discovery. Python standard library only.

Employer pages plus search-indexed LinkedIn leads; robots respected. Search is opt-in via a GitHub
Actions secret. New jobs are unscored leads, never invented recommendations.
The scanner neither accesses the private workspace nor applies to jobs.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html import unescape
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parents[1]
AGENT='mr.x-job-engine/1.0 (public employer research; no applications)'
ROLE=re.compile(r'marketing|demand generation|paid media|growth',re.I)
EXCLUDE=re.compile(r'\bintern(?:ship)?\b|\btrainee\b|\bjunior\b',re.I)

try:
    from scripts.career_microdata import read as read_microdata
except ModuleNotFoundError:
    from career_microdata import read as read_microdata

# Where one of these starts or ends, the text starts a new line: a heading, a list item and a paragraph are not one sentence.
BLOCK_TAGS={'p','li','ul','ol','div','br','tr','table','section','article','header','h1','h2','h3','h4','h5','h6'}

class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.text=[];self.links=[];self.jsonld=[];self.capture=False;self.buf=[];self.skip=0
    def feed(self,source):
        super().feed(source)
        # Only a page that declares an item type can hold the microdata; ordinary descriptions are not walked at all.
        node=read_microdata(source) if 'itemtype' in source.lower() else None
        if node:self.jsonld.append(node)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in BLOCK_TAGS and not self.capture and not self.skip:self.text.append('\n')
        if tag=='script':
            self.capture=a.get('type','').lower()=='application/ld+json';self.buf=[];self.skip+=1
        elif tag in ('style','noscript'):self.skip+=1
        elif tag=='a' and a.get('href'):self.links.append(a['href'])
    def handle_endtag(self,tag):
        if tag in BLOCK_TAGS and not self.capture and not self.skip:self.text.append('\n')
        if tag=='script':
            if self.capture:
                try:self.jsonld.append(json.loads(''.join(self.buf)))
                except (ValueError,TypeError):pass
            self.capture=False;self.skip=max(0,self.skip-1)
        elif tag in ('style','noscript'):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if self.capture:self.buf.append(data)
        elif not self.skip and data.strip():self.text.append(data.strip())


def plain(value):
    if not isinstance(value,str):return ''
    p=Page();p.feed(value);return re.sub(r' ?\n[ \n]*','\n',' '.join(p.text)).strip()

def canonical(url):
    u=urllib.parse.urlsplit(url)
    query=urllib.parse.urlencode([(k,v) for k,v in urllib.parse.parse_qsl(u.query) if not k.startswith('utm_') and k not in ('ref','source','trk')])
    return urllib.parse.urlunsplit((u.scheme,u.netloc,u.path.rstrip('/'),query,''))

def valid_url(url,hosts,resolve=False):
    try:
        u=urllib.parse.urlsplit(url)
        if u.scheme!='https' or u.hostname not in hosts or u.username or u.password or (u.port not in (None,443)):return False
        if resolve:
            addresses=socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):return False
        return True
    except (ValueError,OSError):return False

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self,hosts):self.hosts=hosts
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if any(k.lower() in ('authorization','x-subscription-token') for k in req.headers):raise ValueError('Authenticated redirects are disabled')
        if not valid_url(newurl,self.hosts,True):raise ValueError('Redirect outside approved public hosts')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class Fetcher:
    def __init__(self,config):
        self.max_response_bytes=min(24_000_000,max(1,config.get('maxResponseBytes',2_000_000)))
        self.hosts=set(config['allowedHosts']);self.delay=config.get('requestDelaySeconds',1.2);self.limit=config.get('maxPageFetches',18);self.count=0;self.robot_cache={};self.last=0
        self.opener=urllib.request.build_opener(SafeRedirect(self.hosts|{'api.search.brave.com','api.tavily.com'}))
    def request(self,url,headers=None,payload=None):
        hosts=self.hosts|{'api.search.brave.com','api.tavily.com'}
        if not valid_url(url,hosts,True):return None,'Not an approved public HTTPS endpoint'
        time.sleep(max(0,self.delay-(time.monotonic()-self.last)));self.last=time.monotonic()
        try:
            req=urllib.request.Request(url,data=json.dumps(payload).encode() if payload is not None else None,headers={'User-Agent':AGENT,**(headers or {})})
            with self.opener.open(req,timeout=25) as res:
                limit=getattr(self,'max_response_bytes',2_000_000)
                raw=res.read(limit+1)
                if len(raw)>limit:return None,'Response too large'
                return raw.decode('utf-8',errors='replace'),'HTTP '+str(res.status)
        except urllib.error.HTTPError as e:return None,'HTTP '+str(e.code)
        except (urllib.error.URLError,http.client.HTTPException,TimeoutError,ValueError,OSError) as e:return None,type(e).__name__
    def allowed(self,url):
        u=urllib.parse.urlsplit(url);base=u.scheme+'://'+u.netloc
        if base not in self.robot_cache:
            text,status=self.request(base+'/robots.txt')
            if status=='HTTP 404':self.robot_cache[base]=True
            elif text is None:self.robot_cache[base]=False
            else:
                robot=urllib.robotparser.RobotFileParser();robot.set_url(base+'/robots.txt');robot.parse(text.splitlines());self.robot_cache[base]=robot
        r=self.robot_cache[base]
        return r if isinstance(r,bool) else r.can_fetch(AGENT,url)
    def page(self,url):
        if self.count>=self.limit:return None,'Fetch budget reached'
        if not valid_url(url,self.hosts):return None,'Host not approved'
        if not self.allowed(url):return None,'Skipped: robots disallow or robots could not be checked'
        self.count+=1
        return self.request(url)
