from contextlib import redirect_stdout
from email import policy
from copy import deepcopy
import datetime as dt
from email.parser import BytesParser
import hashlib
import io
import json
from pathlib import Path
import smtplib
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import apply_mail
import jobflow
import job_status
import run_report
import resume_intake


class ApplicantWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.file=self.folder/'candidate.txt'
        self.file.write_text('项目经历\n检索服务\n• 使用 Python 编写检索服务，测试异常处理。\n教育背景\n本科')
        jobflow.init(self.folder,self.file,False)
        self.state=jobflow.read(self.folder/'state.json')
        self.url='https://www.xiaohongshu.com/explore/123'
        self.job={'platform':'小红书','company':'公司','team':'开发','title':'研发','job_type':'实习',
          'role_family':'研发','location':'上海','status':'unverified','features':[], 'apply_url':self.url,
          'sources':[{'url':self.url,'source_type':'xiaohongshu','checked_at':'2026-11-23','content_verified':True}],
          'requirements':[{'requirement':'Python 开发','support':'direct','evidence_ids':['E1'],'rationale':'项目原文'}],
          'eligibility':[{'state':'pending','reason':'时长待确认'}],'jd':'开发检索服务','target_fit':{'status':'match','reason':'研发'},
          'application_contact':{'url':self.url,'email':'jobs@example.org','quote':'请投递简历到 jobs@example.org'}}

    def test_intake_preserves_source_and_validates_evidence(self):
        ev=self.state['resume']['evidence']
        self.assertEqual(len(ev),1)
        self.assertIn('Python',ev[0]['facts'][1])
        resume_intake.validate_evidence(ev,jobflow.read(self.folder/'pages.json'))
        self.assertEqual(self.file.read_bytes(),(self.folder/self.state['resume']['attachment']).read_bytes())
        ev[0]['facts']=['不存在的项目成果']
        with self.assertRaises(ValueError):resume_intake.validate_evidence(ev,jobflow.read(self.folder/'pages.json'))

    def test_numbered_bilingual_headings_and_ocr_punctuation(self):
        pages=['二、项目经历 / Projects\n📌 检索系统\n• 用 Ｐｙｔｈｏｎ 3.12 搭建服务。\n三、教育经历（Education）\n本科']
        evidence=resume_intake.propose(pages)
        self.assertEqual(len(evidence),1)
        self.assertNotIn('本科',evidence[0]['facts'])
        evidence[0]['facts'][-1]='用 Python 3.12 搭建服务'
        resume_intake.validate_evidence(evidence,pages)
        evidence[0]['facts'][-1]='用 Python 312 搭建服务'
        with self.assertRaises(ValueError):
            resume_intake.validate_evidence(evidence,pages)

    def test_save_retry_does_not_validate_or_mutate_jobs(self):
        batch={'run_id':'first','coverage':dict.fromkeys(jobflow.PLATFORMS,'fixture'),'jobs':[self.job]}
        ids,changed=jobflow.save_batch(self.state,batch)
        self.assertTrue(changed)
        with patch.object(jobflow,'save_job') as save:
            reordered=json.loads(json.dumps(batch,sort_keys=True))
            self.assertEqual(jobflow.save_batch(self.state,reordered),(ids,False))
            legacy=hashlib.sha256(jobflow.core.dump(batch).encode()).hexdigest()
            self.state['runs'][0]['fingerprint']=legacy
            self.assertEqual(jobflow.save_batch(self.state,batch),(ids,False))
            with self.assertRaisesRegex(ValueError,'不同内容'):
                jobflow.save_batch(self.state,dict(batch,jobs=[]))
            save.assert_not_called()

    def test_profile_manual_decision_retraction_and_target_change(self):
        workspace=self.folder/'workspace'
        folder=workspace/'.runtime/profiles/demo'
        folder.mkdir(parents=True)
        key=jobflow.save_job(self.state,self.job)
        self.state.update(confirmed=True,targets={'companies':'不限','roles':'研发'})
        jobflow.core.atomic_write(folder/'state.json',self.state)

        def cli(*args):
            console=io.StringIO()
            with patch.object(sys,'argv',['jobflow','--profile','demo',*args]), \
                    patch.object(jobflow.core,'WORKSPACE',workspace),redirect_stdout(console):
                jobflow.main()
            return console.getvalue()

        saved=json.loads(cli('decide',key,'applied','--quote','官网已投','--source-ref','message-1'))
        state=jobflow.read(folder/'state.json')
        previous_revision=state['revision']
        columns=jobflow.COLUMNS
        result=jobflow.match_and_rows(state,folder)['暂不匹配'][0]
        self.assertEqual(result[columns.index('投递状态')],'已投递（手动）')
        self.assertEqual(json.loads(cli('decide',key,'applied','--quote','官网已投','--source-ref','message-1')),saved)
        self.assertEqual(jobflow.read(folder/'state.json')['revision'],previous_revision)
        events=self.folder/'events.json'
        jobflow.core.atomic_write(events,{'type':'retract','target_id':saved['saved'][0],
                                         'quote':'撤回已投递','source_ref':'message-2'})
        cli('feedback',str(events))
        cli('targets','--companies','不限','--roles','研发或 Agent')
        state=jobflow.read(folder/'state.json')
        self.assertEqual(state['opportunities'][key]['target_fit']['status'],'uncertain')
        row=jobflow.match_and_rows(state,folder)['岗位清单'][0]
        self.assertIn('重新匹配',row[columns.index('缺口与待核实条件')])
        state['opportunities'][key]['target_fit']['status']='mismatch'
        self.assertEqual(jobflow.match_and_rows(state,folder)['岗位清单'],[row])
        self.assertEqual(json.loads(cli('profiles'))[0]['jobs'],1)
        self.assertEqual(len(json.loads(cli('show'))['feedback']),2)

    def test_openpyxl_export_without_node_preserves_columns_and_links(self):
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest('openpyxl is optional')
        self.job.update(published_at='2026-11-21',jd='=literal JD')
        key=jobflow.save_job(self.state,self.job)
        # Omitting a date during a refresh preserves the last observed date.
        self.job.pop('published_at')
        jobflow.save_job(self.state,self.job)
        statefile=self.folder/'.runtime/profiles/demo/state.json'
        jobflow.core.atomic_write(statefile,self.state)
        console=io.StringIO()
        args=['jobflow','--profile','demo','export']
        with patch.object(jobflow.core,'WORKSPACE',self.folder), \
                patch.object(sys,'argv',args),patch.object(jobflow,'node_command') as node,redirect_stdout(console):
            jobflow.main()
        node.assert_not_called()
        path=self.folder/'outputs/demo-岗位清单.xlsx'
        self.assertEqual(json.loads(console.getvalue())['file'],str(path.resolve()))
        book=load_workbook(path)
        self.assertEqual(book.sheetnames,['本轮变化','岗位清单','暂不匹配'])
        sheet=book['岗位清单']
        headers=[sheet.cell(1,c).value for c in range(1,len(jobflow.COLUMNS)+1)]
        self.assertEqual(headers,jobflow.COLUMNS)
        self.assertEqual(headers[:8],['公司名称','岗位名称','位置','排序分','匹配度','岗位状态','截止日期','投递状态'])
        col=lambda name:headers.index(name)+1
        self.assertEqual(sheet.freeze_panes,'A2')
        self.assertTrue(sheet.tables)
        self.assertEqual(sheet.cell(2,col('求职链接')).hyperlink.target,self.url)
        self.assertEqual(sheet.cell(2,col('邮箱来源')).hyperlink.target,self.url)
        self.assertEqual(sheet.cell(2,col('岗位 JD')).data_type,'s')
        self.assertEqual(sheet.cell(2,col('岗位 ID')).value,key)
        self.assertEqual(sheet.cell(2,col('匹配度')).value,100)
        self.assertEqual(sheet.cell(2,col('排序分')).value,85)
        self.assertEqual(sheet.cell(2,col('发布日期')).value,'2026-11-21')
        # High scores and status badge get subtle semantic fills.
        self.assertEqual(sheet.cell(2,col('排序分')).fill.fgColor.rgb[-6:],'E6F4EA')
        self.assertEqual(sheet.cell(2,col('匹配度')).fill.fgColor.rgb[-6:],'E6F4EA')
        self.assertEqual(sheet.cell(2,col('岗位状态')).fill.fgColor.rgb[-6:],'FEF7E0')
        book.close()

    def test_node_fallback_keeps_formula_like_job_data_as_text(self):
        from runtime_deps import check_node
        try:
            from openpyxl import load_workbook
            import lxml
        except ImportError:
            self.skipTest('workbook test dependencies are optional')
        if not check_node('jobs_workbook.cjs')['available']:
            self.skipTest('artifact-tool is optional')
        self.job['jd']='=literal JD'
        jobflow.save_job(self.state,self.job)
        path=self.folder/'node-export.xlsx'
        with patch.dict(sys.modules,{'jobs_workbook':None}):
            jobflow.export(self.folder,self.state,path)
        book=load_workbook(path)
        sheet=book['岗位清单']
        headers=[sheet.cell(1,c).value for c in range(1,len(jobflow.COLUMNS)+1)]
        col=lambda name:headers.index(name)+1
        self.assertEqual(sheet.cell(2,col('岗位 JD')).value,'=literal JD')
        self.assertEqual(sheet.cell(2,col('岗位 JD')).data_type,'s')
        self.assertEqual(sheet.cell(2,col('求职链接')).hyperlink.target,self.url)
        book.close()

    def test_verified_official_contact_and_long_preview(self):
        url='https://example.org/careers/engineering'
        self.job['sources'][0].update(url=url,source_type='official')
        self.job['application_contact']['url']=url
        body='申请正文。'*1500
        with patch.object(apply_mail,'ask',side_effect=['applicant@gmail.com','','fixture']), \
                patch.object(apply_mail,'confirm_preview',return_value=True) as preview, \
                patch.object(smtplib,'SMTP_SSL') as smtp,redirect_stdout(io.StringIO()):
            client=smtp.return_value.__enter__.return_value
            client.send_message.return_value={}
            apply_mail.send_interactive(self.folder,self.job,'official',self.file,'职位申请',body)
            self.assertIn(body,preview.call_args.args[0])
            self.assertEqual(preview.call_args.args[1],'jobs@example.org')
            client.send_message.assert_called_once()
        self.assertEqual(apply_mail.application_statuses(self.folder),{'official':'sent'})

    def test_newer_mirror_and_failed_recheck_do_not_replace_official_opening(self):
        when=dt.datetime(2026,11,25,12,tzinfo=dt.timezone.utc)
        official='https://example.org/careers/role'
        primary=deepcopy(self.job)
        primary.update(platform='公司官网',status='verified_open',apply_url=official,
                       sources=[{'url':official,'source_type':'official','checked_at':when.isoformat(),
                                 'content_verified':True,'open_verified':True}])
        primary.pop('application_contact')
        key=jobflow.save_job(self.state,primary,as_of=when)
        mirror=deepcopy(self.job)
        mirror.update(same_as=key,status='closed')
        later=when+dt.timedelta(days=5)
        mirror['sources'][0].update(checked_at=later.isoformat(),
                                  opening={'state':'closed','checked_at':later.isoformat()})
        jobflow.save_job(self.state,mirror,as_of=later)
        outcome=self.state['opportunities'][key]
        self.assertEqual(outcome['status'],'verified_open')
        self.assertEqual(job_status.current(outcome,later)['url'],official)

        failed=deepcopy(primary)
        failed.update(same_as=key,status='unverified')
        failed['sources'][0].update(checked_at=later.isoformat(),content_verified=False,open_verified=False)
        jobflow.save_job(self.state,failed,as_of=later)
        outcome=self.state['opportunities'][key]
        proof=job_status.current(outcome,later)
        self.assertEqual(proof['checked_at'],when.isoformat())
        self.assertEqual(job_status.current(outcome,when+dt.timedelta(days=14))['status'],'unverified')
        self.assertTrue(job_status.current(outcome,when+dt.timedelta(days=14))['stale'])

        closed=deepcopy(failed)
        closed['sources'][0]['opening']={'state':'closed','checked_at':later.isoformat(),'quote':'招聘已结束'}
        jobflow.save_job(self.state,closed,as_of=later)
        jobflow.save_job(self.state,dict(primary,same_as=key),as_of=later)
        outcome=self.state['opportunities'][key]
        self.assertEqual(job_status.current(outcome,later)['status'],'closed')
        self.assertEqual(job_status.current(outcome,later)['quote'],'招聘已结束')

    def test_run_report_covers_real_changes_and_retry_without_losing_jobs(self):
        now=dt.datetime.now(dt.timezone.utc)
        open_source='https://example.org/careers/role'
        job=deepcopy(self.job)
        job.update(platform='公司官网',status='verified_open',apply_url=open_source,
                   deadline_at=(now.astimezone().date()+dt.timedelta(days=3)).isoformat(),
                   sources=[{'url':open_source,'source_type':'official','checked_at':now.isoformat(),
                             'content_verified':True,'opening':{'state':'open','checked_at':now.isoformat()}}])
        job.pop('application_contact')
        done={site:{'status':'complete','summary':'检索已完成'} for site in jobflow.PLATFORMS}
        [key],_=jobflow.save_batch(self.state,{'run_id':'first','coverage':done,'jobs':[job]})
        first=run_report.report_for(self.state,'first')
        self.assertEqual([r['kind'] for r in first['changes']],['新增'])
        self.assertEqual([r['kind'] for r in first['review_queue']],['即将截止'])

        blocked=dict(done,领英={'status':'blocked','summary':'访问受限'})
        jobflow.save_batch(self.state,{'run_id':'blocked','coverage':blocked,'jobs':[]})
        second=run_report.report_for(self.state)
        self.assertFalse(second['changes'])
        self.assertEqual(second['coverage']['领英']['last_complete_at'],first['at'])
        self.assertIn(key,self.state['opportunities'])
        self.assertTrue(any(row[0]=='待重试' and row[2]=='领英' for row in run_report.sheet_rows(second)))

        changed=deepcopy(job)
        changed.update(jd='增加服务治理职责',status='closed')
        changed['eligibility'][0].update(state='no',reason='要求连续六个月')
        changed['sources'][0]['opening'].update(state='closed',quote='已结束招聘')
        jobflow.save_batch(self.state,{'run_id':'changed','coverage':done,'jobs':[changed,changed]})
        latest=run_report.report_for(self.state)
        self.assertEqual([r['kind'] for r in latest['changes']],['JD 变化','门槛变化','确认下线'])
        self.assertEqual(latest['changes'][-1]['url'],open_source)
        self.assertEqual(latest['review_queue'],[])
        self.assertEqual(run_report.report_for(self.state,'first'),first)

    def test_sort_gates_and_provenance(self):
        jobflow.core.upsert(self.state,jobflow.prepare(self.job,self.state))
        self.assertEqual(len(jobflow.match_and_rows(self.state,self.folder)['岗位清单']),1)
        self.job['eligibility'][0]['state']='no'
        jobflow.core.upsert(self.state,jobflow.prepare(self.job,self.state))
        self.assertEqual(len(jobflow.match_and_rows(self.state,self.folder)['暂不匹配']),1)
        self.job['requirements'][0]['evidence_ids']=['E989']
        with self.assertRaises(ValueError):jobflow.prepare(self.job,self.state)
        self.job['application_contact']['quote']='普通客服 jobs@example.org'
        with self.assertRaises(ValueError):apply_mail.contact(self.job)

    def test_mail_attachment_delivery_id_and_uncertain_results(self):
        message=apply_mail.compose('applicant@example.org','jobs@example.org','申请：开发','您好',self.file)
        delivered=BytesParser(policy=policy.default).parsebytes(message.as_bytes())
        self.assertEqual(next(delivered.iter_attachments()).get_payload(decode=True),self.file.read_bytes())
        with apply_mail.ledger(self.folder) as db:
            smtp=Mock();smtp.send_message.return_value={}
            apply_mail.submit(db,smtp,'A',message)
            with self.assertRaises(sqlite3.IntegrityError):apply_mail.submit(db,smtp,'A',message)
            smtp.send_message.assert_called_once()
            smtp.send_message.side_effect=smtplib.SMTPServerDisconnected()
            with self.assertRaises(smtplib.SMTPServerDisconnected):apply_mail.submit(db,smtp,'B',message)
            self.assertEqual(db.execute('SELECT status FROM applications WHERE job_id="B"').fetchone()[0],'uncertain')
            smtp.send_message.side_effect=smtplib.SMTPRecipientsRefused({})
            with self.assertRaises(smtplib.SMTPRecipientsRefused):apply_mail.submit(db,smtp,'C',message)
            self.assertFalse(db.execute('SELECT status FROM applications WHERE job_id="C"').fetchone())

    def test_cancel_does_not_contact_mail_provider(self):
        with patch.object(apply_mail,'ask',return_value='applicant@example.org'), \
                patch.object(apply_mail,'confirm_preview',return_value=False),patch.object(smtplib,'SMTP_SSL') as smtp:
            apply_mail.send_interactive(self.folder,self.job,'key',self.file,'职位申请','申请正文。')
            smtp.assert_not_called()

    def test_single_job_url_and_explicit_cross_platform_merge(self):
        url='https://www.shixiseng.com/intern/inn_example'
        self.job['apply_url']=url
        self.job['sources'][0]['url']=url
        self.job.pop('application_contact')
        key=jobflow.save_job(self.state,self.job)
        self.job['title']='新展示标题'
        self.assertEqual(jobflow.save_job(self.state,self.job),key)
        other='https://www.linkedin.com/jobs/view/123'
        self.job.update(same_as=key,apply_url=other,platform='领英')
        self.job['sources'][0]['url']=other
        self.assertEqual(jobflow.save_job(self.state,self.job),key)
        self.assertEqual(len(self.state['opportunities'][key]['sources']),2)

    def test_distinct_jobs_with_shared_url(self):
        first=jobflow.core.upsert(self.state,jobflow.prepare(self.job,self.state))
        self.job['title']='平台开发'
        second=jobflow.core.upsert(self.state,jobflow.prepare(self.job,self.state))
        self.assertNotEqual(first,second)

    def test_export_context_pii_warning_and_redaction(self):
        workspace=self.folder/'pii-ws'
        folder=workspace/'.runtime/profiles/demo'
        folder.mkdir(parents=True)
        self.state['resume']['evidence'][0]['facts'].append('联系 private@example.org 或 13812345678')
        self.state.update(confirmed=True,targets={'companies':'不限','roles':'后端，邮箱 test@example.org'})
        jobflow.core.atomic_write(folder/'state.json',self.state)

        def run_ec(*extra):
            out=io.StringIO();err=io.StringIO()
            with patch.object(jobflow.core,'WORKSPACE',workspace), \
                    patch.object(sys,'argv',['jobflow','--profile','demo','export-context',*extra]), \
                    redirect_stdout(out),patch.object(sys,'stderr',err):
                jobflow.main()
            return json.loads(out.getvalue()),err.getvalue()

        raw_out=workspace/'raw.json'
        summary,stderr=run_ec('--out',str(raw_out))
        self.assertIn('pii_warnings',summary)
        self.assertNotIn('private@example.org',json.dumps(summary))
        self.assertNotIn('13812345678',json.dumps(summary))
        self.assertIn('--redact',stderr)

        redacted_out=workspace/'redacted.json'
        summary2,_=run_ec('--out',str(redacted_out),'--redact')
        self.assertNotIn('pii_warnings',summary2)
        self.assertTrue(summary2['redacted'])
        content=redacted_out.read_text(encoding='utf-8')
        self.assertNotIn('private@example.org',content)
        self.assertNotIn('13812345678',content)
        self.assertIn('[邮箱已脱敏]',content)
        self.assertIn('[手机号已脱敏]',content)

    def test_cross_platform_possible_duplicates_reported(self):
        done={site:{'status':'complete','summary':'已查'} for site in jobflow.PLATFORMS}
        first=deepcopy(self.job)
        first.update(platform='实习僧',company='北京示例科技有限公司',title='后端开发实习生',
                     apply_url='https://www.shixiseng.com/intern/inn_dup1')
        first['sources'][0]['url']=first['apply_url']
        first.pop('application_contact')
        second=deepcopy(first)
        second.update(platform='小红书',company='示例',title='后端开发实习生（上海）',location='上海-浦东',
                      apply_url='https://www.xiaohongshu.com/explore/dup2')
        second['sources'][0]['url']=second['apply_url']
        jobflow.save_batch(self.state,{'run_id':'dup-run','coverage':done,'jobs':[first,second]})
        report=run_report.report_for(self.state)
        self.assertEqual(len(report['possible_duplicates']),1)
        self.assertTrue(any(row[0]=='疑似重复' for row in run_report.sheet_rows(report)))

    def test_resume_intake_broader_headings_and_soft_hyphen(self):
        pages=['竞赛经历\n算法竞赛\n• 设计了高可用 micro-\nservices 架构。\n开源项目\nTinyKV\n• 实现持久化存储。\n荣誉奖项\n一等奖']
        ev=resume_intake.propose(pages)
        self.assertEqual(len(ev),2)
        self.assertEqual([item['section'] for item in ev],['算法竞赛','TinyKV'])
        ev[0]['facts'][-1]='设计了高可用 microservices 架构'
        resume_intake.validate_evidence(ev,pages)

    def test_save_dry_run_and_batch_error_collection(self):
        workspace=self.folder/'dryrun-ws'
        folder=workspace/'.runtime/profiles/demo'
        folder.mkdir(parents=True)
        self.state.update(confirmed=True,targets={'companies':'不限','roles':'后端开发'})
        jobflow.core.atomic_write(folder/'state.json',self.state)

        bad_job=deepcopy(self.job)
        bad_job.update(platform='未知平台',jd='',target_fit={'status':'bad','reason':''},
                       requirements=[{'requirement':'Go','support':'direct','evidence_ids':['E999'],'rationale':'无'}])
        bad_batch={'run_id':'bad-run','coverage':{'BOSS直聘':{'status':'complete','summary':'ok'}},'jobs':[bad_job]}
        bad_file=workspace/'bad.json'
        jobflow.core.atomic_write(bad_file,bad_batch)

        out=io.StringIO()
        with patch.object(jobflow.core,'WORKSPACE',workspace), \
                patch.object(sys,'argv',['jobflow','--profile','demo','save','--dry-run',str(bad_file)]), \
                redirect_stdout(out):
            with self.assertRaises(SystemExit) as cm:
                jobflow.main()
        self.assertEqual(cm.exception.code,1)
        report=json.loads(out.getvalue())
        self.assertFalse(report['valid'])
        paths={err['path'] for err in report['errors']}
        self.assertTrue({'coverage','jobs[0].platform','jobs[0].jd','jobs[0].target_fit','jobs[0].requirements[0].evidence_ids'}<=paths)
        self.assertEqual(jobflow.read(folder/'state.json')['revision'],1)

        with self.assertRaises(ValueError) as err_cm:
            jobflow.save_batch(self.state,bad_batch)
        self.assertIn('jobs[0].platform',str(err_cm.exception))
        self.assertIn('jobs[0].jd',str(err_cm.exception))

        good_batch={'run_id':'good-run','coverage':{p:{'status':'complete','summary':'ok'} for p in jobflow.PLATFORMS},
                    'jobs':[self.job]}
        good_file=workspace/'good.json'
        jobflow.core.atomic_write(good_file,good_batch)
        out2=io.StringIO()
        with patch.object(jobflow.core,'WORKSPACE',workspace), \
                patch.object(sys,'argv',['jobflow','--profile','demo','save','--dry-run',str(good_file)]), \
                redirect_stdout(out2):
            jobflow.main()
        ok_report=json.loads(out2.getvalue())
        self.assertTrue(ok_report['valid'])
        self.assertEqual(len(ok_report['changes']),1)
        self.assertEqual(jobflow.read(folder/'state.json')['opportunities'],{})
        self.assertEqual(jobflow.read(folder/'state.json')['revision'],1)


if __name__=='__main__':unittest.main()
