"""
Make a VAPID key pair for browser push (desktop security alerts).

    python scripts/generate_vapid_keys.py

Add the three printed lines to the project's .env (repository root) and restart the backend. Keep the
same keys afterwards: browsers subscribe against the public key, so changing it
silently stops every existing subscription until each admin opens the app again.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def main():
    key = ec.generate_private_key(ec.SECP256R1())
    private_raw = key.private_numbers().private_value.to_bytes(32, 'big')
    public_raw = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    print(f'VAPID_PUBLIC_KEY={b64url(public_raw)}')
    print(f'VAPID_PRIVATE_KEY={b64url(private_raw)}')
    print('VAPID_SUBJECT=https://accesshub.sparquer.ai')


if __name__ == '__main__':
    main()
