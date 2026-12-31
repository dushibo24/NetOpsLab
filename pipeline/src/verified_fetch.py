"""Opt-in, same-call range recovery for public Zenodo files with published checksums."""
import hashlib, re, subprocess, tempfile, time
from pathlib import Path
from ml_space import FETCH_MAX, MIB

def part(url, start, stop, size, tmp, timeout):
    tmp.unlink(missing_ok=True)
    cmd=['/usr/bin/curl','-q','-fsS','--globoff','--proto','=https','--connect-timeout','20',
         '--max-time',str(timeout),'--max-filesize',str(stop-start+1),
         '--range',f'{start}-{stop}','-D','-','-o',str(tmp),url]
    p=subprocess.run(cmd,capture_output=True,timeout=timeout+5)
    headers=p.stdout.decode('latin1').rstrip().replace('\r','').split('\n\n')[-1].splitlines()
    status=headers[0].split()[1:2] if headers else []
    if status==['429']:raise ValueError('Zenodo rate limit, retry later')
    if p.returncode not in (0,18,28) or not headers:return b''
    ranges=[h.split(':',1)[1].strip() for h in headers if h.lower().startswith('content-range:')]
    if status!=['206'] or ranges!=[f'bytes {start}-{stop}/{size}']:
        raise ValueError('unexpected range or size, check record metadata')
    if not tmp.is_file():return b''
    count=tmp.stat().st_size
    if count>stop-start+1 or (not p.returncode and count!=stop-start+1):
        raise ValueError('bad chunk length')
    return tmp.read_bytes()

def receive(url,size,checksum,root,deliver):
    if not re.fullmatch(r'https://zenodo\.org/(?:api/records/[1-9][0-9]*/files/[\w][\w.+@-]*/content|records/[1-9][0-9]*/files/[\w][\w.+@-]*)',url,re.ASCII):
        raise ValueError('expected Zenodo public record file URL')
    if type(size)!=int or not 0<size<=FETCH_MAX:raise ValueError('invalid published length')
    if not re.fullmatch(r'(?:md5:[a-f0-9]{32}|sha256:[a-f0-9]{64})',checksum):
        raise ValueError('require published md5: or sha256: checksum')
    algorithm,expected=checksum.split(':')
    deadline=time.monotonic()+740
    with tempfile.TemporaryDirectory(dir=root) as folder:
        tmp=Path(folder)/'chunk'
        with tempfile.TemporaryFile(dir=folder) as file:
            pos=tries=empty=0
            while pos<size:
                left=int(deadline-time.monotonic())
                if left<1 or tries>=128 or empty>=3:
                    raise ValueError(f'incomplete Zenodo file {pos}/{size} bytes after {tries} requests')
                stop=min(size,pos+16*MIB)-1
                tries+=1
                buf=part(url,pos,stop,size,tmp,min(left,100))
                if not buf:
                    empty+=1
                    time.sleep(empty)
                    continue
                empty=0
                file.write(buf)
                pos+=len(buf)
                tmp.unlink(missing_ok=True)
            file.seek(0)
            if hashlib.file_digest(file,algorithm).hexdigest()!=expected:raise ValueError('Zenodo checksum mismatch')
            file.seek(0)
            digest=hashlib.file_digest(file,'sha256').hexdigest()
            file.seek(0)
            return deliver(file,size,digest,tries)
