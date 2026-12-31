"""Context-rich JSON decoding and Pydantic validation for SET/TFEX API responses.

These helpers centralize the *decode -> validate* step shared by every service so that
malformed financial data fails **loudly** with the originating symbol/endpoint context
instead of surfacing as a bare, context-free ``ValidationError`` or ``AssertionError``.

Hardening guarantees:

- ``NaN`` / ``Infinity`` / ``-Infinity`` JSON literals are **rejected**. Python's default
  ``json.loads`` accepts them, which would let a non-finite price, P/E, or margin flow
  silently into a model -- the primary silent-corruption vector for a financial library.
- Decode and structural-validation failures are re-raised with the ``symbol``/``endpoint``
  context that produced them, so logs and tracebacks are actionable.
- Untrusted payloads always go through **full** Pydantic validation
  (``model_validate``); no ``model_construct`` / validation bypass is used.
"""

import json
import re
from collections.abc import Mapping
from typing import Any, Protocol, TypeVar

from loguru import logger
from pydantic import BaseModel, ValidationError

from settfex.exceptions import HTTPStatusError, ParseError, UnexpectedPageError

__all__ = [
    "BlockedError",
    "BlockedStatusError",
    "BotChallengeError",
    "ResponseParseError",
    "decode_json",
    "looks_like_block_page",
    "looks_like_bot_challenge",
    "looks_like_incapsula_page",
    "set_cookie_names",
    "validate_list_or_raise",
    "validate_or_raise",
]

ModelT = TypeVar("ModelT", bound=BaseModel)


class ResponseParseError(ParseError, ValueError):
    """Raised when an API response cannot be decoded or fails structural validation.

    **Both** a :class:`~settfex.exceptions.ParseError` and a :class:`ValueError`, deliberately.

    It began as a plain ``ValueError`` to match the service layer's documented
    ``Raises: ValueError`` contract. That was right about compatibility and wrong about reach: it
    is the exception a malformed or non-JSON response body actually produces — the single most
    common real failure — and as a bare ``ValueError`` it escaped ``except FetchError``, the
    handler every service documents. The library therefore had two unrelated "parse error" types,
    and the one that fires most often was outside the family. A fault-injection sweep put a number
    on it: 49 of 165 injected-fault cells raised something no documented handler catches.

    Adding :class:`~settfex.exceptions.ParseError` as a base is purely additive — nothing is
    removed from the MRO, so ``except ValueError`` keeps working exactly as before, and
    ``except FetchError`` / ``except ParseError`` now work too.
    """


