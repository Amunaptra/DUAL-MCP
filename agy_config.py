"""Read Antigravity configuration without silently replacing malformed data."""
import os,sys,json,tempfile,re,stat
from pathlib import Path

class Stop(Exception):pass

def unique(pairs):
    if len(dict(pairs))!=len(pairs):raise Stop('Yinelenen anahtar var.')
    return dict(pairs)

def parse(raw):
    if raw is None:return {},'missing'
    if len(raw)>8*1024*1024:raise Stop('Dosya beklenenden buyuk.')
    try:
        text=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    except UnicodeError:raise Stop('Kodlama taninamadi.')
    if not text.strip():return {},'empty'
    # Keep quoted strings intact, including URLs and escaped quotes.
    def strip(m):
        s=m[0]
        if s.startswith('"'):return s
        return ''.join('\n' if c=='\n' else ' ' for c in s)
    clean=re.sub(r'"(?:[^"\\]|\\.)*"|//[^\r\n]*|/\*.*?\*/',strip,text,flags=re.S)
    clean=re.sub(r'"(?:[^"\\]|\\.)*"|,(?=\s*[}\]])',strip,clean,flags=re.S)
    try:data=json.loads(clean,object_pairs_hook=unique)
    except json.JSONDecodeError as e:raise Stop(f'Gecersiz JSON, satir {e.lineno}, sutun {e.colno}.')
    if not isinstance(data,dict) or not isinstance(data.get('mcpServers',{}),dict):
        raise Stop('Beklenmeyen MCP yapisi.')
    return data,'jsonc' if clean!=text else 'json'

def read(p):
    if p.is_symlink():raise Stop('Baglantili dosya.')
    if not p.exists():return None
    s=p.stat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:raise Stop('Normal dosya gerekli.')
    return p.read_bytes()

