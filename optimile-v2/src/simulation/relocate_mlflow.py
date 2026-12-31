"""Relocate this isolated V2 MLflow artifact store after extracting its bundle.

Only local file URIs containing the exact V2 mlruns directory are adjusted.
The original database is preserved as mlflow.db.before-relocation.
"""
from pathlib import Path
import argparse,shutil,sqlite3
from urllib.parse import unquote,urlsplit

def relocate(workspace):
    root=Path(workspace).resolve();db=root/'mlflow.db';runs=root/'mlruns'
    if not db.is_file() or not runs.is_dir():raise FileNotFoundError('Expected V2 mlflow.db and mlruns directory.')
    def translated(uri):
        if not uri or not uri.startswith('file:'):return uri
        old=unquote(urlsplit(uri).path).replace('\\','/')
        marker='/mlruns/'
        if marker not in old:return uri
        tail=old.split(marker,1)[1];candidate=(runs/tail).resolve()
        if not candidate.is_relative_to(runs.resolve()):raise ValueError('Invalid artifact path.')
        return candidate.as_uri()
    backup=root/'mlflow.db.before-relocation'
    if not backup.exists():shutil.copy2(db,backup)
    count=0
    with sqlite3.connect(db) as con:
        for table,idcol,col in [('experiments','experiment_id','artifact_location'),('runs','run_uuid','artifact_uri')]:
            for ident,uri in con.execute(f'SELECT {idcol}, {col} FROM {table}').fetchall():
                new=translated(uri)
                if new!=uri:
                    con.execute(f'UPDATE {table} SET {col}=? WHERE {idcol}=?',(new,ident));count+=1
    return count
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',default='workspace_v2');a=p.parse_args();print('Updated V2 artifact URIs:',relocate(a.workspace))