class BlockedError(ResponseParseError, UnexpectedPageError):
    """The server's bot protection refused the request and answered with a block page.

    **Stop and back off. Do not retry** — every further request, and fast retries most of all,
    deepens the block. On 2026-09-20 a sweep drew one from ``market.sec.or.th`` that answered every
    request for about an hour.

    Until 0.25.0 a block page surfaced as ``ResponseParseError``: the right family and the wrong
    diagnosis, which invited exactly the retry that makes it worse. Worse still, the SEC download
    path accepted it as a *file* — the page carries no ``Content-Type`` — so ``download_all`` saved
    the block page under the filing's filename.

    **Why a ResponseParseError subclass:** every handler that caught a block page before 0.25.0
    (``except ResponseParseError``, ``except ParseError``, ``except FetchError``,
    ``except ValueError``) still catches it, and ``except BlockedError`` can now tell it apart.
    Because it is also a ``ValueError``, **catch ``BlockedError`` before ``ValueError``** if you
    treat ``ValueError`` as "bad input".

    **Also an** :class:`~settfex.exceptions.UnexpectedPageError` **(0.26.0)**, the base of every
    "page, not a document" answer — added as a SECOND base, after the 0.25.0 ones, so nothing that
    caught it before stops catching it. It therefore carries the same evidence as its siblings.

    Where it is raised: by the fetcher, for any **2xx** answer carrying the page (never retried);
    and by the SEC download path for the page under **any** status. A 403/452 that carries
    Incapsula's page is a :class:`BlockedStatusError` (2.1.0), which is also an
    ``HTTPStatusError``. Every other non-2xx on a JSON endpoint stays a plain ``HTTPStatusError``.

    Attributes:
        url: The URL that was refused.
        final_url: The URL that answered, after redirects.
        status_code: The HTTP status the block page arrived with (200 in every observation).
        content_type: The ``Content-Type`` header, or ``None`` — the observed page had none.
        headers: The response headers, without credential-bearing ones (``Set-Cookie``,
            ``Cookie``, ``Authorization``, ``Proxy-Authorization``).
        body: The block page itself (at most 8,192 bytes — the detector's cap), with its
            per-incident support ID screened. Kept so the next block observed in the wild yields a
            byte-exact fixture; it is never part of ``str(exc)``.
        body_truncated: Always ``False`` here: a page over the cap is never classified as a block.
        elapsed_seconds: How long the answering request took (the final attempt only).
        set_cookie_names: The NAMES of the cookies the answer set, in order (0.29.0). The values
            are credentials and are never kept. See
            :attr:`settfex.exceptions.UnexpectedPageError.set_cookie_names`.

    This class itself is raised for the BIG-IP ASM page observed on SEC (see
    :func:`looks_like_block_page`); the challenge pages of Akamai (SEC) and Incapsula (SET, TFEX,
    Settrade) raise its subclasses. (0.30.1 also raised it for ThaiBMA's "automated access is not
    permitted" page; the ThaiBMA service was removed in 1.0.0.)
    """

    def __init__(
        self,
        message: str,
        *,
        url: str | None = None,
        status_code: int | None = None,
        content_type: str | None = None,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        final_url: str | None = None,
        body_truncated: bool = False,
        elapsed_seconds: float | None = None,
        set_cookie_names: list[str] | None = None,
    ) -> None:
        # ParseError takes `url`; its cooperative super().__init__(message) then reaches
        # UnexpectedPageError, which sets empty evidence. The real evidence is set here, after.
        super().__init__(message, url=url)
        self.status_code = status_code
        self.content_type = content_type
        self.headers = dict(headers or {})
        self.body = body
        self.final_url = final_url
        self.body_truncated = body_truncated
        self.elapsed_seconds = elapsed_seconds
        self.set_cookie_names = list(set_cookie_names or [])


class BotChallengeError(BlockedError):
    """The server answered with a bot-management CHALLENGE page instead of the content (0.28.0).

    Since 2.1.0 also raised for Incapsula's page under a **2xx** status, on SET, TFEX and Settrade
    (see :func:`looks_like_incapsula_page`). The rest of this text is about the Akamai page.

    Observed on ``market.sec.or.th`` from 2026-11-11, after an SEC infrastructure change
    (Akamai's ``ak_bmsc`` cookie replaced F5's on the listing). The iDisc listing GET SOMETIMES
    answers a client that runs no JavaScript with **HTTP 200** ``text/html``: Akamai Bot
    Manager's interstitial. Browsers pass it, so it is not a maintenance page. It is a page whose
    ``<meta refresh>`` carries a ``bm-verify`` token and whose script POSTs that token, with a
    proof of work, to ``/_sec/verify?provider=interstitial``. Keeping its ``ak_bmsc`` cookie does
    not clear it (tested 2026-11-19); only the proof of work does. A
    browser solves it in about 5 s; settfex **never** does. It recognises the page and stops.
    It never follows the refresh, runs the script or sends the token.

    Until 0.28.0 the listing path surfaced it as ``FetchError("SEC search page returned no
    __VIEWSTATE token — the page structure may have changed, or the request was blocked.")``
    with ``status_code=None``, so a caller could not tell a challenge from a site redesign. A
    download with no ``Content-Type`` would have accepted it as the document.

    **A** :class:`BlockedError` **subclass**: every ``except BlockedError`` (stop and back off),
    ``except UnexpectedPageError``, ``except ParseError`` and ``except FetchError`` written
    before 0.28.0 catches it, and the batch operations that stop on a block page stop on this
    one too. Back off and try later. A challenge is a probabilistic bot check, and repeating
    the request at once only feeds it.

    Carries the same evidence as :class:`BlockedError`. In ``body``, the challenge's
    ``bm-verify`` token is screened (a session credential), and ``Set-Cookie`` (``ak_bmsc``) is
    already removed from ``headers``.
    """


