"""Optional localhost HTTP entry point: uvicorn workspace_api:app --host 127.0.0.1."""
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException,Request,Header
from fastapi.responses import StreamingResponse
from contextlib import asynccontextmanager
import asyncio,json
from pydantic import BaseModel, Field
from biopaper.workspace_store import Store, TaskBusyError
from biopaper.workspace_engine import Workspace, MAX_SESSION_PAPERS
from biopaper.model_gateway import Gateway
from biopaper.job_service import JobService,profile,TERMINAL

from biopaper.paths import workspace_root
ROOT = workspace_root()
@asynccontextmanager
async def lifespan(app):
    from biopaper.paths import prepare_workspace
    prepare_workspace(ROOT)
    app.state.job_service=JobService(ROOT,gateway_factory=lambda *a,**k:Gateway(*a,**k))
    app.state.job_service.start()
    try:yield
    finally:app.state.job_service.close()

app = FastAPI(title='Literature Workspace', version='56.0.0',lifespan=lifespan)


class SessionInput(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    papers: list[str] = Field(min_length=1, max_length=MAX_SESSION_PAPERS)
    topic: str = Field(default='', max_length=500)


class TaskInput(BaseModel):
    question: str = Field(min_length=1, max_length=6000)
    mode: Literal['bm25', 'hybrid'] = 'bm25'
    rerank: bool = False
    task: Literal['auto', 'qa', 'compare', 'report', 'gaps'] = 'auto'
    model: str | None = Field(default=None,min_length=1,max_length=160,pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:/-]*$')
    verifier_model: str | None = Field(default=None,min_length=1,max_length=160,pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:/-]*$')


@app.get('/health')
def health():
    return {'status': 'ok', 'api_calls': False}


@app.post('/sessions')
def session(request: SessionInput):
    from biopaper.document_parser import manifest_rows
    try:
        known = {r['id'] for r in manifest_rows(ROOT)}
    except (ValueError, OSError):
        raise HTTPException(400, '文献库尚未准备好，请先导入或检查文献清单。') from None
    if not set(request.papers) <= known:
        raise HTTPException(400, '包含未知文献编号')
    store = Store(ROOT)
    if request.topic and request.topic not in {c['id'] for c in store.collections()}:
        raise HTTPException(400, '主题必须为已有分类编号')
    return {'session_id': store.new_session(request.title, sorted(set(request.papers)), request.topic)}


@app.post('/sessions/{session_id}/tasks')
def run(session_id: str, request: TaskInput):
    try:
        store = Store(ROOT)
        return Workspace(ROOT, store, Gateway(ROOT, store, request.model, verifier_model=request.verifier_model)).run(session_id, request.question, request.mode, request.rerank, request.task)
    except TaskBusyError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from None


def public_job(service,job):
    return {'job_id':job['id'],'session_id':job['session'],'state':job['state'],'attempts':job['attempts'],
            'workspace_task_id':job['task_id'],'error':job['error'],'cancel_requested':bool(job['cancel_requested']),
            'created':job['created'],'updated':job['updated']}

@app.post('/sessions/{session_id}/jobs',status_code=202)
def submit_job(session_id:str,body:TaskInput,request:Request,idempotency_key:str|None=Header(default=None)):
    service=request.app.state.job_service
    try:
        gateway=Gateway(ROOT,service.store,body.model,verifier_model=body.verifier_model)
        payload={'request':body.model_dump(),'profile':profile(ROOT,service.store,gateway)}
        job,created=service.jobs.submit(session_id,payload,idempotency_key)
        return {**public_job(service,job),'created_new':created,'status_url':'/jobs/'+job['id'],
                'events_url':'/jobs/'+job['id']+'/events'}
    except ValueError as exc:raise HTTPException(409 if '幂等' in str(exc) else 400,str(exc)) from None

@app.get('/jobs/{job_id}')
def job_status(job_id:str,request:Request):
    service=request.app.state.job_service
    try:return public_job(service,service.jobs.get(job_id))
    except ValueError as exc:raise HTTPException(404,str(exc)) from None

@app.get('/jobs/{job_id}/result')
def job_result(job_id:str,request:Request):
    service=request.app.state.job_service
    try:
        job=service.jobs.get(job_id)
        if job['state']!='succeeded':raise HTTPException(409,'任务尚未成功完成，请查询状态或恢复失败任务。')
        return service.store.task(job['task_id'])['result']
    except ValueError as exc:raise HTTPException(404,str(exc)) from None

@app.post('/jobs/{job_id}/cancel',status_code=202)
def cancel_job(job_id:str,request:Request):
    service=request.app.state.job_service
    try:return public_job(service,service.jobs.cancel(job_id))
    except ValueError as exc:raise HTTPException(404,str(exc)) from None

@app.post('/jobs/{job_id}/resume',status_code=202)
def resume_job(job_id:str,request:Request):
    service=request.app.state.job_service
    try:return public_job(service,service.jobs.resume(job_id))
    except ValueError as exc:raise HTTPException(409,str(exc)) from None

@app.get('/jobs/{job_id}/events')
async def job_events(job_id:str,request:Request,last_event_id:str|None=Header(default=None),after:int=0):
    service=request.app.state.job_service
    try:
        service.jobs.get(job_id)
        cursor=int(last_event_id) if last_event_id is not None else after
        if cursor<0:raise ValueError('事件编号不能为负数')
    except ValueError as exc:raise HTTPException(400,str(exc)) from None
    async def events():
        nonlocal cursor
        while not await request.is_disconnected():
            rows=service.jobs.events(job_id,cursor)
            for row in rows:
                cursor=row['id']
                yield 'id: '+str(cursor)+'\nevent: '+row['type']+'\ndata: '+json.dumps(row['payload'],ensure_ascii=False)+'\n\n'
            if not rows and service.jobs.get(job_id)['state'] in TERMINAL:break
            if not rows:yield ': heartbeat\n\n'
            await asyncio.sleep(.5)
    return StreamingResponse(events(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
