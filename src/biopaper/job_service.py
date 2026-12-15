"""Durable localhost jobs with leases, idempotency, progress replay and bounded resume."""
import hashlib,json,threading,time,uuid
from biopaper.workspace_store import Store,now
from biopaper.workspace_engine import Workspace
from biopaper.model_gateway import Gateway
from biopaper.evidence_search import load_library

TERMINAL={'succeeded','failed','cancelled'}
SCHEMA='''CREATE TABLE IF NOT EXISTS jobs(
id TEXT PRIMARY KEY,session TEXT REFERENCES sessions(id) ON DELETE CASCADE,input TEXT NOT NULL,
idempotency_key TEXT,state TEXT NOT NULL,owner TEXT,lease_until REAL,task_id TEXT,
attempts INTEGER NOT NULL DEFAULT 0,cancel_requested INTEGER NOT NULL DEFAULT 0,error TEXT,
created TEXT NOT NULL,updated TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS job_idempotency ON jobs(session,idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS job_one_running_session ON jobs(session) WHERE state='running';
CREATE TABLE IF NOT EXISTS job_events(id INTEGER PRIMARY KEY AUTOINCREMENT,
job TEXT REFERENCES jobs(id) ON DELETE CASCADE,type TEXT,payload TEXT,created TEXT);'''

class JobCancelled(RuntimeError):pass
class JobLeaseLost(RuntimeError):pass

class JobStore:
    def __init__(self,store):
        self.store=store
        with store.db() as db:db.executescript(SCHEMA)
    def event(self,db,job,kind,payload):
        db.execute('INSERT INTO job_events(job,type,payload,created) VALUES(?,?,?,?)',(job,kind,json.dumps(payload,ensure_ascii=False),now()))
    def submit(self,session,payload,key=None):
        self.store.session_scope(session)
        if key is not None and (not isinstance(key,str) or not 1<=len(key)<=128 or any(ord(c)<32 for c in key)):raise ValueError('幂等键需为1至128个可打印字符')
        encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True)
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if key:
                existing=db.execute('SELECT * FROM jobs WHERE session=? AND idempotency_key=?',(session,key)).fetchone()
                if existing:
                    if json.loads(existing['input'])['request']!=payload['request']:raise ValueError('同一个幂等键不能用于不同输入')
                    return self.decode(existing),False
            job=uuid.uuid4().hex
            db.execute('INSERT INTO jobs(id,session,input,idempotency_key,state,created,updated) VALUES(?,?,?,?,?,?,?)',
                       (job,session,encoded,key,'queued',now(),now()))
            self.event(db,job,'queued',{'state':'queued'})
        return self.get(job),True
    @staticmethod
    def decode(row):
        data=dict(row);data['input']=json.loads(data['input']);return data
    def get(self,job):
        with self.store.db() as db:row=db.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
        if not row:raise ValueError('后台任务不存在')
        return self.decode(row)
    def events(self,job,after=0):
        self.get(job)
        with self.store.db() as db:
            return [{**dict(r),'payload':json.loads(r['payload'])} for r in db.execute(
                'SELECT * FROM job_events WHERE job=? AND id>? ORDER BY id LIMIT 100',(job,max(0,after)))]
    def for_session(self,session):
        with self.store.db() as db:return [self.decode(r) for r in db.execute('SELECT * FROM jobs WHERE session=? ORDER BY created DESC LIMIT 10',(session,))]
    def claim(self,owner,lease=45):
        clock=time.time()
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for row in db.execute("SELECT id,attempts FROM jobs WHERE state='running' AND lease_until<?",(clock,)).fetchall():
                state='queued' if row['attempts']<3 else 'failed'
                db.execute('UPDATE jobs SET state=?,owner=NULL,lease_until=NULL,error=?,updated=? WHERE id=?',
                           (state,'后台进程中断；已保存的步骤可恢复。',now(),row['id']))
                self.event(db,row['id'],'lease_expired',{'state':state})
            row=db.execute("""SELECT * FROM jobs j WHERE state='queued' AND NOT EXISTS(
                SELECT 1 FROM jobs r WHERE r.session=j.session AND r.state='running') ORDER BY created,id LIMIT 1""").fetchone()
            if not row:return None
            db.execute("UPDATE jobs SET state='running',owner=?,lease_until=?,attempts=attempts+1,error=NULL,updated=? WHERE id=?",
                       (owner,clock+lease,now(),row['id']))
            self.event(db,row['id'],'running',{'state':'running','attempt':row['attempts']+1})
        return self.get(row['id'])
    def heartbeat(self,job,owner,lease=45):
        with self.store.db() as db:
            changed=db.execute("UPDATE jobs SET lease_until=?,updated=? WHERE id=? AND owner=? AND state='running'",
                               (time.time()+lease,now(),job,owner)).rowcount
            return bool(changed)
    def attach(self,job,owner,task):
        with self.store.db() as db:
            if not db.execute("UPDATE jobs SET task_id=? WHERE id=? AND owner=? AND state='running'",(task,job,owner)).rowcount:raise JobLeaseLost('后台任务执行权已变化。')
    def progress(self,job,owner,stage):
        with self.store.db() as db:
            row=db.execute('SELECT owner,state,cancel_requested FROM jobs WHERE id=?',(job,)).fetchone()
            if not row or row['owner']!=owner or row['state']!='running':raise JobLeaseLost('后台任务执行权已变化。')
            if row['cancel_requested']:raise JobCancelled('任务已按请求停止，已完成步骤保留。')
            self.event(db,job,'progress',{'stage':stage})
    def finish(self,job,owner,state,error=None):
        with self.store.db() as db:
            row=db.execute('SELECT cancel_requested FROM jobs WHERE id=? AND owner=?',(job,owner)).fetchone()
            if not row:return False
            if row['cancel_requested']:state='cancelled'
            changed=db.execute("UPDATE jobs SET state=?,error=?,owner=NULL,lease_until=NULL,updated=? WHERE id=? AND owner=? AND state='running'",
                               (state,error,now(),job,owner)).rowcount
            if changed:self.event(db,job,state,{'state':state,'error':error})
            return bool(changed)
    def cancel(self,job):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()
            if not row:raise ValueError('后台任务不存在')
            if row['state'] not in TERMINAL:
                state='cancelled' if row['state']=='queued' else 'running'
                db.execute('UPDATE jobs SET cancel_requested=1,state=?,updated=? WHERE id=?',(state,now(),job))
                self.event(db,job,'cancel_requested',{'state':state,'message':'正在等待当前服务请求结束后停止。' if state=='running' else '任务已取消。'})
        return self.get(job)
    def resume(self,job):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
            if not row:raise ValueError('后台任务不存在')
            if row['state'] not in ('failed','cancelled'):raise ValueError('只能恢复已失败或取消的任务')
            if row['attempts']>=3:raise ValueError('已达到3次后台执行上限，请检查原因后创建新任务')
            db.execute("UPDATE jobs SET state='queued',owner=NULL,lease_until=NULL,cancel_requested=0,error=NULL,updated=? WHERE id=?",(now(),job))
            self.event(db,job,'resumed',{'state':'queued'})
        return self.get(job)

