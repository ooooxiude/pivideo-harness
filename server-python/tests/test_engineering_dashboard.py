import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app import engineering_dashboard as d
from scripts.fault_injection.observe import verify


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rid = str(uuid4())

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, doc):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc), encoding='utf-8')

    def live(self, scenario='crash', user=1, media=9):
        before = dict(user_id=user, media_id=media, run_id=self.rid,
                      run={'status':'RUNNING','execution_mode':'research','reason':None,'finished_at':None},
                      task={'task_id':self.rid,'agent_run_id':self.rid,'status':'RUNNING','reason':None,'finished_at':None},
                      report=None, receipts=[{'sequence_no':1,'receipt_id':'id1','status':'SUCCESS'}])
        after = copy.deepcopy(before)
        after['run'].update(status='INTERRUPTED' if scenario=='crash' else 'CANCELLED', reason='LEASE_EXPIRED' if scenario=='crash' else 'USER_CANCELLED', finished_at='time')
        after['task'].update(status='FAILED' if scenario=='crash' else 'CANCELLED', reason='WORKER_FAILED' if scenario=='crash' else 'USER_CANCELLED', finished_at='time')
        folder = 'step192-crash-v3' if scenario=='crash' else 'step192-cancel'
        self.put(folder+'/before.json', before)
        result = {'snapshot':after,'verification':verify(before, after, scenario)}
        self.put(folder+'/after.json', result)
        return before, result

    def test_missing_simulated_not_pass(self):
        data = d.simulated_results(self.root)
        self.assertEqual(data['state'],'MISSING')
        self.assertEqual(len(data['cases']),10)
        self.assertTrue(all(x['status']=='NOT_RUN' for x in data['cases']))

    def test_simulated_partial_results_no_command_exposure(self):
        self.put('step192-simulated/summary.json', {'level':'SIMULATED','cases':[{'case':'FI-01','level':'SIMULATED','status':'PASS','checks':[{'status':'PASS','exit_code':0,'command':['secret path'],'log':'secret'}]}]})
        data = d.simulated_results(self.root)
        self.assertEqual(data['state'],'AVAILABLE')
        self.assertEqual(data['cases'][0]['status'],'PASS')
        self.assertEqual(data['cases'][1]['status'],'NOT_RUN')
        self.assertNotIn('secret',json.dumps(data))

    def test_inconsistent_pass_rejected(self):
        self.put('step192-simulated/summary.json', {'level':'SIMULATED','cases':[{'case':'FI-01','level':'SIMULATED','status':'PASS','checks':[{'status':'FAIL','exit_code':1}]}]})
        data=d.simulated_results(self.root)
        self.assertEqual(data['state'],'INVALID')
        self.assertTrue(all(x['status']=='NOT_RUN' for x in data['cases']))

    def test_live_worker_failure_pass(self):
        self.live()
        data=d.live_result(self.root,'crash','step192-crash-v3',1,9)
        self.assertEqual(data['verification']['status'],'PASS')
        self.assertEqual(data['research_status'],'FAILED')
        self.assertEqual(data['verification']['before_receipts'],1)
        self.assertNotIn('snapshot',data)
        self.assertNotIn('receipts',data)

    def test_live_cancel(self):
        self.live('cancel')
        self.assertEqual(d.live_result(self.root,'cancel','step192-cancel',1,9)['verification']['status'],'PASS')

    def test_other_user_and_media_not_visible(self):
        self.live()
        for user, media in [(2,9),(1,8)]:
            data=d.live_result(self.root,'crash','step192-crash-v3',user,media)
            self.assertEqual(data['state'],'MISSING')
            self.assertNotIn('run_id',data)
        def deny(mid): raise d.MediaAccessError(403,40300,'denied')
        self.assertEqual(d.live_result(self.root,'crash','step192-crash-v3',1,owner_check=deny)['state'],'MISSING')

    def test_live_inconsistent_verification_rejected(self):
        _, result=self.live()
        result['snapshot']['receipts'][0]['status']='FAILED'
        self.put('step192-crash-v3/after.json',result)
        data=d.live_result(self.root,'crash','step192-crash-v3',1,9)
        self.assertEqual(data['state'],'INVALID')
        self.assertNotIn('verification',data)

    def test_live_fail_preserved(self):
        before,result=self.live()
        result['snapshot']['report']={'stage':'published'}
        result['verification']=verify(before,result['snapshot'],'crash')
        self.put('step192-crash-v3/after.json',result)
        data=d.live_result(self.root,'crash','step192-crash-v3',1,9)
        self.assertEqual(data['verification']['status'],'FAIL')
        self.assertFalse(data['verification']['checks']['no_formal_report'])

    def test_read_bounds(self):
        with patch.object(d,'MAX_REPORT_BYTES',10):
            self.put('oversized.json',{'x':'abcdefghij'})
            self.assertEqual(d.load_report(self.root,'oversized.json')[1],'INVALID')
        self.assertEqual(d.load_report(self.root,'../forbidden.json')[1],'UNAVAILABLE')

    def test_evaluation_user_scope_and_empty(self):
        with patch.object(d,'read_database',return_value=([],[],[])) as read:
            report=d.evaluation_snapshot(4,9,7)
        args=read.call_args.args[0]
        self.assertEqual((args.user_id,args.media_id,args.limit),(4,9,1000))
        self.assertIsNotNone(args.since)
        self.assertIsNone(report['agent_all']['execution_success']['percent'])
        self.assertEqual(report['cohort']['days'],7)

    def test_evaluation_owner_checked_before_db(self):
        with patch.object(d,'check_media_owner',side_effect=d.MediaAccessError(403,40300,'denied')), patch.object(d,'evaluation_snapshot') as evaluate:
            with self.assertRaises(d.MediaAccessError): d.evaluation(9,30,2,lambda:None)
            evaluate.assert_not_called()

    def test_no_silent_truncation(self):
        with patch.object(d,'evaluation_snapshot',side_effect=ValueError('Cohort exceeds --limit')):
            with self.assertRaises(d.HTTPException) as e: d.evaluation(None,30,1,lambda:None)
            self.assertEqual(e.exception.status_code,422)

    def test_http_routes_require_session_and_scope(self):
        app = FastAPI()
        app.include_router(d.router)
        def no_session(): raise HTTPException(401, 'login required')
        app.dependency_overrides[d.ledger_user_id]=no_session
        # Match the project's existing handler for media authorization errors.
        @app.exception_handler(d.MediaAccessError)
        async def handle(request, exc):
            from fastapi.responses import JSONResponse
            return JSONResponse({'code':exc.code,'message':str(exc),'data':None},status_code=exc.status_code)
        client=TestClient(app)
        self.assertEqual(client.get('/analysis/engineering/evaluation').status_code,401)
        self.assertEqual(client.get('/analysis/engineering/faults').status_code,401)
        app.dependency_overrides[d.ledger_user_id]=lambda: 1
        repo=SimpleNamespace(get_by_id=lambda mid: {'user_id':1 if mid==9 else 2,'file_path':'local'},close=lambda:None)
        app.dependency_overrides[d.get_media_repository]=lambda:lambda:repo
        with patch.object(d,'read_database',return_value=([],[],[])) as read:
            result=client.get('/analysis/engineering/evaluation?mediaId=9&days=7')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['data']['cohort']['media_id'],9)
            self.assertEqual(read.call_args.args[0].user_id,1)
            self.assertEqual(client.get('/analysis/engineering/evaluation?mediaId=8').status_code,403)
            self.assertEqual(client.get('/analysis/engineering/evaluation?days=-1').status_code,422)
            self.assertEqual(read.call_count,1)
        self.live()
        with patch.object(d,'RESULT_ROOT',self.root):
            result=client.get('/analysis/engineering/faults?mediaId=9')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['data']['live'][0]['verification']['status'],'PASS')
            self.assertEqual(client.get('/analysis/engineering/faults?mediaId=8').status_code,403)


if __name__=='__main__': unittest.main()