class BlockedStatusError(BlockedError, HTTPStatusError):
    """Bot protection refused the request with a non-2xx status (2.1.0).

    Raised for an HTTP 403 or 452 whose body is Incapsula's page, which is how SET, TFEX and
    Settrade refuse a session. Observed on ``www.set.or.th`` on 2026-12-31: the homepage answered
    HTTP 200 with a 212-byte JavaScript challenge, then the API answered HTTP 403 with an 880-byte
    page. **Stop and back off.** settfex recognises the page and never solves it. Other sessions
    from the same machine worked in the same hour, so one refusal does not prove a lasting block.

    **Both** a :class:`BlockedError` and an :class:`~settfex.exceptions.HTTPStatusError`, because
    it is both, and so that it is additive. Until 2.1.0 the same answer was an ``HTTPStatusError``
    (TFEX, the lists) or a plain ``FetchError`` (the SET stock services), with ``status_code=403``
    and nothing to say that bot protection had answered. Every handler that caught either one still
    catches this, and ``status_code`` is unchanged. Two details differ:

    * It is also a ``ValueError``, like every :class:`BlockedError`: catch it before ``ValueError``
      if you treat that as "bad input".
    * ``symbol`` is ``None``, because the fetcher raises it and does not know the symbol. ``url``
      names the request.

    Carries the same evidence as :class:`BlockedError`, with Incapsula's per-incident values
    screened out of ``body``.
    """


#: A block page is small: the one observed was 242 bytes. The cap keeps the check off real
#: documents entirely — a multi-megabyte PDF is never scanned.
_MAX_BLOCK_PAGE_BYTES = 8192

# The two stable markers of F5 BIG-IP ASM's default block page, as observed on market.sec.or.th on
# 2026-09-20. Both are vendor boilerplate, not per-request content. Case-insensitive and
# whitespace-tolerant on purpose: the only capture normalised newlines to spaces, so the page's
# exact whitespace was never byte-verified. BOTH must match — either alone is ordinary prose.
_BLOCK_TITLE = re.compile(rb"<title>\s*request\s+rejected\s*</title>", re.IGNORECASE)
_BLOCK_SUPPORT_ID = re.compile(rb"your\s+support\s+id\s+is\s*:", re.IGNORECASE)
_SUPPORT_ID_VALUE = re.compile(rb"(your\s+support\s+id\s+is\s*:\s*)[0-9A-Za-z-]+", re.IGNORECASE)


# The two stable markers of Akamai Bot Manager's interstitial, as captured on market.sec.or.th
# (2026-11-11 onward): the `bm-verify` token parameter, and the `/_sec/verify` endpoint its script
# POSTs to. BOTH must match: either alone can be an ordinary link or a word in prose.
_CHALLENGE_TOKEN = re.compile(rb"bm-verify")
_CHALLENGE_VERIFY_PATH = re.compile(rb"/_sec/verify")
# The token appears as a query value (`bm-verify=<token>`) and as a JSON value
# (`"bm-verify": "<token>"`); both are a session credential, so both are screened.
# A token starts with an alphanumeric, so the page's own JS regex (`bm-verify=[^#]*`) stays as is.
_CHALLENGE_TOKEN_VALUE = re.compile(rb'(bm-verify(?:=|"\s*:\s*"))[A-Za-z0-9][^\'"&#\s]*')


# Incapsula (Imperva) serves its challenge and its refusal as a small HTML page that loads
# `/_Incapsula_Resource?…`; both pages seen on www.set.or.th on 2026-12-31 (212 and 880 bytes)
# carried it. The marker ALONE proves nothing: Incapsula can inject the same script into a genuine
# page. A full page is far larger than the cap, so the cap is part of the rule.
_INCAPSULA_RESOURCE = re.compile(rb"/_Incapsula_Resource\b")
# The resource's query string and the incident ID identify one request from one client.
_INCAPSULA_QUERY_VALUE = re.compile(rb"(/_Incapsula_Resource\?)[^\"'\s<>]+")
_INCAPSULA_INCIDENT = re.compile(rb"(incident\s+ID\s*:\s*)[0-9A-Za-z-]+", re.IGNORECASE)


def looks_like_block_page(content: bytes) -> bool:
    """Is this body the BIG-IP ASM block page? Needs both markers, and a small body."""
    if len(content) > _MAX_BLOCK_PAGE_BYTES:
        return False
    return bool(_BLOCK_TITLE.search(content)) and bool(_BLOCK_SUPPORT_ID.search(content))


