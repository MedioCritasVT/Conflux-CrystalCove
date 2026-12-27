#!/usr/bin/env python3
"""Install explicitly supplied owner catalog; no login or package execution."""
import argparse
from pathlib import Path
from owner_catalog import install_manifest, CatalogError
parser=argparse.ArgumentParser()
parser.add_argument("manifest",type=Path)
args=parser.parse_args()
try: print("Owner catalog configured:",install_manifest(args.manifest),"entries")
except (CatalogError,OSError,ValueError) as error: raise SystemExit(str(error))
