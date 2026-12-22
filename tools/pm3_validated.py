"""Select the hardware-tested PM3 device payload after the source build.

Only the four pinned PM3 members come from RC1. Build the app from source.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from pm3_build_contract import check_client, check_firmware, require

TAG = 'v4.23346'
COMMIT = 'dc0110c29d320e04b37ea436ee2924901407ae72'
URL = 'https://github.com/user-attachments/files/36532187/icopy-x-v1.2.0-rc.1.zip'
ARCHIVE = '726b1c33094ad8737aca906808918c5735b3c64dd6591e4ea2013fd64ba02fbe'
IPK = '4ef79fa7ed50c7c2dc1d210937376d8209263cef19cc4f29321a7949a559fa3b'
MANIFEST = 'res/firmware/pm3/manifest.json'
IMAGE = 'res/firmware/pm3/fullimage.elf'
FILES = {
    'pm3/proxmark3': 'build/proxmark3',
    'pm3/lua.zip': 'build/lua.zip',
    IMAGE: IMAGE,
    MANIFEST: MANIFEST,
}
TRANSITION = {'from': '30-11-2026 07:58:17', 'to': 'I138-A FACTORY 50ms'}


def select(metadata, release):
    if metadata['pm3_firmware_version'] != TAG:
        require(release != 'v1.2.0', 'v1.2.0 requires PM3 ' + TAG)
        return False
    require(metadata['source_commit'] == COMMIT, 'Unexpected upstream revision for ' + TAG)
    return True


def inputs(archive):
    require(sha256(archive).hexdigest() == ARCHIVE, 'RC1 archive hash mismatch')
    with ZipFile(BytesIO(archive)) as outer:
        ipk = outer.read('icopy-x-v1.2.0-rc.1.ipk')
    require(sha256(ipk).hexdigest() == IPK, 'RC1 IPK hash mismatch')
    with ZipFile(BytesIO(ipk)) as package:
        files = {name: package.read(name) for name in FILES}
    meta = json.loads(files[MANIFEST])
    require(select(meta, 'v1.2.0') and meta['fpga_update'] == TRANSITION,
            'Wrong RC1 FPGA transition')
    for name, field in ((IMAGE, 'pm3_firmware_sha256'), ('pm3/proxmark3', 'pm3_client_sha256'),
                        ('pm3/lua.zip', 'pm3_lua_sha256')):
        require(sha256(files[name]).hexdigest() == meta[field], 'RC1 manifest mismatch: ' + name)
    return files


def stage(root, archive=None):
    if archive is None:
        with urlopen(URL, timeout=60) as response:
            archive = response.read(14 * 1024 * 1024)
    files = inputs(archive)
    for name, dest in FILES.items():
        (root / dest).write_bytes(files[name])
    check_client(root / 'build/proxmark3')
    check_firmware(root / IMAGE)
    print('Selected issue 138 validated device components from ' + IPK)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Use the verified RC1 ZIP offline')
    parser.add_argument('--release', default='')
    args = parser.parse_args()
    if select(json.loads(Path(MANIFEST).read_bytes()), args.release):
        stage(Path.cwd(), args.archive.read_bytes() if args.archive else None)