def looks_like_bot_challenge(content: bytes) -> bool:
    """Is this body Akamai Bot Manager's interstitial? Needs both markers, and a small body.

    The page observed was ~2.4 KB, so the same cap as the block page keeps the check off real
    documents entirely.
    """
    if len(content) > _MAX_BLOCK_PAGE_BYTES:
        return False
    return bool(_CHALLENGE_TOKEN.search(content)) and bool(_CHALLENGE_VERIFY_PATH.search(content))


def looks_like_incapsula_page(content: bytes) -> bool:
    """Is this body Incapsula's challenge or refusal page, instead of the content (2.1.0)?

    Needs a small HTML body that loads ``/_Incapsula_Resource``. A genuine full page can load the
    same script, but it is far larger than the cap; a JSON answer never starts with ``<``.
    """
    if len(content) > _MAX_BLOCK_PAGE_BYTES:
        return False
    return content.lstrip().startswith(b"<") and bool(_INCAPSULA_RESOURCE.search(content))


def _screen_support_id(content: bytes) -> bytes:
    """Replace the per-incident support ID, which identifies one request from one client.

    Also screens an Akamai challenge's ``bm-verify`` token (0.28.0), a session credential, and the
    per-request query string and incident ID of an Incapsula page (2.1.0).
    """
    for pattern in (
        _SUPPORT_ID_VALUE,
        _CHALLENGE_TOKEN_VALUE,
        _INCAPSULA_QUERY_VALUE,
        _INCAPSULA_INCIDENT,
    ):
        content = pattern.sub(rb"\1<SCREENED>", content)
    return content


#: Response headers that can carry a credential or a session, and so never ride on an exception.
_CREDENTIAL_HEADERS = frozenset({"set-cookie", "cookie", "authorization", "proxy-authorization"})

#: A cookie name at the start of a ``Set-Cookie`` value, or after the ``", "`` that joins several
#: of them into one header (curl_cffi's ``dict(headers)`` does that). An ``Expires=Thu, 20 Nov``
#: date also contains ``", "``, but what follows it (``20 Nov``) is never a token followed by
#: ``=``, so it cannot be mistaken for a name.
_SET_COOKIE_NAME = re.compile(r"(?:^|,\s*)([!#$%&'*+\-.^_`|~0-9A-Za-z]+)=")


def set_cookie_names(headers: Mapping[str, str]) -> list[str]:
    """The names of the cookies a response set, in order and without repeats; never a value.

    Cookie names say which layer answered, and the values are credentials. The two are separated
    here so evidence can keep the first and never the second. Example: on SEC, F5 BIG-IP sets
    ``TS01…`` and Akamai sets ``ak_bmsc``. A downstream archive told the hosts' bot layers apart
    by exactly this, in 2026-11.
    """
    names: list[str] = []
    for key, value in headers.items():
        if key.lower() != "set-cookie":
            continue
        for name in _SET_COOKIE_NAME.findall(value):
            if name not in names:
                names.append(name)
    return names


class _AnsweredResponse(Protocol):
    """The parts of a fetched response the evidence is built from (``FetchResponse`` has them)."""

    status_code: int
    content: bytes
    headers: dict[str, str]
    url: str
    elapsed: float


def _page_evidence(response: _AnsweredResponse) -> dict[str, Any]:
    """The evidence every :class:`~settfex.exceptions.UnexpectedPageError` carries, built once.

    Bounded on purpose: the body is cut at the block-page detector's cap, so an exception never
    holds more than 8 KB of page, and the cut is the same one the detector applies.
    """
    content = response.content
    headers: Mapping[str, str] = response.headers
    return {
        "final_url": response.url,
        "status_code": response.status_code,
        "content_type": headers.get("Content-Type") or headers.get("content-type"),
        "headers": {k: v for k, v in headers.items() if k.lower() not in _CREDENTIAL_HEADERS},
        "body": _screen_support_id(content[:_MAX_BLOCK_PAGE_BYTES]),
        "body_truncated": len(content) > _MAX_BLOCK_PAGE_BYTES,
        "elapsed_seconds": response.elapsed,
        "set_cookie_names": set_cookie_names(headers),
    }


def _reject_nonfinite(token: str) -> float:
    """``json.loads`` ``parse_constant`` hook: reject NaN/Infinity rather than accept them."""
    raise ValueError(f"non-finite JSON constant {token!r} is not valid in financial data")


