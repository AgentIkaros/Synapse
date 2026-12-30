"""Offline edition lock. Packaging trust is external; no approval or signing role."""
from pathlib import Path
import hashlib,json
BASE=Path(__file__).resolve().parent
PIN="ea32413e2a90f450858e85012e134275299782b444b0a84a49cdbdd0e31ed960"
FILES=("__init__.py","layout.json","profiles.json","entry.py","authority.py","graph.py","render.py")
def require(cond,reason):
    if not cond:raise ValueError(reason)
def sha(data):
    return hashlib.sha256(data).hexdigest()
def checked(path,cap=1048576):
    p=Path(path).absolute()
    require(p.resolve(strict=True)==p and p.is_file() and not p.is_symlink() and p.stat().st_size<=cap,"not a regular local input")
    return p.read_bytes()
def edition(base=BASE):
    raw=checked(base/"baseline.json")
    require(sha(raw)==PIN,"unexpected design reference")
    ref=json.loads(raw)
    require(ref["version"]=="paper-1" and ref["approved"] is False,"unexpected design selection")
    require(ref["source"]=={k:sha(checked(base/k)) for k in FILES},"style or implementation drift")
    layout=json.loads(checked(base/"layout.json"))
    profiles=json.loads(checked(base/"profiles.json"))
    return layout,profiles,ref
def unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"duplicate JSON key")
        out[k]=v
    return out
def nonfinite(_):
    raise ValueError("invalid JSON number")
def read(folder,name):
    raw=checked(folder/(name+".json"))
    val=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_constant=nonfinite)
    require(type(val) is dict,"object required")
    return val
def key(obj):
    return sha(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())
