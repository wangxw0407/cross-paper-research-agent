import unittest,json,time
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from biopaper.job_service import JobStore,JobService,profile
import test_workspace_reliability as fixture

class JobTests(unittest.TestCase):
    setUp=fixture.Reliability.setUp
    tearDown=fixture.Reliability.tearDown
    def service(self,gateway=None):return JobService(self.root,gateway_factory=lambda *a,**k:gateway or fixture.QA())
    def payload(self):
        return {'request':{'question':'kidney方法','mode':'bm25','rerank':False,'task':'auto','model':None,'verifier_model':None},
                'profile':profile(self.root,self.store,fixture.QA())}
    def test_concurrent_duplicate_submission_creates_one_job(self):
        jobs=JobStore(self.store);p=self.payload()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:jobs.submit(self.session,p,'same-key'),range(4)))
        self.assertEqual(len({r[0]['id'] for r in results}),1);self.assertEqual(sum(r[1] for r in results),1)
        p['request']['question']='different'
        with self.assertRaisesRegex(ValueError,'幂等'):jobs.submit(self.session,p,'same-key')
    def test_success_result_and_events_survive_new_service_instance(self):
        service=self.service();job,_=service.jobs.submit(self.session,self.payload(),'key')
        self.assertTrue(service.run_once());record=service.jobs.get(job['id'])
        self.assertEqual(record['state'],'succeeded')
        restarted=self.service();self.assertEqual(restarted.jobs.get(job['id'])['task_id'],record['task_id'])
        events=restarted.jobs.events(job['id']);cursor=events[1]['id']
        self.assertEqual([e['id'] for e in restarted.jobs.events(job['id'],cursor)],[e['id'] for e in events if e['id']>cursor])
        self.assertEqual(len(self.store.messages(self.session)),2)
    def test_one_running_job_per_session_and_other_session_can_run(self):
        jobs=JobStore(self.store);p=self.payload();a,_=jobs.submit(self.session,p);jobs.submit(self.session,p)
        other=self.store.new_session('other',['1']);b,_=jobs.submit(other,p)
        first=jobs.claim('one');second=jobs.claim('two')
        self.assertNotEqual(first['session'],second['session']);self.assertIsNone(jobs.claim('three'))
    def test_expired_lease_is_reclaimed_and_old_owner_cannot_commit(self):
        jobs=JobStore(self.store);job,_=jobs.submit(self.session,self.payload())
        jobs.claim('dead',lease=1)
        with patch('biopaper.job_service.time.time',return_value=time.time()+2):claimed=jobs.claim('new')
        self.assertEqual(claimed['id'],job['id']);self.assertEqual(claimed['attempts'],2)
        self.assertFalse(jobs.finish(job['id'],'dead','succeeded'))
    def test_cancel_before_execution_and_bounded_resume(self):
        service=self.service();job,_=service.jobs.submit(self.session,self.payload())
        self.assertEqual(service.jobs.cancel(job['id'])['state'],'cancelled');self.assertFalse(service.run_once())
        service.jobs.resume(job['id']);service.run_once();self.assertEqual(service.jobs.get(job['id'])['state'],'succeeded')
    def test_failure_resumes_checkpoint_without_duplicate_messages(self):
        class G(fixture.QA):
            fail=True
            def chat(self,i,d,p):
                if p=='synthesis' and self.fail:raise RuntimeError('controlled network failure')
                return super().chat(i,d,p)
        g=G();service=self.service(g);job,_=service.jobs.submit(self.session,self.payload())
        service.run_once();failed=service.jobs.get(job['id']);self.assertEqual(failed['state'],'failed');self.assertTrue(failed['task_id'])
        g.fail=False;g.seen=[];service.jobs.resume(job['id']);service.run_once()
        self.assertEqual(service.jobs.get(job['id'])['state'],'succeeded')
        self.assertNotIn('planner',[p for p,d in g.seen]);self.assertEqual(len(self.store.messages(self.session)),2)
    def test_changed_documents_reject_stale_queued_profile(self):
        service=self.service();job,_=service.jobs.submit(self.session,self.payload())
        (self.root/'1.txt').write_text('--- Page 1 ---\nkidney changed',encoding='utf8')
        service.run_once();self.assertEqual(service.jobs.get(job['id'])['state'],'failed')
        self.assertIn('版本已变化',service.jobs.get(job['id'])['error'])
    def test_running_cancel_interrupts_at_checkpoint_and_can_resume(self):
        holder={}
        class G(fixture.QA):
            cancel=True
            def chat(self,i,d,p):
                if p=='synthesis' and self.cancel:holder['service'].jobs.cancel(holder['job'])
                return super().chat(i,d,p)
        g=G();service=self.service(g);job,_=service.jobs.submit(self.session,self.payload());holder.update(service=service,job=job['id'])
        service.run_once();row=service.jobs.get(job['id']);self.assertEqual(row['state'],'cancelled')
        self.assertEqual(self.store.task(row['task_id'])['status'],'failed')
        g.cancel=False;service.jobs.resume(job['id']);service.run_once()
        self.assertEqual(service.jobs.get(job['id'])['state'],'succeeded')
    def test_repeated_failures_stop_after_three_attempts(self):
        class G(fixture.QA):
            def chat(self,*args):raise RuntimeError('offline')
        service=self.service(G());job,_=service.jobs.submit(self.session,self.payload())
        for attempt in range(3):
            if attempt:service.jobs.resume(job['id'])
            service.run_once()
        with self.assertRaisesRegex(ValueError,'3次'):service.jobs.resume(job['id'])
