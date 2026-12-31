"""Store completed simulation experiment records in a separate local MLflow DB."""
from pathlib import Path
import argparse
from .train_common import log_report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',required=True);a=p.parse_args();root=Path(a.workspace)
    for tier in ('tier1','tier2'):log_report(root/'artifacts'/tier,root)
