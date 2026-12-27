"""Owner-local package catalog; no embedded private routes or auto-execution."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import quote

class CatalogError(Exception):
    pass

SCHEMA = "conflux-owner-catalog-v1"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,79}\Z")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_-]{0,190}\Z")
GROUPS = ("Local assistants", "Continuity and assets", "Mobile", "Runtime and network",
          "Desktop and VR", "Games", "Streaming tools", "Research")
KINDS = ("git", "file", "release", "reference")
MAX_CATALOG = 1024 * 1024
MAX_ARTIFACT = 2 * 1024**3

def config_path():
    return Path.home()/".config"/"conflux-portal"/"owner-catalog.json"

def download_root():
    return Path.home()/".local"/"share"/"conflux-portal"/"packages"

def safe_rel(path):
    if not isinstance(path, str) or not path or len(path)>255 or "\\" in path or path.startswith("/"):
        raise CatalogError("Unsafe relative file name.")
    parts=path.split("/")
    if any(x in ("", ".", "..") or x.startswith("-") or any(ord(c)<32 or ord(c)==127 for c in x) for x in parts):
        raise CatalogError("Unsafe relative file name.")
    return path

def text(v, limit=800):
    if not isinstance(v,str) or not v.strip() or len(v)>limit or any(ord(c)<32 and c not in "\n\t" for c in v):
        raise CatalogError("Invalid catalog text.")
    return v

def validate(data):
    if not isinstance(data,dict) or data.get("schema")!=SCHEMA or set(data)!={"schema","entries"}:
        raise CatalogError("Unknown owner catalog schema.")
    entries=data["entries"]
    if not isinstance(entries,list) or len(entries)>150:
        raise CatalogError("Invalid catalog entries.")
    out={}
    for e in entries:
        allowed={"id","name","group","purpose","status","target","dependencies","instructions","kind","repo","commit","branch","path","sha256","bytes","asset_id","filename","readme"}
        if not isinstance(e,dict) or set(e)-allowed:
            raise CatalogError("Invalid catalog entry.")
        sid=e.get("id","")
        if not isinstance(sid,str) or not SLUG.fullmatch(sid) or sid in out: raise CatalogError("Invalid or duplicate package ID.")
        for k in ("name","purpose","status","target","instructions"): text(e.get(k),3500 if k=="instructions" else 800)
        if e.get("group") not in GROUPS or e.get("kind") not in KINDS: raise CatalogError("Invalid package group/type.")
        deps=e.get("dependencies")
        if not isinstance(deps,list) or len(deps)>25: raise CatalogError("Invalid dependency list.")
        for dep in deps: text(dep,350)
        kind=e["kind"]
        if kind!="reference":
            if not isinstance(e.get("repo"),str) or not REPO.fullmatch(e["repo"]): raise CatalogError("Invalid repository.")
            if not isinstance(e.get("commit"),str) or not SHA.fullmatch(e["commit"]): raise CatalogError("Invalid pinned revision.")
        if kind=="git":
            if not isinstance(e.get("branch"),str) or not BRANCH.fullmatch(e["branch"]) or ".." in e["branch"] or "//" in e["branch"]: raise CatalogError("Invalid branch.")
            safe_rel(e.get("readme","README.md"))
        if kind in ("file","release"):
            if not isinstance(e.get("sha256"),str) or not DIGEST.fullmatch(e["sha256"]): raise CatalogError("Missing file digest.")
            size=e.get("bytes")
            if not isinstance(size,int) or isinstance(size,bool) or not 0<size<MAX_ARTIFACT: raise CatalogError("Invalid file size.")
            name=safe_rel(e.get("filename"))
            if "/" in name: raise CatalogError("Invalid output filename.")
            if kind=="file": safe_rel(e.get("path"))
            if kind=="release" and (not isinstance(e.get("asset_id"),int) or isinstance(e["asset_id"],bool) or e["asset_id"]<=0): raise CatalogError("Invalid release asset ID.")
        out[sid]=dict(e)
    return out

def load(path=None):
    path=path or config_path()
    if not path.exists():
        if path.is_symlink(): raise CatalogError("Linked catalog refused.")
        return {}
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077 or info.st_size>MAX_CATALOG:
        raise CatalogError("Owner catalog must be a private regular file (mode 0600).")
    try: return validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError,OSError) as exc: raise CatalogError("Owner catalog invalid.") from exc

def install_manifest(source,dest=None):
    dest=dest or config_path()
    data=Path(source).read_bytes()
    if len(data)>MAX_CATALOG: raise CatalogError("Catalog too large.")
    entries=validate(json.loads(data))
    dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if dest.is_symlink(): raise CatalogError("Linked catalog refused.")
    if dest.exists():
        if dest.read_bytes()==data and not stat.S_IMODE(dest.stat().st_mode)&0o077: return len(entries)
        raise CatalogError("Existing catalog differs. Keep it; use a deliberate owner update.")
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f: f.write(data)
    return len(entries)

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda:source.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def local_verify(e,p):
    if not p.is_dir() or p.is_symlink(): return False
    if e["kind"]=="git":
        # A consumed installer may legitimately modify its workspace. Only a
        # clean, exact checkout counts as this downloadable pinned snapshot.
        try:
            return run(["git","-C",str(p),"rev-parse","HEAD"],timeout=20)==e["commit"] and not run(["git","-C",str(p),"status","--porcelain","--untracked-files=all"],timeout=20)
        except CatalogError: return False
    f=p/e["filename"]
    return f.is_file() and not f.is_symlink() and f.stat().st_size==e["bytes"] and digest(f)==e["sha256"]

def run(argv,timeout=900,output=None):
    # Noninteractive, no shell, no credential value in stdout/error/UI.
    env=dict(os.environ,GIT_TERMINAL_PROMPT="0",GH_PROMPT_DISABLED="1")
    try:
        if output is None:
            v=subprocess.run(argv,env=env,capture_output=True,text=True,timeout=timeout,check=False)
            if v.returncode: raise CatalogError("Download step failed. Check owner GitHub authorization and connectivity.")
            return v.stdout.strip()
        v=subprocess.run(argv,env=env,stdout=output,stderr=subprocess.DEVNULL,timeout=timeout,check=False)
        if v.returncode: raise CatalogError("Download failed. Check owner GitHub authorization and connectivity.")
    except (OSError,subprocess.TimeoutExpired) as exc: raise CatalogError("Required tool unavailable or download timed out.") from exc

def package_dir(e):
    return download_root()/e["id"]/e.get("commit","reference")

def _prepare(e):
    if e["kind"]=="reference": raise CatalogError("Reference entry has no downloadable installer.")
    if not shutil.which("gh") or not shutil.which("git"): raise CatalogError("Install Git and GitHub CLI, then sign in with your own authorized account.")
    # Verify current account access without exposing identity or token.
    if run(["gh","api","repos/"+e["repo"],"--jq",".private"],timeout=30)!="true":
        raise CatalogError("Catalog package is not an authorized private repository.")
    root=download_root()
    if root.is_symlink(): raise CatalogError("Linked package directory refused.")
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    parent=root/e["id"]
    if parent.is_symlink(): raise CatalogError("Linked package directory refused.")
    parent.mkdir(mode=0o700,exist_ok=True)
    dest=package_dir(e)
    if dest.exists() or dest.is_symlink():
        if local_verify(e,dest): return str(dest)
        raise CatalogError("Existing destination differs. It is preserved; no refresh or overwrite.")
    staging=Path(tempfile.mkdtemp(prefix=".download-",dir=parent))
    try:
        if e["kind"]=="git":
            run(["git","init","--quiet",str(staging)],timeout=30)
            run(["git","-C",str(staging),"-c","credential.helper=","-c","credential.helper=!gh auth git-credential","-c","core.hooksPath=/dev/null","fetch","--quiet","--depth=1","https://github.com/"+e["repo"]+".git",e["commit"]])
            if run(["git","-C",str(staging),"rev-parse","FETCH_HEAD"])!=e["commit"]: raise CatalogError("Pinned commit mismatch.")
            run(["git","-C",str(staging),"-c","core.hooksPath=/dev/null","checkout","--quiet","--detach","FETCH_HEAD"])
            readme=staging/e.get("readme","README.md")
            if not readme.is_file() or readme.is_symlink() or not readme.resolve().is_relative_to(staging.resolve()): raise CatalogError("Expected package guide missing.")
        else:
            destfile=staging/e["filename"]
            if e["kind"]=="release":
                route="repos/"+e["repo"]+"/releases/assets/"+str(e["asset_id"])
                cmd=["gh","api",route,"-H","Accept: application/octet-stream"]
            else:
                route="repos/"+e["repo"]+"/contents/"+quote(e["path"],safe="/")+"?ref="+e["commit"]
                cmd=["gh","api",route,"-H","Accept: application/vnd.github.raw+json"]
            with destfile.open("xb") as f: run(cmd,output=f)
        if not local_verify(e,staging): raise CatalogError("Downloaded files failed revision/checksum validation.")
        if dest.exists() or dest.is_symlink(): raise CatalogError("Another copy appeared; no overwrite.")
        staging.rename(dest)
        return str(dest)
    finally:
        if staging.exists(): shutil.rmtree(staging)

LOCK=threading.Lock()
JOBS={}
def public_entries():
    entries=load()
    with LOCK:
        jobs={k:dict(v) for k,v in JOBS.items()}
    # Do not send private repo/project routes or credentials to the UI;
    # only owner-local labels, dependency instructions and version pins.
    data=[]
    for e in entries.values():
        item={k:e[k] for k in ("id","name","group","purpose","status","target","dependencies","instructions","kind")}
        item["version"]=e.get("commit","")[:12]; item["job"]=jobs.get(e["id"],{"state":"idle"})
        data.append(item)
    return {"configured":bool(entries),"entries":data,"groups":list(GROUPS),"tools_ready":bool(shutil.which("git") and shutil.which("gh"))}

def start(sid):
    e=load().get(sid)
    if not e or e["kind"]=="reference": raise CatalogError("Unknown downloadable package.")
    with LOCK:
        if any(j["state"]=="downloading" for j in JOBS.values()): raise CatalogError("A download is already running.")
        JOBS[sid]={"state":"downloading"}
    def work():
        try: result={"state":"ready","directory":_prepare(e)}
        except (CatalogError,OSError,ValueError) as exc: result={"state":"error","message":str(exc) if isinstance(exc,CatalogError) else "Package staging failed; existing files preserved."}
        with LOCK: JOBS[sid]=result
    threading.Thread(target=work,daemon=True,name="owner-package-download").start()
    return {"state":"downloading"}

def guide(sid):
    e=load().get(sid)
    if not e or e["kind"]!="git": raise CatalogError("No local guide.")
    dest=package_dir(e)
    if not local_verify(e,dest): raise CatalogError("Confirm the pinned download first.")
    path=dest/e.get("readme","README.md")
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(dest.resolve()) or path.stat().st_size>200000: raise CatalogError("Guide unavailable.")
    return {"text":path.read_text(encoding="utf-8",errors="replace")}
