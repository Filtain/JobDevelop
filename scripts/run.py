"""Run JobDevelop with an explicit workspace and the current Python interpreter."""
import argparse
import os
from pathlib import Path
import runpy
import sys

TOOLS={'search':'search_boards.py','xhs-setup':'connect_xhs.py'}


def main():
    parser=argparse.ArgumentParser(description=__doc__,add_help=False,allow_abbrev=False)
    parser.add_argument('--workspace',type=Path)
    args,command=parser.parse_known_args()
    workspace=(args.workspace or Path(os.getenv('JOBDEVELOP_WORKSPACE') or Path.cwd())).expanduser().resolve()
    if not workspace.is_dir():
        parser.error('请指定一个已存在的求职工作区。')
    scripts=Path(__file__).resolve().parent
    tool=TOOLS.get(command[0]) if command else None
    os.umask(0o077)
    os.environ['JOBDEVELOP_WORKSPACE']=str(workspace)
    os.chdir(workspace)
    sys.dont_write_bytecode=True
    sys.argv=[str(scripts/(tool or 'jobflow.py')),*(command[1:] if tool else command or ['--help'])]
    runpy.run_path(sys.argv[0],run_name='__main__')


if __name__=='__main__':
    main()