def decode_json(text: str, *, context: str) -> Any:
    """Decode a JSON response body, rejecting non-finite numbers, with error context.

    Args:
        text: Raw response body.
        context: Human-readable origin used in any raised error/log line, e.g.
            ``"CPALL (balance_sheet)"`` or the request URL.

    Returns:
        The decoded JSON value (``dict``, ``list``, or primitive).

    Raises:
        ResponseParseError: If the body is not valid JSON, or contains a
            ``NaN``/``Infinity``/``-Infinity`` literal.
    """
    try:
        # parse_constant fires only for NaN/Infinity/-Infinity tokens, so it adds no
        # measurable overhead on well-formed numeric payloads.
        return json.loads(text, parse_constant=_reject_nonfinite)
    except ValueError as exc:  # JSONDecodeError and the parse_constant guard are ValueErrors
        logger.error(f"Failed to decode JSON response for {context}: {exc}")
        logger.debug(f"Undecodable response body for {context} (first 500 chars): {text[:500]}")
        raise ResponseParseError(f"Failed to decode JSON response for {context}: {exc}") from exc


def validate_or_raise(model_cls: type[ModelT], data: Any, *, context: str) -> ModelT:
    """Validate ``data`` into ``model_cls``, logging symbol/endpoint context on failure.

    The ``pydantic.ValidationError`` is wrapped in a :class:`ResponseParseError` (which is a
    ``ParseError``, a ``FetchError`` and a ``ValueError``) and chained as ``__cause__``, so a
    malformed response is catchable with the same ``except FetchError`` every service documents.
    Until 0.24.0 it was re-raised unchanged, which kept ``except ValidationError`` working but put
    the library's most common real failure outside the documented handler.

    Args:
        model_cls: Target Pydantic model.
        data: Decoded payload to validate.
        context: Human-readable origin (symbol/endpoint) for the log line.

    Returns:
        A validated ``model_cls`` instance.

    Raises:
        ResponseParseError: If ``data`` does not satisfy the model. It is both a
            :class:`~settfex.exceptions.ParseError` and a :class:`ValueError`, and it chains the
            original ``pydantic.ValidationError`` as ``__cause__``.
    """
    try:
        return model_cls.model_validate(data)
    except ValidationError as exc:
        # Wrapped rather than re-raised. A response that arrives intact and does not match the
        # model is a PARSE failure, and callers are told to handle those with `except FetchError`
        # -- a bare pydantic ValidationError escapes that, and says "validation failed" for what is
        # usually a 200 carrying an error page. The original is chained, so the field-level detail
        # is one `__cause__` away and `except ValidationError` on the cause still works.
        #
        # This is RESPONSE validation only. User input keeps its own contract: InvalidSymbolError /
        # InvalidDateError / InvalidLanguageError, and a user-built FetcherConfig still raises
        # pydantic's ValidationError, because none of those pass through here.
        message = f"Validation failed for {context} ({model_cls.__name__})"
        logger.error(message)
        raise ResponseParseError(f"{message}: {exc}") from exc


def validate_list_or_raise(model_cls: type[ModelT], data: Any, *, context: str) -> list[ModelT]:
    """Validate a JSON array into a list of ``model_cls`` instances, with per-item context.

    Args:
        model_cls: Target Pydantic model for each element.
        data: Decoded payload expected to be a ``list``.
        context: Human-readable origin (symbol/endpoint) for any log line.

    Returns:
        A list of validated ``model_cls`` instances (empty if ``data`` is an empty list).

    Raises:
        ResponseParseError: If ``data`` is not a list.
        ResponseParseError: If ``data`` is not an array, or any element fails validation
            (logged with its index; the pydantic error is chained as ``__cause__``).
    """
    if not isinstance(data, list):
        raise ResponseParseError(f"Expected a JSON array for {context}, got {type(data).__name__}")
    validated: list[ModelT] = []
    for index, item in enumerate(data):
        try:
            validated.append(model_cls.model_validate(item))
        except ValidationError as exc:
            # Same reasoning as validate_or_raise: a response that does not match the model is a
            # parse failure, and belongs in the family callers are told to catch.
            message = (
                f"Validation failed for {context} ({model_cls.__name__}) at item index {index}"
            )
            logger.error(message)
            raise ResponseParseError(f"{message}: {exc}") from exc
    return validated
