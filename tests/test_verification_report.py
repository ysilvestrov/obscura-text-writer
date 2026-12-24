import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.verify import validate_args, summarize, render_status, run_verification


@pytest.mark.parametrize('args',[['--collect-only'],['--co'],['--collect-only=true'],['--junitxml=old.xml'],['-o','addopts=--collect-only']])
@pytest.mark.req('DOCS-STATUS')
def test_collection_is_rejected(args):
    with pytest.raises(ValueError):validate_args(args)


@pytest.mark.parametrize('code,xml',[(1,'<testsuite tests="1"><testcase name="ok"/></testsuite>'),(0,'bad xml'),(0,None),(5,'<testsuite tests="0"/>'),(0,'<testsuite tests="1"><testcase name="skip"><skipped/></testcase></testsuite>')])
@pytest.mark.req('DOCS-STATUS')
def test_failure_cannot_be_reported_as_passed(code,xml):
    assert summarize(code,xml)['state']!='passed'


def test_actual_results_keep_failures_errors_and_skips_separate():
    xml='<testsuites><testsuite tests="4"><testcase name="ok"/><testcase name="bad"><failure/></testcase><testcase name="err"><error/></testcase><testcase name="skip"><skipped/></testcase></testsuite></testsuites>'
    result=summarize(1,xml)
    assert result==dict(state='failed',passed=1,failed=1,errors=1,skipped=1,reported=4)
    assert summarize(0,'<testsuite tests="1"><testcase name="ok"/></testsuite>')['state']=='passed'


def test_inconsistent_junit_counts_cannot_claim_success():
    assert summarize(0,'<testsuite tests="2"><testcase name="only-one"/></testsuite>')['state']=='unconfirmed'


@pytest.mark.parametrize('counter',['failures','errors','skipped'])
def test_contradictory_suite_outcomes_are_not_success(counter):
    assert summarize(0,f'<testsuite tests="1" {counter}="1"><testcase name="ok"/></testsuite>')['state']=='unconfirmed'


def test_status_names_snapshot_command_and_actual_execution():
    data=dict(commit='abc123',dirty=True,snapshot_sha256='hash',started_at='2026-10-21T12:00:00+00:00',finished_at='2026-10-21T12:01:00+00:00',duration_seconds=60,commands=[['python','-m','pytest','tests/one.py']],exit_code=0,result=summarize(0,'<testsuite tests="1"><testcase name="ok"/></testsuite>'))
    text=render_status(data)
    for value in ['abc123','hash','tests/one.py','passed: 1','skipped: 0','UTC']:assert value in text
    assert 'літературної' in text and 'collection' in text


def test_new_run_does_not_reuse_old_xml_and_nonzero_process_is_preserved(tmp_path):
    old=tmp_path/'artifacts/old';old.mkdir(parents=True)
    (old/'junit.xml').write_text('<testsuite tests="1"><testcase name="ok"/></testsuite>')
    calls=[]
    def runner(command,**kwargs):
        calls.append(command)
        class Result:returncode=2
        return Result()
    result=run_verification(tmp_path,['tests/synthetic.py'],runner=runner,identity=dict(commit='test',dirty=False,snapshot_sha256='test'))
    assert result['result']['state']=='unconfirmed' and result['exit_code']==2
    assert len(calls)==1
    assert '--junitxml='+str(old/'junit.xml') not in calls[0]
    assert (tmp_path/'docs/STATUS.md').is_file()


def test_runner_uses_actual_new_xml(tmp_path):
    def runner(command,**kwargs):
        path=Path(next(arg.split('=',1)[1] for arg in command if arg.startswith('--junitxml=')))
        path.write_text('<testsuites><testsuite tests="2"><testcase name="one"/><testcase name="two"><skipped/></testcase></testsuite></testsuites>')
        class Result:returncode=0
        return Result()
    data=run_verification(tmp_path,['tests/synthetic.py'],runner=runner,identity=dict(commit='test',dirty=False,snapshot_sha256='test'))
    assert data['result']['passed']==1 and data['result']['skipped']==1
    assert data['result']['state']=='passed'


