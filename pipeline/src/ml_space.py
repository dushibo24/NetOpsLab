"""Disk estimates for ML downloads. Count unprivileged usable bytes, by filesystem."""
import os
GIB=1<<30
MIB=1<<20
# Same free-space floor as the project dispatcher. Allow for concurrent download slots.
DISPATCH_FLOOR=25*GIB
FETCH_MAX=GIB
DOWNLOAD_SLOTS=8

def plan(staging, workspace, archive_bytes=0, extra_bytes=0, slots=1):
    if any(type(v) is not int or v<0 for v in (archive_bytes,extra_bytes,slots)) or not slots:
        raise ValueError("nonnegative byte counts and a positive slot count required")
    mounts={}
    for role,path,peak in [('staging',staging,archive_bytes*slots),
                           ('workspace',workspace,archive_bytes*slots+extra_bytes)]:
        dev=os.stat(path).st_dev
        st=os.statvfs(path)
        free=st.f_bavail*st.f_frsize
        row=mounts.setdefault(dev,dict(roles=[],available=free,peak_extra=0,free_inodes=st.f_favail))
        row['roles'].append(role)
        row['available']=min(row['available'],free)
        row['peak_extra']+=peak
    for row in mounts.values():
        row['remaining']=row['available']-row['peak_extra']
        row['fits']=row['remaining']>=DISPATCH_FLOOR
    return dict(fits=all(r['fits'] for r in mounts.values()),floor_bytes=DISPATCH_FLOOR,
                filesystems=list(mounts.values()))

def check_fetch(staging,workspace):
    p=plan(staging,workspace,FETCH_MAX,slots=DOWNLOAD_SLOTS)
    if not p['fits']:
        raise ValueError('shared disk low after allowing for concurrent download copies; reuse a local subset')
    return p
