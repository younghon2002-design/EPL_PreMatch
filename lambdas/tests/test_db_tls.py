"""DB 접속 TLS(DB_SSLMODE)와 시간 제한. TLS를 켠 PostgreSQL 16 컨테이너는 이 파일에서만 띄운다(다른 DB 테스트의 `pg`는 평문).

인증서는 cryptography로 tmp에 만들고, 컨테이너를 띄운 뒤 파일을 복사해 ssl을 켠다(Windows bind mount는 키 파일 권한을
postgres가 거절하므로 mount하지 않는다). 개인키는 tmp에만 있고 커밋되지 않는다.
"""

import io
import ipaddress
import socket
import ssl
import tarfile
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pg8000.native
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from common import config, db
from common.config import ConfigError, DbSettings

CERT_DIR = "/var/lib/postgresql"


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _key():
    return ec.generate_private_key(ec.SECP256R1())


def make_ca(cn):
    key = _key()
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(_name(cn)).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=2))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False),
                           critical=True)
            # Python 3.13은 엄격한 X.509 검사(VERIFY_X509_STRICT)로 키 식별자를 요구한다
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def make_server_cert(ca_key, ca_cert, host):
    """host 하나만 SAN에 넣는다(IP면 IP SAN, 아니면 DNS SAN). 다른 이름으로 붙으면 호스트 이름 확인이 실패한다."""
    key = _key()
    now = datetime.now(timezone.utc)
    try:
        san = x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        san = x509.DNSName(host)
    cert = (x509.CertificateBuilder().subject_name(_name(host)).issuer_name(ca_cert.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([san]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    return key, cert


def pem_cert(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def pem_key(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                             serialization.NoEncryption())


def tar_of(files):
    """{이름: 바이트} → postgres(uid 999) 소유, 0600 tar (put_archive용)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.uid, info.gid = len(data), 0o600, 999, 999
            info.uname = info.gname = "postgres"
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def other_name_for(host):
    """host와 같은 곳(루프백)을 가리키지만 인증서 SAN에는 없는 이름."""
    return "localhost" if host == "127.0.0.1" else "127.0.0.1"


@pytest.fixture(scope="module")
def tls_pg(tmp_path_factory):
    from testcontainers.community.postgres import PostgresContainer

    tmp = tmp_path_factory.mktemp("tls")
    with PostgresContainer("postgres:16", username="test", password="test", dbname="epl") as container:
        host = container.get_container_host_ip()
        port = int(container.get_exposed_port(5432))
        ca_key, ca_cert = make_ca("EPL test CA")
        server_key, server_cert = make_server_cert(ca_key, ca_cert, host)
        container.get_wrapped_container().put_archive(
            CERT_DIR, tar_of({"server.crt": pem_cert(server_cert), "server.key": pem_key(server_key)}))
        admin = pg8000.native.Connection(user="test", password="test", host=host, port=port, database="epl",
                                         ssl_context=False)
        try:
            admin.run(f"ALTER SYSTEM SET ssl_cert_file = '{CERT_DIR}/server.crt'")
            admin.run(f"ALTER SYSTEM SET ssl_key_file = '{CERT_DIR}/server.key'")
            admin.run("ALTER SYSTEM SET ssl = on")
            admin.run("SELECT pg_reload_conf()")
        finally:
            admin.close()
        ca_file = tmp / "ca.pem"
        ca_file.write_bytes(pem_cert(ca_cert))
        _, other_ca = make_ca("Someone else's CA")
        other_ca_file = tmp / "other-ca.pem"
        other_ca_file.write_bytes(pem_cert(other_ca))
        settings = DbSettings(host, port, "epl", "test", "test", sslmode=config.SSLMODE_VERIFY_FULL,
                              sslrootcert=str(ca_file))
        _wait_for_tls(settings)
        yield {"settings": settings, "other_ca": str(other_ca_file)}


def _wait_for_tls(settings, seconds=15):
    """pg_reload_conf는 신호만 보내므로 새 접속이 TLS를 받을 때까지 기다린다."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            db.connect(settings).close()
            return
        except pg8000.native.InterfaceError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.3)


def ssl_row(con):
    return con.run("SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()")[0]


def plain_settings(pg, **changes):
    s = DbSettings(pg["host"], pg["port"], pg["database"], pg["user"], pg["password"])
    return replace(s, **changes)


# TLS

def test_verify_full_with_the_right_ca_connects_over_tls(tls_pg):
    con = db.connect(tls_pg["settings"])
    try:
        on, version = ssl_row(con)
    finally:
        con.close()
    assert on is True and version in ("TLSv1.2", "TLSv1.3")


def test_verify_full_rejects_a_certificate_from_another_ca(tls_pg):
    with pytest.raises(ssl.SSLCertVerificationError):
        db.connect(replace(tls_pg["settings"], sslrootcert=tls_pg["other_ca"]))


def test_verify_full_rejects_a_certificate_for_another_host_name(tls_pg):
    s = tls_pg["settings"]
    with pytest.raises(ssl.SSLCertVerificationError, match="match|mismatch"):
        db.connect(replace(s, host=other_name_for(s.host)))


def test_verify_full_does_not_fall_back_to_plain_text(pg):
    with pytest.raises(pg8000.native.InterfaceError, match="Server refuses SSL"):
        db.connect(plain_settings(pg, sslmode=config.SSLMODE_VERIFY_FULL))


def test_disable_uses_plain_text_even_if_the_server_offers_tls(tls_pg):
    con = db.connect(replace(tls_pg["settings"], sslmode=config.SSLMODE_DISABLE, sslrootcert=None))
    try:
        assert ssl_row(con)[0] is False
    finally:
        con.close()


def test_disable_still_works_against_a_plain_server(pg):
    con = db.connect(plain_settings(pg))
    try:
        assert con.run("SELECT 1") == [[1]]
    finally:
        con.close()


def test_missing_ca_file_fails_before_opening_a_socket(tmp_path):
    def must_not_open(settings):
        pytest.fail("socket opened before the CA file was checked")

    s = DbSettings("db.example", 5432, "epl", "u", "p", sslmode=config.SSLMODE_VERIFY_FULL,
                   sslrootcert=str(tmp_path / "missing.pem"))
    with pytest.raises(ConfigError, match="DB_SSLROOTCERT"):
        db.connect(s, open_sock=must_not_open)


def test_verify_full_context_checks_certificate_host_name_and_tls_version():
    context = db.ssl_context(DbSettings("h", 1, "d", "u", "p", sslmode=config.SSLMODE_VERIFY_FULL))
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_disable_context_is_false_not_pg8000_default():
    # None이면 pg8000이 검증 없는 TLS를 몰래 시도한다
    assert db.ssl_context(DbSettings("h", 1, "d", "u", "p")) is False


# 시간 제한

def test_statement_timeout_is_enforced_by_the_server(pg):
    con = db.connect(plain_settings(pg, statement_timeout=1))
    try:
        with pytest.raises(pg8000.native.DatabaseError) as raised:
            con.run("SELECT pg_sleep(3)")
        assert raised.value.args[0]["C"] == "57014"  # query_canceled (statement timeout)
    finally:
        con.close()


def test_a_query_longer_than_the_connect_timeout_succeeds(pg):
    # 예전에는 timeout 하나(10초)가 모든 응답 대기에도 걸려 그보다 긴 SQL을 클라이언트가 끊었다
    con = db.connect(plain_settings(pg, connect_timeout=1, statement_timeout=10))
    try:
        assert con.run("SELECT pg_sleep(2), 1")[0][1] == 1
    finally:
        con.close()


class FakeSocket:

    def __init__(self):
        self.options, self.timeouts = [], []

    def setsockopt(self, *args):
        self.options.append(args)

    def settimeout(self, value):
        self.timeouts.append(value)


def test_tcp_connect_uses_the_connect_timeout_then_the_socket_waits_longer():
    calls, sock = [], FakeSocket()

    def create_connection(address, timeout):
        calls.append((address, timeout))
        return sock

    s = DbSettings("db.example", 6543, "epl", "u", "p", connect_timeout=7, statement_timeout=45)
    assert db.open_socket(s, create_connection) is sock
    assert calls == [(("db.example", 6543), 7)]
    assert sock.timeouts == [45 + db.SOCKET_MARGIN_SECONDS]
    assert (socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1) in sock.options


def test_connect_passes_statement_timeout_to_the_server(pg):
    con = db.connect(plain_settings(pg, statement_timeout=42))
    try:
        assert con.run("SHOW statement_timeout") == [["42s"]]
    finally:
        con.close()


def test_refused_tcp_connect_says_refused_not_timed_out():
    # 예전에는 거절도 'within 2s (DB_CONNECT_TIMEOUT_SECONDS)'라 시간 초과처럼 보였다
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]  # 닫으면 아무도 듣지 않는 포트
    # Windows는 거절을 알리기까지 2초쯤 걸려 접속 제한을 넉넉히 둔다
    with pytest.raises(pg8000.native.InterfaceError, match=r"refused \(DB_URL\)"):
        db.connect(DbSettings("127.0.0.1", port, "epl", "u", "p", connect_timeout=5))


@pytest.mark.parametrize(("error", "expected"), [
    (TimeoutError("timed out"), r"timed out after 7s per address \(DB_CONNECT_TIMEOUT_SECONDS\)"),
    (socket.gaierror(11001, "getaddrinfo failed"), r"Can't resolve DB host db\.example \(DB_URL\)"),
    (ConnectionRefusedError(10061, "refused"), r"refused \(DB_URL\)"),
    (OSError(10051, "network is unreachable"), r"Can't connect to db\.example:6543: OSError"),
])
def test_connect_error_message_matches_what_went_wrong(error, expected):
    def create_connection(address, timeout):
        raise error

    s = DbSettings("db.example", 6543, "epl", "u", "p", connect_timeout=7)
    with pytest.raises(pg8000.native.InterfaceError, match=expected):
        db.open_socket(s, create_connection)


def test_handshake_is_outside_the_connect_timeout_and_ends_at_the_socket_timeout():
    """TCP는 받지만 아무 답도 하지 않는 서버: 접속 제한(1초)이 아니라 소켓 대기(statement 1초 + 여유)에 끝난다."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    accepted = []
    threading.Thread(target=lambda: accepted.append(server.accept()), daemon=True).start()
    s = DbSettings("127.0.0.1", server.getsockname()[1], "epl", "u", "p", connect_timeout=1, statement_timeout=1)
    started = time.monotonic()
    try:
        with pytest.raises(Exception):
            db.connect(s)
        elapsed = time.monotonic() - started
    finally:
        for conn, _ in accepted:
            conn.close()
        server.close()
    expected = db.socket_timeout(s)
    assert expected - 1 <= elapsed < expected + 5
