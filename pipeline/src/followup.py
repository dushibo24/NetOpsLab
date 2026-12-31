"""Record a private review against the exact round. Never edit automated votes."""
import argparse
from research import J,rounds,read,put,now

def record(d,r,note):
    if not note.strip() or len(note)>3000:
        raise ValueError('expected a concrete experiment or unmet original goal')
    if rounds(d)[-1]!=r or not (r/'sealed').exists():
        raise ValueError('expected latest sealed round')
    path=r/'followup.json'
    if path.exists():
        raise ValueError('review already recorded')
    put(path,dict(at=now(),round=r.name,note=note.strip()))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('project')
    parser.add_argument('round')
    parser.add_argument('note')
    a=parser.parse_args()
    d,=[f for f in J.iterdir() if f.name.startswith(a.project)]
    record(d,d/a.round,a.note)
