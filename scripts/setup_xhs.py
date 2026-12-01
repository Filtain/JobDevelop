#!/usr/bin/env python3
"""Install the pinned upstream macOS ARM64 release into this project only."""
import hashlib
import io
import json
from pathlib import Path
import platform
import tarfile
from urllib.request import Request, urlopen
import zipfile

from jobdevelop import WORKSPACE
VERSION = 'v2.7.4'
REPO = 'xpzouying/xiaohongshu-mcp'


def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': 'jobdevelop-setup/1.0'}), timeout=45) as r:
        return r.read()


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise SystemExit('This installer targets the current Mac ARM64; select another upstream release manually.')
    directory = WORKSPACE / '.runtime/bin'
    directory.mkdir(parents=True, exist_ok=True)
    directory.chmod(0o700)
    metadata = json.loads(fetch(f'https://api.github.com/repos/{REPO}/releases/tags/{VERSION}'))
    assets = [a for a in metadata['assets'] if 'darwin-arm64' in a['name']]
    if not assets:
        raise SystemExit('No matching release asset; no files installed.')
    installed = []
    for asset in assets:
        content = fetch(asset['browser_download_url'])
        digest = hashlib.sha256(content).hexdigest()
        expected = asset.get('digest')
        if expected and expected != 'sha256:' + digest:
            raise SystemExit('Release checksum mismatch')
        files = []
        if asset['name'].endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                files = [(Path(n).name, z.read(n)) for n in z.namelist() if not n.endswith('/')]
        elif asset['name'].endswith(('.tar.gz', '.tgz', '.tar')):
            with tarfile.open(fileobj=io.BytesIO(content), mode='r:*') as t:
                files = [(Path(n.name).name, t.extractfile(n).read()) for n in t.getmembers() if n.isfile()]
        else:
            files = [(asset['name'], content)]
        for name, blob in files:
            if name in ('xiaohongshu-mcp-darwin-arm64', 'xiaohongshu-login-darwin-arm64'):
                path = directory / name
                path.write_bytes(blob)
                path.chmod(0o700)
                installed.append(name)
    if 'xiaohongshu-mcp-darwin-arm64' not in installed:
        raise SystemExit('MCP executable absent in release assets')
    (WORKSPACE / '.runtime/install.json').write_text(json.dumps({'version': VERSION, 'installed': installed}, indent=2))
    print('Installed ' + ', '.join(installed))


if __name__ == '__main__':
    main()
