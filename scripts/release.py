"""Identify a distributable JobDevelop build by its version and file hashes."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
MANIFEST='RELEASE.json'
SKILL_FILES=(
    'VERSION','SKILL.md','requirements.txt','references/hosts.md','references/search.md','references/batch.md',
    'references/mail.md','references/feedback.md','scripts/run.py','scripts/jobflow.py','scripts/file_lock.py',
    'scripts/jobdevelop.py','scripts/job_status.py','scripts/run_report.py','scripts/release.py',
    'scripts/resume_intake.py','scripts/resume_ocr.js',
    'scripts/search_boards.py','scripts/board_search.cjs','scripts/boss_mcp.py','scripts/mcp_http.py',
    'scripts/shixiseng.py','scripts/connect_xhs.py','scripts/search_errors.py','scripts/setup_xhs.py',
    'scripts/start_xhs.sh','scripts/xhs_mcp.py','scripts/jobs_workbook.cjs','scripts/jobs_workbook.py',
    'scripts/workbook_links.py','scripts/runtime_deps.py','scripts/node_deps.cjs','scripts/apply_mail.py',
)
CODEX_FILES=('agents/openai.yaml','scripts/install_skill.py','scripts/run')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def manifest_bytes(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()


def make_manifest(root):
    files={}
    for name in SKILL_FILES:
        path=root/name
        if not path.is_file() or path.is_symlink():
            raise ValueError('缺少可校验的技能文件：'+name)
        files[name]=sha256(path.read_bytes())
    version=(root/'VERSION').read_text(encoding='utf-8').strip()
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version):
        raise ValueError('VERSION 需要主版本.次版本.修订版本。')
    return {'version':version,'sha256':sha256(manifest_bytes(files)),'files':files}


def verified_manifest(root,*,required=False):
    actual=make_manifest(root)
    expected=root/MANIFEST
    if expected.is_file():
        if json.loads(expected.read_text(encoding='utf-8'))!=actual:
            raise ValueError('版本清单与安装文件不一致。')
    elif required:
        raise ValueError('分发包中缺少 RELEASE.json。')
    return actual
