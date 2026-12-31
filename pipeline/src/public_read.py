"""Bounded public text retrieval for Flash. No automatic redirects or local access."""
import html,subprocess,re,urllib.parse
HOSTS={'ijcai.org','www.ijcai.org','ojs.aaai.org','aaai.org','www2026.thewebconf.org','archives.iw3c2.org','papers.neurips.cc','arxiv.org','www.usenix.org','dl.acm.org','conferences.sigcomm.org','openreview.net','proceedings.mlr.press','neurips.cc','proceedings.neurips.cc','github.com','raw.githubusercontent.com','datatracker.ietf.org','www.rfc-editor.org','docs.nvidia.com','docs.vllm.ai','kubernetes.io','docs.sglang.ai','developers.cloudflare.com','blog.cloudflare.com','huggingface.co','aclanthology.org','www.ietf.org','research.google','pytorch.org','docs.pytorch.org','www.microsoft.com','developer.nvidia.com','www.sigcomm.org'}
def page(url,offset=0):
 u=urllib.parse.urlsplit(url)
 if not (u.scheme=='https' and u.netloc in HOSTS and 0<len(url)<=512 and re.fullmatch(r'[!-~]+',url) and not set('\\@?#').intersection(url) and type(offset)==int and offset>=0):raise ValueError('use approved public HTTPS URL without query')
 raw=subprocess.check_output(['/usr/bin/curl','-q','-fsS','--fail','--globoff','--proto','=https','--max-time','25','--max-filesize','4000000','-w','%{http_code}',url],timeout=30,stderr=subprocess.DEVNULL)
 if raw[-3:]!=b'200' or b'\x00' in raw or raw.startswith(b'%PDF'):raise ValueError('need direct text or HTML URL')
 text=raw[:-3].decode('utf-8',errors='replace')
 if '<html' in text[:2000].lower():
  text=html.unescape(re.sub('<[^>]{1,1024}>',' ',re.sub(r'(?is)<(script|style)\b.*?</\1>',' ',text)))
  text=' '.join(text.split())
 if not text[offset:].strip():raise ValueError('empty page')
 return [dict(url=url,offset=offset,text=text[offset:offset+12500])]
