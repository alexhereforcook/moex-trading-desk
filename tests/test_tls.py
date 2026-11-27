"""One pinned Russian Trusted Root CA for *.tbank.ru and *.moex.com (ISS since 2026-11-23); certifi for the rest."""
import os
import re
import ssl

import pytest

from strategies import tls
from strategies.broker import tinvest as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_pinned_hosts():
    for h in ("iss.moex.com", "moex.com", "www.moex.com", "sandbox-invest-public-api.tbank.ru", "tbank.ru"):
        assert tls.is_pinned_host(h), h
    for h in ("moex.com.evil.org", "evilmoex.com", "api.example.org", "github.com", "mail.example.ru", None):
        assert not tls.is_pinned_host(h), h


def test_context_for_iss_has_the_pinned_root_and_others_do_not():
    pinned_der = ssl.PEM_cert_to_DER_cert(tls.load_pinned_root().strip())
    iss = tls.context_for("https://iss.moex.com/iss/index.json")
    other = tls.context_for("https://pypi.org/simple/")
    for ctx in (iss, other):
        assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname       # never an unverified context
    assert pinned_der in iss.get_ca_certs(binary_form=True)
    assert pinned_der not in other.get_ca_certs(binary_form=True)


def test_one_root_for_broker_and_iss():
    assert T.ROOT_CA_PATH == tls.ROOT_CA_PATH and T.ROOT_CA_SHA256 == tls.ROOT_CA_SHA256
    assert tls.ROOT_CA_SHA256 == "D26D2D0231B7C39F92CC738512BA54103519E4405D68B5BD703E9788CA8ECF31"


def test_forged_root_refused_for_iss_too(tmp_path):
    bad = tmp_path / "root.pem"
    bad.write_text(open(tls.ROOT_CA_PATH).read().replace("A", "B", 1))
    with pytest.raises(tls.CertPinError):
        tls.pinned_context(str(bad))


def test_iss_callers_use_the_pinned_opener():
    """Every module that talks to ISS goes through strategies.tls (no bare urllib urlopen, no verify=False)."""
    files = ["strategies/data/iss.py", "engines/volatility/fetch_moex.py", "engines/volatility/screener.py",
             "engines/volatility/paper_trade/track.py"]
    for f in files:
        src = open(os.path.join(ROOT, f)).read()
        assert "urllib.request.urlopen(" not in src, f
        assert "tls.urlopen(" in src or "tls_urlopen(" in src, f
    for dirpath, _, names in os.walk(ROOT):
        if any(p in dirpath for p in (".venv", "/data", ".git", "__pycache__")):
            continue
        for n in names:
            if n.endswith(".py") and n != "test_tls.py":
                src = open(os.path.join(dirpath, n), encoding="utf-8", errors="ignore").read()
                assert not re.search(r"verify\s*=\s*False", src), n
                assert "CERT_NONE" not in src or n == "tls.py", n
