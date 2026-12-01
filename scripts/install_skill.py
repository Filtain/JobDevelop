"""Install, upgrade, or roll back a packaged JobDevelop skill."""
import argparse
from contextlib import contextmanager
import datetime as dt
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from file_lock import exclusive_lock
from release import CODEX_FILES, MANIFEST, ROOT, SKILL_FILES, verified_manifest


@contextmanager
def installation_lock(skills):
    skills.mkdir(parents=True,exist_ok=True)
    with exclusive_lock(skills/'.jobdevelop-install.lock'):
        yield


def backup_id(backups):
    stamp=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backups.mkdir(parents=True,exist_ok=True)
    return Path(tempfile.mkdtemp(prefix='jobdevelop-'+stamp+'-',dir=backups))


def replace_skill(staged,target,backups):
    backup=None
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError('安装位置不是普通目录：'+str(target))
    if target.exists():
        backup=backup_id(backups)
        try:
            target.rename(backup/'skill')
        except BaseException:
            backup.rmdir()
            raise
    try:
        staged.rename(target)
    except BaseException:
        if backup is not None:
            (backup/'skill').rename(target)
            backup.rmdir()
        raise
    return backup


def available_backups(backups):
    return sorted((path for path in backups.glob('jobdevelop-*') if (path/'skill/SKILL.md').is_file()),
                  reverse=True)


def install(source,target,backups,*,upgrade=False):
    desired=verified_manifest(source,required=True)
    with installation_lock(target.parent):
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError('安装位置不是普通目录：'+str(target))
        if target.exists():
            try:
                current=verified_manifest(target,required=True)
            except (ValueError,OSError):
                current=None
            if current==desired and all((target/name).is_file() and
                                        (target/name).read_bytes()==(source/name).read_bytes()
                                        for name in CODEX_FILES):
                return desired,None,False
            if not upgrade:
                if not sys.stdin.isatty():
                    raise ValueError('已有 JobDevelop。使用 --upgrade 安装并自动备份现有版本。')
                answer=input(f"升级到 {desired['version']} 并备份当前版本？[y/N] ").strip().lower()
                if answer not in ('y','yes'):
                    return None,None,False
        with tempfile.TemporaryDirectory(prefix='.jobdevelop-stage-',dir=target.parent) as temp:
            staged=Path(temp)/'jobdevelop'
            for name in (*SKILL_FILES,*CODEX_FILES,MANIFEST):
                dst=staged/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source/name,dst)
            for name in ('scripts/run','scripts/start_xhs.sh'):
                script=staged/name
                script.chmod(script.stat().st_mode | 0o100)
            verified_manifest(staged,required=True)
            backup=replace_skill(staged,target,backups)
    return desired,backup,True


def rollback(backup_name,target,backups):
    with installation_lock(target.parent):
        candidates=available_backups(backups)
        if backup_name=='latest':
            entry=candidates[0] if candidates else None
        else:
            if not re.fullmatch(r'jobdevelop-[A-Za-z0-9_-]+',backup_name):
                raise ValueError('无效的备份编号。')
            entry=next((path for path in candidates if path.name==backup_name),None)
        if entry is None:
            raise ValueError('找不到该版本备份。使用 --list-backups 查看。')
        source=entry/'skill'
        if not (source/'scripts/run').is_file():
            raise ValueError('备份缺少运行入口。')
        with tempfile.TemporaryDirectory(prefix='.jobdevelop-stage-',dir=target.parent) as temp:
            staged=Path(temp)/'jobdevelop'
            shutil.copytree(source,staged,symlinks=True)
            if (staged/MANIFEST).exists():
                verified_manifest(staged,required=True)
            displaced=replace_skill(staged,target,backups)
    return entry,displaced


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--upgrade',action='store_true',help='安装新版并备份原版本')
    action.add_argument('--rollback',nargs='?',const='latest',metavar='备份编号',help='回滚到最近或指定备份')
    action.add_argument('--list-backups',action='store_true',help='列出可回滚备份')
    parser.add_argument('--codex-dir',type=Path,help='指定 Codex 主目录')
    args=parser.parse_args()
    codex_dir=(args.codex_dir or Path(os.environ.get('CODEX_HOME') or (Path.home()/'.codex'))).expanduser()
    target=codex_dir/'skills/jobdevelop'
    backups=codex_dir/'skill-install-backups'
    if args.list_backups:
        for entry in available_backups(backups):
            version=entry/'skill/VERSION'
            print(entry.name,version.read_text(encoding='utf-8').strip() if version.is_file() else '旧版')
        return
    if args.rollback:
        entry,displaced=rollback(args.rollback,target,backups)
        print(f'已恢复 {entry.name} 到 {target}')
        if displaced:
            print(f'切换前版本备份 {displaced}')
        return
    release,backup,changed=install(ROOT,target,backups,upgrade=args.upgrade)
    if release is None:
        print('已取消升级。')
    elif changed:
        print(f"已安装 JobDevelop {release['version']} 到 {target}")
    else:
        print(f"当前已安装 JobDevelop {release['version']}。")
    if backup:
        print(f'现有版本备份 {backup}')


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError) as exc:
        raise SystemExit(str(exc))
