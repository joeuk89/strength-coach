"""Which arguments of an HTTP client's command line the client can read as a URL.

An option that is not listed here is taken to have no value, so the word after it still counts as
a URL.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class _ValueOptions:
    """The options of one client whose value is not a URL that it requests."""

    letters: str
    names: frozenset[str]

    def take_next(self, word: str) -> bool:
        """True when `word` is such an option and the next word is its value."""
        if word.startswith("--"):
            return word[2:] in self.names
        # The first letter that takes a value takes the rest of the word: `-ofile` is complete.
        return bool(re.fullmatch(rf"-(?:[#:]|[^\W_{self.letters}])*[{self.letters}]", word))


def _value_options(letters: str, names: str) -> _ValueOptions:
    return _ValueOptions(letters, frozenset(names.split()))


CURL = _value_options(
    "AbcCdDeEFHKmoPQrtTuUwxXyYz",
    """
    abstract-unix-socket alt-svc aws-sigv4 cacert capath cert cert-type ciphers config
    connect-timeout connect-to continue-at cookie cookie-jar create-file-mode crlfile curves
    data data-ascii data-binary data-raw data-urlencode delegation dns-interface dns-ipv4-addr
    dns-ipv6-addr dns-servers doh-url dump-header egd-file engine etag-compare etag-save
    expect100-timeout form form-string ftp-account ftp-alternative-to-user ftp-method ftp-port
    ftp-ssl-ccc-mode happy-eyeballs-timeout-ms haproxy-clientip header hostpubmd5
    hostpubsha256 hsts interface ipfs-gateway json keepalive-time key key-type krb libcurl
    limit-rate local-port login-options mail-auth mail-from mail-rcpt max-filesize max-redirs
    max-time netrc-file noproxy oauth2-bearer output output-dir parallel-max pass pinnedpubkey
    preproxy proto proto-default proto-redir proxy proxy-cacert proxy-capath proxy-cert
    proxy-cert-type proxy-ciphers proxy-crlfile proxy-header proxy-key proxy-key-type
    proxy-pass proxy-pinnedpubkey proxy-service-name proxy-tls13-ciphers proxy-tlsauthtype
    proxy-tlspassword proxy-tlsuser proxy-user proxy1.0 pubkey quote random-file range rate
    referer request request-target resolve retry retry-delay retry-max-time sasl-authzid
    service-name socks4 socks4a socks5 socks5-gssapi-service socks5-hostname speed-limit
    speed-time stderr telnet-option tftp-blksize time-cond tls-max tls13-ciphers tlsauthtype
    tlspassword tlsuser trace trace-ascii trace-config unix-socket upload-file url-query user
    user-agent variable write-out
    """,
)
# `-i` and `-B` are left out because wget reads a URL from each.
WGET = _value_options(
    "aADeIloOPQRtTUwX",
    """
    accept accept-regex append-output bind-address body-data body-file ca-certificate
    ca-directory certificate certificate-type ciphers compression config connect-timeout
    crl-file cut-dirs default-page directory-prefix dns-timeout domains egd-file
    exclude-directories exclude-domains execute follow-tags ftp-password ftp-user header
    hsts-file http-password http-user ignore-tags include-directories level limit-rate
    load-cookies local-encoding max-redirect method output-document output-file password
    pinnedpubkey post-data post-file prefer-family private-key private-key-type progress
    proxy-password proxy-user quota read-timeout referer regex-type reject reject-regex
    rejected-log remote-encoding report-speed restrict-file-names save-cookies secure-protocol
    start-pos timeout tries use-askpass user user-agent wait waitretry warc-dedup warc-file
    warc-header warc-max-size warc-tempdir
    """,
)
HTTPIE = _value_options(
    "aAopPs",
    """
    auth auth-type bearer boundary cert cert-key cert-key-pass ciphers default-scheme
    format-options history-print http-version interface max-headers max-redirects output pretty
    print proxy raw resolve response-charset response-mime session session-read-only ssl style
    timeout verify
    """,
)
HTTP_CLIENTS = {
    "curl": CURL,
    "wget": WGET,
    "http": HTTPIE,
    "https": HTTPIE,
    "xh": HTTPIE,
    "xhs": HTTPIE,
}


def url_arguments(program: str, arguments: Sequence[str]) -> Iterator[str]:
    options = HTTP_CLIENTS.get(program)
    if options is None:
        return
    is_value = False
    for word in arguments:
        if is_value:
            is_value = False
        elif options.take_next(word):
            is_value = True
        else:
            yield word.removeprefix("--url=")
