import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_portable_archive_runs_with_a_separate_workspace_and_exports_a_context(self):
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest('openpyxl is optional in this test environment')
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            dist=folder/'dist'
            skill=folder/'jobdevelop'
            workspace=folder/'我的 求职'
            workspace.mkdir()
            env={key:value for key,value in os.environ.items() if not key.startswith('JOBDEVELOP_')}
            env.update(JOBDEVELOP_NODE=str(folder/'missing-node'),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')

            def run(*args):
                result=subprocess.run(args,cwd=ROOT,env=env,capture_output=True,encoding='utf-8')
                self.assertEqual(result.returncode,0,result.stderr or result.stdout)
                return result.stdout

            run(sys.executable,'scripts/package.py','--agent','--out-dir',str(dist))
            with zipfile.ZipFile(dist/'JobDevelop-Agent-Skill.zip') as archive:
                names=archive.namelist()
                self.assertIn('SKILL.md',names)
                self.assertIn('scripts/run.py',names)
                self.assertIn('references/hosts.md',names)
                self.assertNotIn('agents/openai.yaml',names)
                self.assertNotIn('scripts/install_skill.py',names)
                self.assertFalse(any(name.startswith(('data/','.runtime/','outputs/')) for name in names))
                archive.extractall(skill)
            cli=(sys.executable,str(skill/'scripts/run.py'),'--workspace',str(workspace))
            doctor=json.loads(run(*cli,'doctor'))
            self.assertEqual(doctor['workspace'],str(workspace.resolve()))
            self.assertEqual(doctor['excel']['backend'],'openpyxl')
            version=json.loads(run(*cli,'version'))
            self.assertEqual(version['sha256'],json.loads((skill/'RELEASE.json').read_text(encoding='utf-8'))['sha256'])

            (workspace/'简历.txt').write_text('项目经历\n检索系统\n• 用 Python 实现检索接口。',encoding='utf-8')
            profile=(cli[0],*cli[1:],'--profile','local')
            run(*profile,'init','--resume','简历.txt')
            run(*profile,'confirm','.runtime/profiles/local/projects.json')
            run(*profile,'targets','--companies','不限','--roles','后端开发')
            spec=(skill/'references/batch.md').read_text(encoding='utf-8')
            batch=json.loads(spec.split('```json\n')[1].split('\n```')[0])
            job=batch['jobs'][0]
            source=job['sources'][0]
            source['url']+='?session=fixture-secret'
            job['apply_url']=source['url']
            job['application_contact']={'email':'hire@example.org','url':source['url'],
                                        'quote':'请投递简历到 hire@example.org'}
            (workspace/'批次.json').write_text(json.dumps(batch,ensure_ascii=False),encoding='utf-8-sig')
            [job_id]=json.loads(run(*profile,'save','批次.json'))
            run(*profile,'export-context','--out','接续.json')
            raw=(workspace/'接续.json').read_text(encoding='utf-8')
            handoff=json.loads(raw)
            self.assertEqual(handoff['profile'],'local')
            self.assertEqual(handoff['projects'][0]['id'],'E1')
            self.assertEqual(handoff['known_jobs'][0]['id'],job_id)
            self.assertNotIn('fixture-secret',raw)
            self.assertNotIn('hire@example.org',raw)
            self.assertNotIn('简历.txt',raw)
            output=json.loads(run(*profile,'export'))['file']
            book=load_workbook(output,read_only=True)
            self.assertEqual(book.sheetnames[0],'本轮变化')
            book.close()
            self.assertFalse((skill/'.runtime').exists())

    def test_all_archives_verify_and_installer_upgrades_then_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            dist=folder/'dist'
            codex_dir=folder/'codex'
            env=dict(os.environ,JOBDEVELOP_PYTHON=sys.executable,
                     PYTHONDONTWRITEBYTECODE='1')

            def run(*command,check=True):
                result=subprocess.run(command,cwd=ROOT,env=env,capture_output=True,text=True)
                if check:
                    self.assertEqual(result.returncode,0,result.stderr or result.stdout)
                return result

            builder=(sys.executable,'scripts/package.py')
            run(*builder,'--release','--out-dir',str(dist))
            checked=run(*builder,'--check','--out-dir',str(dist))
            self.assertEqual(len(checked.stdout.splitlines()),4)
            with zipfile.ZipFile(dist/'JobDevelop-Skill-分享包.zip') as archive:
                archive.extractall(folder/'share')
            installer=folder/'share/安装到 Codex.command'
            installed=codex_dir/'skills/jobdevelop'
            install=('sh',str(installer),'--codex-dir',str(codex_dir))
            (installed/'scripts').mkdir(parents=True)
            (installed/'SKILL.md').write_text('Legacy skill')
            old_run=installed/'scripts/run'
            old_run.write_text('#!/bin/sh\nprintf old-version\\n\n')
            profile=folder/'workspace/.runtime/profiles/demo/state.json'
            profile.parent.mkdir(parents=True)
            profile.write_text('fixture')

            run(*install,'--upgrade')
            version=json.loads(run('sh',str(installed/'scripts/run'),'version').stdout)
            workspace=json.loads(run('./jobflow','version').stdout)
            self.assertEqual(version['sha256'],workspace['sha256'])
            listed=run(*install,'--list-backups').stdout.splitlines()
            original_backup=listed[0].split()[0]
            run(*install,'--upgrade')
            self.assertEqual(run(*install,'--list-backups').stdout.splitlines(),listed)
            run(*install,'--rollback',original_backup)
            self.assertEqual((installed/'SKILL.md').read_text(),'Legacy skill')
            run(*install,'--rollback')
            self.assertEqual(json.loads(run('sh',str(installed/'scripts/run'),'version').stdout)['sha256'],workspace['sha256'])
            self.assertEqual(profile.read_text(),'fixture')

            applied=dist/'JobDevelop_App.zip'
            tampered=folder/'tampered.zip'
            with zipfile.ZipFile(applied) as source,zipfile.ZipFile(tampered,'w') as changed:
                for entry in source.infolist():
                    changed.writestr(entry, b'changed' if entry.filename=='README.md' else source.read(entry))
            tampered.replace(applied)
            result=run(*builder,'--check','--out-dir',str(dist),check=False)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('README.md',result.stderr)

    def test_private_backup_requires_explicit_flag_and_blocks_dist(self):
        with tempfile.TemporaryDirectory() as tmp:
            backups=Path(tmp)/'backups'
            env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
            no_args=subprocess.run([sys.executable,'scripts/package.py'],cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertNotEqual(no_args.returncode,0)
            blocked=subprocess.run([sys.executable,'scripts/package.py','--private-backup','--out-dir',str(ROOT/'dist')],
                                   cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertNotEqual(blocked.returncode,0)
            self.assertIn('dist/',blocked.stderr)
            ok=subprocess.run([sys.executable,'scripts/package.py','--private-backup','--out-dir',str(backups)],
                              cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertEqual(ok.returncode,0,ok.stderr)
            self.assertTrue((backups/'JobDevelop_Workflow.zip').is_file())


if __name__=='__main__':
    unittest.main()
