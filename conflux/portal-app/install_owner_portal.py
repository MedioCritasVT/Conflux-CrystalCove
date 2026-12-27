#!/usr/bin/env python3
"""Prepare a fresh owner-local Portal launcher; no service is started."""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from owner_catalog import CatalogError, config_path, install_manifest, validate
from install_desktop_launcher import desktop_entry, install_desktop_launcher

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-catalog",type=Path,help="Optional owner-supplied private catalog JSON; never included in public source")
    parser.add_argument("--check",action="store_true",help="Inspect only; write nothing")
    args=parser.parse_args()
    if not sys.platform.startswith("linux"):
        raise SystemExit("Linux desktop required.")
    if sys.version_info<(3,9):
        raise SystemExit("Python 3.9+ required.")
    data_home=Path(os.environ.get("XDG_DATA_HOME",str(Path.home()/".local"/"share"))).expanduser()
    if not data_home.is_absolute():
        raise SystemExit("XDG_DATA_HOME must be absolute.")
    entry=data_home/"applications"/"conflux-portal.desktop"
    if entry.is_symlink() or (entry.exists() and (not entry.is_file() or entry.read_text()!=desktop_entry())):
        raise SystemExit("An existing different Portal launcher is preserved. Review it before replacing it.")
    n=0
    if args.owner_catalog:
        data=args.owner_catalog.read_bytes()
        if len(data)>1024*1024:
            raise SystemExit("Catalog too large.")
        n=len(validate(json.loads(data)))
        target=config_path()
        if target.is_symlink() or (target.exists() and (not target.is_file() or target.read_bytes()!=data)):
            raise SystemExit("Existing different owner catalog is preserved.")
    info={"python":sys.version.split()[0],"git_available":bool(shutil.which("git")),"github_cli_available":bool(shutil.which("gh")),"owner_entries":n,"launch_automatically":False}
    if args.check:
        print(json.dumps(info)); return
    if args.owner_catalog:
        install_manifest(args.owner_catalog)
    print("Installed:",install_desktop_launcher())
    print(json.dumps(info))
    print("Open Conflux Portal from the app menu; no service or installer has started.")

if __name__=="__main__":
    try: main()
    except (CatalogError,OSError,ValueError) as exc: raise SystemExit(str(exc))
