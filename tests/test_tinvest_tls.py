"""Pinned Russian Trusted Root CA for tbank hosts only: fingerprint check, adapter scope, spoofed certificates."""
import datetime as dt
import os
import socket
import ssl
import threading

import pytest
import requests
from requests.adapters import HTTPAdapter

from strategies.broker import tinvest as T

x509 = pytest.importorskip("cryptography.x509")
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

HOST = "sandbox-invest-public-api.tbank.ru"


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca(cn="Fake Root CA"):
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(_name(cn)).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                         key_encipherment=False, data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def make_leaf(ca_key, ca_cert, host=HOST):
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(_name(host)).issuer_name(ca_cert.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    return key, cert


def pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def fingerprint(cert):
    return cert.fingerprint(hashes.SHA256()).hex().upper()


def serve_once(tmp_path, leaf_key, leaf_cert):
    """TLS server on 127.0.0.1 presenting `leaf_cert`; returns the port. Handles one handshake."""
    crt, key = tmp_path / "leaf.pem", tmp_path / "leaf.key"
    crt.write_text(pem(leaf_cert))
    key.write_bytes(leaf_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx.load_cert_chain(crt, key)
    srv = socket.create_server(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def run():
        conn, _ = srv.accept()
        try:
            with sctx.wrap_socket(conn, server_side=True):
                pass
        except (ssl.SSLError, OSError):
            pass
        finally:
            srv.close()
    threading.Thread(target=run, daemon=True).start()
    return port


def handshake(ctx, port):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        with ctx.wrap_socket(s, server_hostname=HOST):
            return True


# pin -----------------------------------------------------------------------------------------------------

def test_committed_root_matches_the_pinned_fingerprint():
    assert T.ROOT_CA_SHA256 == "D26D2D0231B7C39F92CC738512BA54103519E4405D68B5BD703E9788CA8ECF31"
    p = T.load_pinned_root()
    assert "BEGIN CERTIFICATE" in p
    assert os.path.basename(T.ROOT_CA_PATH) == "russian_trusted_root_ca.pem"


def test_substituted_root_file_is_refused(tmp_path):
    _, other = make_ca("Russian Trusted Root CA")           # same name, different key: a forged root
    f = tmp_path / "root.pem"
    f.write_text(pem(other))
    with pytest.raises(T.CertPinError, match="fingerprint mismatch"):
        T.load_pinned_root(str(f))
    with pytest.raises(T.CertPinError):
        T.tbank_context(str(f))
    f.write_text(open(T.ROOT_CA_PATH).read() + pem(other))   # extra certificate appended
    with pytest.raises(T.CertPinError, match="exactly one"):
        T.load_pinned_root(str(f))
    f.write_text("-----BEGIN CERTIFICATE-----\nnot base64\n-----END CERTIFICATE-----\n")
    with pytest.raises(T.CertPinError):
        T.load_pinned_root(str(f))
    with pytest.raises(T.CertPinError):
        T.load_pinned_root(str(tmp_path / "missing.pem"))


# scope ---------------------------------------------------------------------------------------------------

def test_only_the_sandbox_host_uses_the_bundle(monkeypatch):
    before = (os.environ.get("SSL_CERT_FILE"), ssl.get_default_verify_paths())
    c = T.Sandbox(token="t.fake")
    assert isinstance(c.session.get_adapter(f"https://{HOST}/rest/x"), T.TbankTLSAdapter)
    for other in ("https://iss.moex.com/iss/x.json", "https://example.com/", "https://pypi.org/",
                  "https://invest-public-api.tbank.ru/rest/"):                 # production host: not mounted either
        a = c.session.get_adapter(other)
        assert isinstance(a, HTTPAdapter) and not isinstance(a, T.TbankTLSAdapter)
    assert (os.environ.get("SSL_CERT_FILE"), ssl.get_default_verify_paths()) == before   # nothing global changed
    assert not isinstance(requests.Session().get_adapter(f"https://{HOST}/"), T.TbankTLSAdapter)


def test_adapter_refuses_other_hosts_and_disabled_verification():
    a = T.TbankTLSAdapter()
    req = requests.Request("POST", "https://example.com/x").prepare()
    with pytest.raises(T.TInvestError, match="refused for host example.com"):
        a.build_connection_pool_key_attributes(req, True)
    ok = requests.Request("POST", f"https://{HOST}/rest/x").prepare()
    with pytest.raises(T.TInvestError, match="verification must stay on"):
        a.build_connection_pool_key_attributes(ok, False)
    with pytest.raises(T.TInvestError):
        a.build_connection_pool_key_attributes(ok, "/some/other/bundle.pem")
    _, kw = a.build_connection_pool_key_attributes(ok, True)
    assert kw["ssl_context"] is a.ctx and kw["cert_reqs"] == "CERT_REQUIRED" and "ca_certs" not in kw
    assert a.ctx.verify_mode == ssl.CERT_REQUIRED and a.ctx.check_hostname
    assert T.is_tbank_host("tbank.ru") and not T.is_tbank_host("tbank.ru.evil.com") and not T.is_tbank_host("eviltbank.ru")


# spoofed certificates ------------------------------------------------------------------------------------

def test_server_cert_from_an_unknown_ca_is_rejected(tmp_path):
    ca_key, ca = make_ca("Russian Trusted Sub CA")             # an impostor CA with a plausible name
    port = serve_once(tmp_path, *make_leaf(ca_key, ca))
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(T.tbank_context(), port)


def test_control_the_same_mechanism_accepts_a_pinned_test_root(tmp_path):
    ca_key, ca = make_ca()
    f = tmp_path / "test_root.pem"
    f.write_text(pem(ca))
    port = serve_once(tmp_path, *make_leaf(ca_key, ca))
    assert handshake(T.tbank_context(str(f), fingerprint(ca)), port)     # proves the failure above is about trust


def test_wrong_hostname_is_rejected_even_with_a_trusted_root(tmp_path):
    ca_key, ca = make_ca()
    f = tmp_path / "test_root.pem"
    f.write_text(pem(ca))
    port = serve_once(tmp_path, *make_leaf(ca_key, ca, host="evil.example.com"))
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(T.tbank_context(str(f), fingerprint(ca)), port)


def _route_host_to_localhost(monkeypatch):
    real = socket.getaddrinfo

    def fake(host, *a, **k):
        return real("127.0.0.1" if host == HOST else host, *a, **k)
    monkeypatch.setattr(socket, "getaddrinfo", fake)


def test_requests_really_uses_the_adapter_context(tmp_path, monkeypatch):
    """End to end through requests + urllib3: a spoofed server fails with an SSL error, and the same server signed
    by a root the adapter trusts gets past TLS (the server then hangs up: a connection error, not an SSL one)."""
    _route_host_to_localhost(monkeypatch)
    ca_key, ca = make_ca("Russian Trusted Sub CA")
    port = serve_once(tmp_path, *make_leaf(ca_key, ca))
    s = requests.Session()
    s.mount(f"https://{HOST}", T.TbankTLSAdapter())                       # real pinned bundle: impostor CA
    with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
        s.get(f"https://{HOST}:{port}/", timeout=5)

    f = tmp_path / "test_root.pem"
    f.write_text(pem(ca))
    port = serve_once(tmp_path, *make_leaf(ca_key, ca))
    s2 = requests.Session()
    s2.mount(f"https://{HOST}", T.TbankTLSAdapter(T.tbank_context(str(f), fingerprint(ca))))
    with pytest.raises(requests.exceptions.ConnectionError) as e:
        s2.get(f"https://{HOST}:{port}/", timeout=5)
    assert not isinstance(e.value, requests.exceptions.SSLError)
