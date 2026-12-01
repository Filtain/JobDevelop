#!/usr/bin/env python3
"""Build and verify JobDevelop release archives or create a private project backup."""
import argparse
import os
from pathlib import Path
import tempfile
import zipfile

from release import CODEX_FILES, MANIFEST, ROOT, SKILL_FILES, make_manifest, manifest_bytes, sha256

ARCHIVES={'agent':'JobDevelop-Agent-Skill.zip','application':'JobDevelop_App.zip',
          'skill':'jobdevelop-skill.zip','share':'JobDevelop-Skill-分享包.zip'}
APP_FILES=('AGENTS.md','LICENSE','README.md','README_CN.md','WORKFLOW.md','jobflow','开始求职.command',
           'scripts/package.py','assets/logo-dark.svg','assets/logo-light.svg','assets/workbook-preview.png')
SHARE_FILES=('先读我.txt','安装到 Codex.command')


def files_for(kind):
    prefix='jobdevelop/' if kind in ('skill','share') else ''
    members=SKILL_FILES if kind=='agent' else (*SKILL_FILES,*CODEX_FILES)
    files={prefix+name:ROOT/name for name in members}
    if kind=='application':
        extras=[*(ROOT/name for name in APP_FILES),*sorted((ROOT/'tests').glob('test_*.py')),
                *(ROOT/'packaging/share'/name for name in SHARE_FILES)]
        files.update({str(path.relative_to(ROOT)):path for path in extras})
    elif kind=='share':
        files.update({name:ROOT/'packaging/share'/name for name in SHARE_FILES})
    return files,prefix+MANIFEST


def verify_archive(path,kind,manifest):
    files,marker=files_for(kind)
    with zipfile.ZipFile(path) as archive:
        entries=archive.namelist()
        expected=set(files)|{marker}
        if len(entries)!=len(expected) or set(entries)!=expected:
            raise ValueError(f'{path.name} 的文件清单与源码不一致。')
        if kind=='agent':
            sizes=[entry.file_size for entry in archive.infolist()]
            if (path.stat().st_size>16*1024**2 or len(sizes)>1024
                    or max(sizes)>2*1024**2 or sum(sizes)>16*1024**2):
                raise ValueError('通用技能包超过导入规格的体积限制。')
        if archive.read(marker)!=manifest_bytes(manifest):
            raise ValueError(f'{path.name} 的版本清单与源码不一致。')
        for name,source in files.items():
            checksum=manifest['files'].get(str(source.relative_to(ROOT))) or sha256(source.read_bytes())
            if sha256(archive.read(name))!=checksum:
                raise ValueError(f'{path.name} 中的 {name} 与源码不一致。')


def build_release(output,kinds):
    manifest=make_manifest(ROOT)
    with tempfile.TemporaryDirectory(prefix='.jobdevelop-release-',dir=output) as temp:
        stage=Path(temp)
        for kind in kinds:
            files,marker=files_for(kind)
            path=stage/ARCHIVES[kind]
            with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as archive:
                for name,source in files.items():
                    if source.is_symlink() or not source.is_file():
                        raise ValueError('缺少可分发的文件：'+str(source.relative_to(ROOT)))
                    archive.write(source,name)
                archive.writestr(marker,manifest_bytes(manifest))
            verify_archive(path,kind,manifest)
        if make_manifest(ROOT)!=manifest:
            raise ValueError('构建时源码有变化，请重新执行发布。')
        for kind in kinds:
            name=ARCHIVES[kind]
            path=output/name
            os.replace(stage/name,path)
            print(path)


def backup_project(output):
    dest=output/'JobDevelop_Workflow.zip'
    with tempfile.TemporaryDirectory(prefix='.jobdevelop-backup-',dir=output) as temp:
        path=Path(temp)/dest.name
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for directory,dirs,files in os.walk(ROOT):
                here=Path(directory)
                dirs[:]=sorted(name for name in dirs if name not in ('dist','node_modules','__pycache__')
                               and not name.startswith('.') and here/name!=output)
                for name in sorted(files):
                    source=here/name
                    if (name.startswith('.') or name=='library_identity.json'
                            or source.suffix in ('.pyc','.lock') or source.is_symlink()):
                        continue
                    archive.write(source,source.relative_to(ROOT))
        os.replace(path,dest)
    print(dest)


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--agent',action='store_const',const='agent',dest='kind',help='生成供通用助手导入的技能 ZIP')
    mode.add_argument('--application',action='store_const',const='application',dest='kind')
    mode.add_argument('--skill',action='store_const',const='skill',dest='kind')
    mode.add_argument('--share',action='store_const',const='share',dest='kind')
    mode.add_argument('--release',action='store_true',help='构建并验证全部分发包')
    mode.add_argument('--check',action='store_true',help='检查现有分发包是否与源码一致')
    mode.add_argument('--private-backup',action='store_true',help='创建仅供本人保存的私有历史归档（默认输出到 .runtime/backups/）')
    parser.add_argument('--out-dir',type=Path)
    args=parser.parse_args()
    default_out=(ROOT/'.runtime'/'backups') if args.private_backup else (ROOT/'dist')
    output=(args.out_dir or default_out).expanduser().resolve()
    if args.private_backup and output==(ROOT/'dist').resolve():
        raise ValueError('私有备份含个人资料，不能写入 dist/，请使用默认 .runtime/backups/ 或其他独立目录。')
    if args.check:
        manifest=make_manifest(ROOT)
        for kind,name in ARCHIVES.items():
            verify_archive(output/name,kind,manifest)
            print(f"{name} {manifest['version']} {manifest['sha256']}")
        return
    output.mkdir(parents=True,exist_ok=True)
    if args.release or args.kind:
        build_release(output,tuple(ARCHIVES) if args.release else (args.kind,))
    else:
        backup_project(output)


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,zipfile.BadZipFile) as exc:
        raise SystemExit(str(exc))