def test_source_change_during_run_is_not_a_verified_snapshot(tmp_path,monkeypatch):
    from scripts import verify
    identities=iter([dict(commit='test',dirty=True,snapshot_sha256='before'),dict(commit='test',dirty=True,snapshot_sha256='after')])
    monkeypatch.setattr(verify,'source_identity',lambda root:next(identities))
    def runner(command,**kwargs):
        Path(next(arg.split('=',1)[1] for arg in command if arg.startswith('--junitxml='))).write_text('<testsuite tests="1"><testcase name="ok"/></testsuite>')
        class Result:returncode=0
        return Result()
    data=run_verification(tmp_path,[],runner=runner)
    assert data['result']['state']=='unconfirmed'
    assert data['source_changed_during_run']


@pytest.mark.req('DOCS-STATUS')
def test_verify_does_not_pass_basetemp(tmp_path):
    seen={}
    def runner(command,**kwargs):
        seen['command']=list(command)
        path=Path(next(arg.split('=',1)[1] for arg in command if arg.startswith('--junitxml=')))
        path.write_text('<testsuites><testsuite tests="1"><testcase name="one"/></testsuite></testsuites>')
        class Result:returncode=0
        return Result()
    run_verification(tmp_path,['tests/synthetic.py'],runner=runner,identity=dict(commit='test',dirty=False,snapshot_sha256='test'))
    assert not any(a.startswith('--basetemp') for a in seen['command'])


IDENTITY=dict(commit='test',dirty=False,snapshot_sha256='test')


OK_XML='<testsuite tests="1"><testcase name="ok"/></testsuite>'


def _recording_runner(commands,outcomes=((0,OK_XML),(0,OK_XML))):
    """Each call takes the next (exit code, JUnit XML), records argv and writes the XML where --junitxml points."""
    def runner(command,**kwargs):
        code,xml=outcomes[len(commands)]
        commands.append(list(command))
        Path(next(arg.split('=',1)[1] for arg in command if arg.startswith('--junitxml='))).write_text(xml)
        class Result:returncode=code
        return Result()
    return runner


def test_full_run_is_parallel_then_serial(tmp_path):
    commands=[]
    run_verification(tmp_path,[],runner=_recording_runner(commands),identity=IDENTITY,xdist_available=lambda:True)
    assert [c[3:-1] for c in commands]==[['-q','-n','auto','-m','not serial'],['-q','-m','serial']]
    assert [Path(c[-1].split('=',1)[1]).name for c in commands]==['junit-parallel.xml','junit-serial.xml']


def test_full_run_sums_both_passes(tmp_path):
    commands=[]
    data=run_verification(tmp_path,[],runner=_recording_runner(commands),identity=IDENTITY,xdist_available=lambda:True)
    assert data['result']==dict(state='passed',passed=2,failed=0,errors=0,skipped=0,reported=2)
    assert data['commands']==commands
    status=(tmp_path/'docs/STATUS.md').read_text(encoding='utf-8')
    assert '"not serial"' in status and '"serial", "--junitxml=' in status


@pytest.mark.req('DOCS-STATUS')
def test_failed_serial_pass_fails_the_run(tmp_path):
    failed='<testsuite tests="1"><testcase name="slow"><failure/></testcase></testsuite>'
    data=run_verification(tmp_path,[],runner=_recording_runner([],((0,OK_XML),(1,failed))),identity=IDENTITY,xdist_available=lambda:True)
    assert (data['result']['state'],data['result']['passed'],data['result']['failed'],data['exit_code'])==('failed',1,1,1)


@pytest.mark.req('DOCS-STATUS')
def test_empty_serial_pass_is_not_passed(tmp_path):
    data=run_verification(tmp_path,[],runner=_recording_runner([],((0,OK_XML),(5,'<testsuite tests="0"/>'))),identity=IDENTITY,xdist_available=lambda:True)
    assert (data['result']['state'],data['result']['passed'],data['exit_code'])==('unconfirmed',None,5)


def test_explicit_args_are_kept_as_given(tmp_path):
    commands=[]
    data=run_verification(tmp_path,['tests/synthetic.py'],runner=_recording_runner(commands),identity=IDENTITY,xdist_available=lambda:False)
    assert [c[1:-1] for c in commands]==[['-m','pytest','tests/synthetic.py']]
    assert Path(commands[0][-1].split('=',1)[1]).name=='junit.xml'
    assert data['result']['passed']==1


