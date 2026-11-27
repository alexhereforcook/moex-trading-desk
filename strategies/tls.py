"""TLS for Russian hosts that chain to the Russian Trusted Root CA (Ministry of Digital Development), which certifi
does not contain: T-Bank (*.tbank.ru) and, since 2026-11-23, MOEX (*.moex.com, ISS).

The root is pinned by its SHA-256 (checked every time it is loaded) and trusted only for those hosts, in addition
to certifi; verification and hostname checks stay on. Nothing is added to the system store or SSL_CERT_FILE.
Fingerprint D26D2D02...8ECF31 matched on 2026-11-15 against the Gosuslugi download, the root sent by the T-Bank
sandbox and Sber's published value; on 2026-11-25 iss.moex.com sends the same root (and the same Sub CA), and the
chain *.moex.com <- Russian Trusted Sub CA <- this root verifies with openssl against the pinned file alone.
"""
import hashlib
import os
import ssl
import urllib.request
from urllib.parse import urlparse

import certifi

ROOT_CA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "broker", "certs", "russian_trusted_root_ca.pem")
ROOT_CA_SHA256 = "D26D2D0231B7C39F92CC738512BA54103519E4405D68B5BD703E9788CA8ECF31"   # Russian Trusted Root CA
PINNED_SUFFIXES = (".tbank.ru", ".moex.com")


class CertPinError(RuntimeError):
    pass


def load_pinned_root(path=ROOT_CA_PATH, sha256=ROOT_CA_SHA256):
    """PEM text of the pinned root CA; raises CertPinError unless the file holds exactly one certificate whose
    DER SHA-256 equals `sha256`."""
    try:
        pem = open(path, encoding="ascii").read()
    except (OSError, UnicodeDecodeError) as e:
        raise CertPinError(f"pinned root CA unreadable: {os.path.basename(path)}: {e}") from None
    if pem.count("-----BEGIN CERTIFICATE-----") != 1:
        raise CertPinError(f"{os.path.basename(path)} must hold exactly one certificate")
    try:
        der = ssl.PEM_cert_to_DER_cert(pem.strip())
    except ValueError as e:
        raise CertPinError(f"{os.path.basename(path)} is not a PEM certificate: {e}") from None
    got = hashlib.sha256(der).hexdigest().upper()
    if got != sha256.replace(":", "").upper():
        raise CertPinError(f"pinned root CA fingerprint mismatch: {got} != {sha256}. Refusing to trust it")
    return pem


def pinned_context(path=ROOT_CA_PATH, sha256=ROOT_CA_SHA256):
    """SSL context trusting certifi's bundle plus the pinned root; hostname check and verification on."""
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cadata=load_pinned_root(path, sha256))
    ctx.check_hostname, ctx.verify_mode = True, ssl.CERT_REQUIRED
    return ctx


def is_pinned_host(host):
    """Hosts that get the pinned root: *.tbank.ru, *.moex.com and the bare domains."""
    host = (host or "").lower()
    return any(host == s[1:] or host.endswith(s) for s in PINNED_SUFFIXES)


def context_for(url):
    """Pinned context for the Russian hosts above, certifi only for everything else. Never an unverified context."""
    host = urlparse(url).hostname
    return pinned_context() if is_pinned_host(host) else ssl.create_default_context(cafile=certifi.where())


def urlopen(url, timeout=30):
    """urllib.request.urlopen with the right verified context for the host (ISS goes through here)."""
    return urllib.request.urlopen(url, timeout=timeout, context=context_for(url))
