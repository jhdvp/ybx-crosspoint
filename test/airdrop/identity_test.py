"""Decode the actual compiled discovery/Ask bytes for both supported boards."""
from pathlib import Path
import importlib.util
import os
import plistlib
import re
import shlex
import struct
import subprocess
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('generate_airdrop_identity', ROOT / 'scripts/generate_airdrop_identity.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
with tempfile.TemporaryDirectory(prefix='airdrop-identity-') as directory:
    root = Path(directory)
    header = root / 'vendor/esp32drop/src/airdrop/core/ad_identity.h'
    header.parent.mkdir(parents=True)
    header.write_text(generator.generate_identity())
    source = root / 'identity.c'
    source.write_text('''
#include <stdio.h>
#include "vendor/esp32drop/src/airdrop/core/ad_identity.h"
int main(void) {
  unsigned char sizes[] = {sizeof(AD_DISC_BODY) >> 8, sizeof(AD_DISC_BODY) & 255,
                           sizeof(AD_ASK_BODY) >> 8, sizeof(AD_ASK_BODY) & 255};
  fwrite(sizes, 1, 4, stdout);
  fwrite(AD_DISC_BODY, 1, sizeof(AD_DISC_BODY), stdout);
  fwrite(AD_ASK_BODY, 1, sizeof(AD_ASK_BODY), stdout);
}
''')
    for classic, name in [(0, 'CrossPoint X4 Pro'), (1, 'CrossPoint X4C')]:
        exe = root / f'identity-{classic}'
        subprocess.run(shlex.split(os.environ.get('CC', 'cc')) + ['-I' + str(root), f'-DFREEINK_DEVICE_X4CLASSIC={classic}', str(source), '-o', str(exe)], check=True)
        data = subprocess.check_output([str(exe)])
        disc_len, ask_len = struct.unpack('!HH', data[:4])
        assert len(data) == 4 + disc_len + ask_len
        expected = {'ReceiverComputerName': name, 'ReceiverModelName': 'M5Stack'}
        assert plistlib.loads(data[4 + disc_len:]) == expected
        expected['ReceiverMediaCapabilities'] = b'{"Version":1}'
        assert plistlib.loads(data[4:4 + disc_len]) == expected


def der_array(header, name):
    body = re.search(rf'{name}\[\] = \{{(.*?)\}};', header, re.S).group(1)
    return bytes(int(value, 16) for value in re.findall(r'0x([0-9a-f]{2})', body))


cert_header = generator.generate_cert()
cert = x509.load_der_x509_certificate(der_array(cert_header, 'AIRDROP_CRT_EC_DER'))
key = serialization.load_der_private_key(der_array(cert_header, 'AIRDROP_KEY_EC_DER'), password=None)
assert cert.public_key().public_numbers() == key.public_key().public_numbers()
assert cert.subject == cert.issuer
assert not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
print('Generated identity: both board names, plist types and fields passed; preview TLS keypair is valid and non-CA')