@pytest.mark.req('DOCS-STATUS')
def test_full_run_without_xdist_is_refused(tmp_path):
    from scripts.verify import MissingPlugin
    calls=[]
    with pytest.raises(MissingPlugin,match='pip install -r requirements-lock.txt'):
        run_verification(tmp_path,[],runner=lambda command,**kwargs:calls.append(command),identity=IDENTITY,xdist_available=lambda:False)
    assert calls==[]
    assert not (tmp_path/'docs/STATUS.md').exists()
    assert not (tmp_path/'artifacts').exists()


@pytest.mark.req('DOCS-STATUS')
def test_main_reports_missing_xdist_with_exit_2(monkeypatch,capsys):
    from scripts import verify
    monkeypatch.setattr(verify,'_xdist_available',lambda:False)
    monkeypatch.setattr(verify,'source_identity',lambda root:pytest.fail('verify must refuse before reading the snapshot'))
    assert verify.main([])==2
    assert 'pip install --no-deps -e ".[web,dev]"' in capsys.readouterr().err


def test_failed_parallel_pass_fails_the_run_even_if_serial_passes(tmp_path):
    failed='<testsuite tests="1"><testcase name="bad"><failure/></testcase></testsuite>'
    data=run_verification(tmp_path,[],runner=_recording_runner([],((1,failed),(0,OK_XML))),identity=IDENTITY,xdist_available=lambda:True)
    assert (data['result']['state'],data['result']['passed'],data['result']['failed'],data['exit_code'])==('failed',1,1,1)


def test_exit_code_is_the_first_nonzero_pass(tmp_path):
    failed='<testsuite tests="1"><testcase name="bad"><failure/></testcase></testsuite>'
    data=run_verification(tmp_path,[],runner=_recording_runner([],((1,failed),(5,'<testsuite tests="0"/>'))),identity=IDENTITY,xdist_available=lambda:True)
    assert (data['result']['state'],data['exit_code'])==('failed',1)


def test_interrupted_parallel_pass_skips_the_serial_pass(tmp_path):
    commands=[]
    data=run_verification(tmp_path,[],runner=_recording_runner(commands,((130,OK_XML),(0,OK_XML))),identity=IDENTITY,xdist_available=lambda:True)
    assert len(commands)==1
    assert (data['result']['state'],data['result']['passed'],data['exit_code'])==('unconfirmed',None,130)


def _verify_with_code_page_1250(checkout,*args):
    """#681: with redirected output Windows gives the streams the system code page; cp1250 has no Cyrillic."""
    (checkout/'scripts').mkdir()
    shutil.copy(Path(__file__).resolve().parents[1]/'scripts/verify.py',checkout/'scripts/verify.py')
    (checkout/'.gitignore').write_text('__pycache__/\n',encoding='utf-8')  # bytecode is not a change of the source
    (checkout/'test_one.py').write_text('def test_one():\n    pass\n',encoding='utf-8')
    for command in (['init','-q'],['add','-A'],['-c','user.name=t','-c','user.email=t@example.com','commit','-q','-m','one']):
        subprocess.run(['git',*command],cwd=checkout,check=True,capture_output=True)
    env={**os.environ,'PYTHONIOENCODING':'cp1250','PYTHONUTF8':'0'}
    return subprocess.run([sys.executable,'scripts/verify.py',*args],cwd=checkout,env=env,capture_output=True,timeout=60)


def test_a_green_run_exits_with_0_whatever_the_code_page(tmp_path):
    result=_verify_with_code_page_1250(tmp_path,'-q','test_one.py')
    assert (result.returncode,result.stderr)==(0,b'')
    report,counts=result.stdout.decode('utf-8').splitlines()
    assert report.startswith('Звіт: artifacts/verification-')
    assert counts=='{"state": "passed", "passed": 1, "failed": 0, "errors": 0, "skipped": 0, "reported": 1}'


def test_a_refusal_is_readable_whatever_the_code_page(tmp_path):
    result=_verify_with_code_page_1250(tmp_path,'--co')
    assert (result.returncode,result.stdout)==(2,b'')
    assert result.stderr.decode('utf-8').startswith('Не вдалося виконати перевірку: ')
