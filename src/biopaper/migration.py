"""Copy a read-only SQLite snapshot into a NEW PostgreSQL workspace schema.

No original SQLite writes, no DROP/DELETE/TRUNCATE, no automatic default switch.
Reports contain aggregate counts/checksums, never records or DSN credentials.
"""
import argparse,hashlib,json,sqlite3,sys,time,uuid
from pathlib import Path
from biopaper.paths import workspace_root
P=workspace_root()
from biopaper.workspace_store import Store
from biopaper.postgres_store import configure
from biopaper.job_service import JobStore

TABLES=('collections','memberships','sessions','preferences','topic_preferences','tasks','messages','embeddings','feedback','corrections','reviews','research_states','research_events','jobs','job_events')

def digest_rows(rows):
    hashes=[hashlib.sha256(json.dumps(list(row),ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).digest() for row in rows]
    return hashlib.sha256(b''.join(sorted(hashes))).hexdigest()

def migrate(source,target,dsn,report):
    source=Path(source).resolve();target=Path(target).resolve();report=Path(report).resolve()
    if report==source or report.exists():raise ValueError('报告路径必须为新的文件，不能覆盖源数据库或已有报告')
    if target.exists() and any(target.iterdir()):raise ValueError('目标工作区必须为空；拒绝覆盖现有数据')
    target.mkdir(parents=True,exist_ok=True);report.parent.mkdir(parents=True,exist_ok=True)
    snapshot=report.parent/('sqlite-snapshot-'+uuid.uuid4().hex+'.sqlite3')
    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as original,sqlite3.connect(snapshot) as backup:original.backup(backup)
    schema='bpa_w_'+uuid.uuid4().hex
    (target/'.postgres-workspace.json').write_text(json.dumps({'backend':'postgres','schema':schema,'pooled':True}),encoding='utf8')
    configure(target,dsn,schema);store=Store(target);JobStore(store)
    records=[];began=time.perf_counter()
    from psycopg import sql
    with sqlite3.connect(snapshot.as_uri()+'?mode=ro',uri=True) as src,store.db() as db:
        names={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if names-set(TABLES):raise ValueError('发现未支持的表，停止迁移以避免遗漏')
        for name in TABLES:
            if db.execute('SELECT count(*) FROM '+name).fetchone()[0]:raise ValueError('目标数据库已包含数据，拒绝覆盖')
        for name in TABLES:
            if name not in names:continue
            columns=[r[1] for r in src.execute('PRAGMA table_info('+name+')')]
            statement=sql.SQL('COPY {} ({}) FROM STDIN').format(sql.Identifier(name),sql.SQL(',').join(map(sql.Identifier,columns)))
            count=0;hashes=[]
            with db.connection.cursor().copy(statement) as copy:
                for row in src.execute('SELECT '+','.join('"'+c+'"' for c in columns)+' FROM '+name):
                    copy.write_row(row);count+=1
                    hashes.append(hashlib.sha256(json.dumps(list(row),ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).digest())
            source_hash=hashlib.sha256(b''.join(sorted(hashes))).hexdigest()
            rows=db.execute('SELECT '+','.join('"'+c+'"' for c in columns)+' FROM '+name).fetchall()
            target_hash=digest_rows(rows)
            if len(rows)!=count or source_hash!=target_hash:raise ValueError('迁移核对失败，事务将回滚')
            records.append({'table':name,'rows':count,'columns':columns,'sha256':source_hash,'target_sha256':target_hash,'matched':True})
            if name in ('messages','research_events','job_events'):
                seq=0
                if src.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
                    sequence=src.execute('SELECT seq FROM sqlite_sequence WHERE name=?',(name,)).fetchone()
                    if sequence:seq=sequence[0]
                maximum=max([row[columns.index('id')] for row in rows] or [0]);seq=max(seq,maximum)
                db.connection.execute('SELECT setval(pg_get_serial_sequence(%s,%s),%s,%s)',(schema+'.'+name,'id',max(1,seq),bool(seq)))
    result={'source_snapshot':str(snapshot),'target_schema':schema,'tables':records,'all_match':all(r['matched'] for r in records),
            'migration_and_verification_ms':round((time.perf_counter()-began)*1000,3),'source_database_modified':False,
            'automatic_default_switch':False,'paid_api_calls':0}
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--sqlite',type=Path,required=True);p.add_argument('--target',type=Path,required=True);p.add_argument('--dsn-file',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    args=p.parse_args();dsn=json.loads(args.dsn_file.read_text(encoding='utf8'))['dsn'];r=migrate(args.sqlite,args.target,dsn,args.report)
    print(json.dumps({'all_match':r['all_match'],'tables':len(r['tables']),'rows':sum(x['rows'] for x in r['tables']),'source_modified':False,'paid_calls':0}))
