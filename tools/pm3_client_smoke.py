#!/usr/bin/env python3
"""Exercise an actual Iceman client against a loopback PM3 protocol fixture.

The fixture implements the v4.23346 capabilities-v11 handshake and hw version.
It tests client startup and FPGA diagnostics, not USB, firmware execution or RF.
An upstream protocol change must be reviewed rather than treated as a pass.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import threading

PARTS = ('3s100evq100', '2s30vq100', '2s50vq144')
PING, VERSION, UNIQUE_ID, CAPABILITIES, QUIT = 0x109, 0x107, 0x10c, 0x112, 0x113


def receive(connection, size):
    data = b''
    while len(data) < size:
        block = connection.recv(size - len(data))
        if not block:
            raise EOFError('Client disconnected')
        data += block
    return data


def serve(listener, part, armsrc, commands, errors):
    try:
        connection, _ = listener.accept()
        with connection:
            connection.settimeout(10)
            while True:
                magic, length, command = struct.unpack('<4sHH', receive(connection, 8))
                if magic != b'PM3a' or not length & 0x8000 or length & 0x7fff > 512:
                    raise ValueError('Unsupported PM3 command frame')
                payload = receive(connection, (length & 0x7fff) + 2)[:-2]
                commands.append(command)
                if command == QUIT:
                    return
                if command == PING:
                    reply = payload
                elif command == CAPABILITIES:
                    # Packed capabilities_t v11: USB, LF/HF; no RDV4/PM5 hardware.
                    reply = (struct.pack('<BII', 11, 0, 40000) + b'\x82\xff\x3f\x00' +
                             struct.pack('<HHB', 512, 4096, 0))
                elif command == VERSION:
                    version = ('  OS......... Iceman/v4.23346 ' + armsrc + '\n\n [ FPGA ]\n'
                               '  fpga_icopyx_hf.ncd image ' + part +
                               ' 30-09-2026 11:38:17\n').encode('ascii') + b'\0'
                    reply = struct.pack('<III', 0x270b0a40, 300000, len(version)) + version
                elif command in (UNIQUE_ID, 0x11a):  # optional HF field timeout setting
                    reply = b''
                else:
                    raise ValueError('Unexpected command: ' + hex(command))
                connection.sendall(struct.pack('<4sHbbH', b'PM3b', 0x8000 | len(reply),
                                               0, 0, command) + reply + b'b3')
    except (OSError, EOFError, ValueError) as error:
        errors.append(str(error))


def client_environment(binary):
    env = os.environ.copy()
    if os.name == 'nt':
        # The build runner's MinGW PATH must not hide a missing packaged DLL.
        system = Path(os.environ['SystemRoot'])
        env['PATH'] = os.pathsep.join(map(str, (binary.parent, system / 'System32', system)))
    return env


def execute(command, binary, arguments):
    return subprocess.run(command + ['--incognito'] + arguments, cwd=str(binary.parent),
                          env=client_environment(binary), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=25)


def check_result(result, commands, errors, part):
    output = result.stdout.decode('utf-8', errors='replace')
    if result.returncode or errors:
        raise ValueError('Client/fixture failed: exit={}, errors={}'.format(result.returncode, errors))
    if any(command not in commands for command in (PING, CAPABILITIES, VERSION, UNIQUE_ID, QUIT)):
        raise ValueError('Incomplete PM3 exchange: ' + repr(commands))
    if ('Communicating with PM3' not in output or
            'fpga_icopyx_hf.ncd image ' + part not in output or
            'AT91SAM7S512' not in output):
        raise ValueError('Missing hw version response')
    if ('chip mismatch' in output) != (part != PARTS[0]):
        raise ValueError('Incorrect FPGA diagnostic for ' + part)
    for failure in ('ARM firmware does not match', 'ERROR', 'timeout', 'offline', 'OFFLINE'):
        if failure in output:
            raise ValueError('Unexpected client diagnostic: ' + failure)


def smoke(binary, output, qemu=None, sysroot=None):
    binary = binary.resolve()
    output.mkdir(parents=True, exist_ok=False)
    command = [str(binary)]
    if qemu:
        if not sysroot:
            raise ValueError('--qemu requires --sysroot')
        command = [str(qemu.resolve()), '-L', str(sysroot.resolve())] + command
    report = dict(status='FAIL', client_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                  boundary='Loopback protocol fixture; no USB, firmware execution or RF', cases=[])
    try:
        version = execute(command, binary, ['--version'])
        version_text = version.stdout.decode('utf-8', errors='replace')
        (output / 'version.log').write_text(version_text, encoding='utf-8')
        match = re.search(r'\b([0-9a-f]{9}) compiler:', version_text)
        if version.returncode or not match:
            raise ValueError('Client startup failed: exit=' + str(version.returncode))
        for part in PARTS:
            commands, errors = [], []
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                listener.listen(1)
                listener.settimeout(10)
                thread = threading.Thread(target=serve, daemon=True,
                                          args=(listener, part, match[1], commands, errors))
                thread.start()
                try:
                    result = execute(command, binary, ['-p', 'tcp:127.0.0.1:' +
                                     str(listener.getsockname()[1]), '-c', 'hw version'])
                finally:
                    thread.join(timeout=11)
                (output / (part + '.log')).write_bytes(result.stdout)
                row = dict(part=part, commands=[hex(c) for c in commands],
                           returncode=result.returncode, errors=errors, status='FAIL')
                report['cases'].append(row)
                check_result(result, commands, errors, part)
                row['status'] = 'PASS'
        report['status'] = 'PASS'
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report['error'] = str(error)
    (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New evidence directory')
    parser.add_argument('--qemu', type=Path)
    parser.add_argument('--sysroot', type=Path)
    args = parser.parse_args()
    # Inherit suppressed Windows loader dialogs so a missing DLL is a bounded failure.
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x8003)
    report = smoke(**vars(args))
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
