#!/usr/bin/env python3
"""Explicit offline GGUF parameter experiment. Never edits the source checkpoint."""
from pathlib import Path
import argparse
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from poda_app.brain.neural import perturb_copy

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--tensor",required=True)
    p.add_argument("--index",type=int,required=True)
    p.add_argument("--delta",type=float,required=True)
    p.add_argument("--base-sha256",required=True)
    p.add_argument("--confirm-new-checkpoint",action="store_true")
    a=p.parse_args()
    if not a.confirm_new_checkpoint:
        p.error("Explicit checkpoint-copy confirmation required")
    result=perturb_copy(a.source,a.destination,a.tensor,a.index,a.delta,a.base_sha256)
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