def profile(root,store,gateway):
    _,stats=load_library(root)
    config=gateway.configuration() if hasattr(gateway,'configuration') else {'model':gateway.model}
    return {'library':stats['fingerprint'],'configuration':config}

class JobService:
    def __init__(self,root,gateway_factory=Gateway,workers=2,lease=45):
        self.root=root;self.store=Store(root);self.jobs=JobStore(self.store);self.gateway_factory=gateway_factory
        self.workers=max(1,min(workers,4));self.lease=lease;self.stop=threading.Event();self.threads=[]
    def start(self):
        for n in range(self.workers):
            thread=threading.Thread(target=self.loop,name='literature-job-'+str(n),daemon=True);thread.start();self.threads.append(thread)
    def close(self):
        self.stop.set()
        for thread in self.threads:thread.join(timeout=1)
    def loop(self):
        while not self.stop.is_set():
            try:worked=self.run_once()
            except Exception:worked=False
            if not worked:self.stop.wait(.25)
    def run_once(self):
        owner=uuid.uuid4().hex;job=self.jobs.claim(owner,self.lease)
        if not job:return False
        done=threading.Event();lost=threading.Event()
        def heartbeat():
            while not done.wait(max(.05,self.lease/5)):
                try:
                    if not self.jobs.heartbeat(job['id'],owner,self.lease):lost.set();return
                except Exception:lost.set();return
        thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
        def progress(stage):
            if lost.is_set():raise JobLeaseLost('后台任务租约已失效。')
            self.jobs.progress(job['id'],owner,stage)
        try:
            args=job['input']['request']
            gateway=self.gateway_factory(self.root,self.store,args.get('model'),verifier_model=args.get('verifier_model'))
            if profile(self.root,self.store,gateway)!=job['input']['profile']:raise ValueError('模型配置或文献版本已变化，请创建新任务。')
            progress('starting')
            workflow=Workspace(self.root,self.store,gateway,progress=progress,
                on_task_started=lambda task:self.jobs.attach(job['id'],owner,task),strict_progress=True)
            result=workflow.run(job['session'],args['question'],args['mode'],args['rerank'],args['task'],resume=job['task_id'])
            self.jobs.attach(job['id'],owner,result['task_id'])
            self.jobs.finish(job['id'],owner,'succeeded')
        except JobCancelled as exc:self.jobs.finish(job['id'],owner,'cancelled',str(exc))
        except (ValueError,RuntimeError,OSError) as exc:self.jobs.finish(job['id'],owner,'failed',str(exc)[:1000])
        except Exception:self.jobs.finish(job['id'],owner,'failed','后台任务出现异常，已保存检查点。请检查本地日志。')
        finally:done.set();thread.join(timeout=1)
        return True
