"""Build the portable Windows x64 release from a clean Git commit and verified wheels."""
import hashlib
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

WHEELS = {
    'pyzipper-0.4.0-py3-none-any.whl': 'aa7b8a0fe741d67aac36ead85f6e735af107b72f84e0775f2ed565fc0d3a2f02',
    'pycryptodomex-3.24.2-cp37-abi3-win_amd64.whl': '6e912e3a21061bf8f4ce89223cb46f5e98a6b32420d08d770605891a2be266c6',
}


def git(*args):
    return subprocess.check_output(['git', *args])


def build(wheels, output):
    if git('status', '--porcelain'):
        raise SystemExit('Commit changes before packaging')
    for name, digest in WHEELS.items():
        if hashlib.sha256((wheels / name).read_bytes()).hexdigest() != digest:
            raise SystemExit('Unexpected wheel: ' + name)
    prefix = output.stem + '/'
    with ZipFile(output, 'x', ZIP_DEFLATED) as out:
        for name in git('ls-files', '-z').decode().strip('\0').split('\0'):
            out.writestr(prefix + name, git('show', 'HEAD:' + name))
        for name in WHEELS:
            with ZipFile(wheels / name) as wheel:
                for member in wheel.namelist():
                    if not member.endswith('/') and not member.startswith('Cryptodome/SelfTest/'):
                        out.writestr(prefix + 'vendor/win_amd64/' + member, wheel.read(member))


if __name__ == '__main__':
    build(Path(sys.argv[1]), Path(sys.argv[2]))
