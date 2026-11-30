"""SEC document download service — fetch the raw document bytes and (optionally) save to disk.

Downloads are plain GETs that return the original file package (e.g. a zip containing
``FINANCIAL_STATEMENTS.XLSX``). The SEC host answers a dead link with an HTML "file not found"
page under **HTTP 200**, so every download is validated (content-type / soft-404 marker) and a
clear :class:`FetchError` is raised instead of returning a garbage payload.

**SET's copy (0.29.0).** SET's ``weblink.set.or.th`` serves the same files at the same path as
``Download?FILEID=<path>`` for the verified prefixes in
:data:`~settfex.services.sec.constants.SET_WEBLINK_FILEID_PREFIXES`. When SEC's answer fails, the
download fetches SET's copy once instead, and says so on the result (``source``,
``fallback_reason``). ``set_fallback=False`` turns this off.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal, overload
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from settfex.exceptions import (
    FetchError,
    OffHostRedirectError,
    ParseError,
    SoftNotFoundError,
    UnexpectedPageError,
)
from settfex.services.sec.constants import (
    SEC_BASE_URL,
    SEC_DOWNLOAD_ENDPOINT,
    SEC_FILE_NOT_FOUND_MARKER,
    SEC_REFERER,
    SET_WEBLINK_BASE_URL,
    SET_WEBLINK_FILEID_PREFIXES,
    SET_WEBLINK_REFERER,
    SOFT_404_MARKERS,
    SOFT_404_WINDOW_BYTES,
)
from settfex.services.sec.financial_report import SecDocument
from settfex.services.sec.utils import _CAPITAL_HOST, build_sec_headers
from settfex.utils.data_fetcher import AsyncDataFetcher, FetcherConfig, FetchResponse
from settfex.utils.parsing import (
    BlockedError,
    BotChallengeError,
    _page_evidence,
    looks_like_block_page,
    looks_like_bot_challenge,
)


class DownloadedFile(BaseModel):
    """A downloaded SEC document: filename + raw bytes, with optional source metadata.

    ``size`` is always the real byte count. When a bulk download saves to disk without keeping
    bytes (see ``download_all(keep_bytes=...)``), ``content`` is emptied to save memory and
    ``path`` records where the file was written.
    """

    filename: str = Field(description="Filename (from Content-Disposition, or a sensible fallback)")
    content: bytes = Field(description="Raw file bytes (empty if dropped after saving to disk)")
    content_type: str = Field(default="", description="Response Content-Type header")
    size: int = Field(description="Number of bytes downloaded (real size, even if content dropped)")
    file_url: str = Field(description="URL the bytes were fetched from")
    path: Path | None = Field(default=None, description="On-disk path, if the file was saved")
    document: SecDocument | None = Field(
        default=None, description="The source SecDocument, when downloaded from a listing"
    )
    elapsed_seconds: float | None = Field(
        default=None,
        description=(
            "How long the answering request took, as the fetcher measured it (the final request "
            "only). A slow success is worth seeing: the same host has served false 'not found' "
            "pages at ~38 s against a usual ~3 s."
        ),
    )
    source: Literal["sec", "set_weblink"] = Field(
        default="sec",
        description=(
            "Which host served the bytes (0.29.0). 'set_weblink' means SEC's answer failed and "
            "SET's copy at the same path was downloaded instead; `file_url` is then the SET URL "
            "and `fallback_reason` says what SEC answered."
        ),
    )
    fallback_reason: str | None = Field(
        default=None,
        description=(
            "Why SET's copy was used: SEC's error, as '<ErrorType>: <message>' (0.29.0). None "
            "when SEC served the file."
        ),
    )
    requested_url: str | None = Field(
        default=None,
        description=(
            "The SEC URL the download was asked for (0.29.0). It differs from `file_url` when SET "
            "served the file, or when an old-format indirection was resolved."
        ),
    )

    model_config = ConfigDict(arbitrary_types_allowed=True)

    def save(self, dest: str | Path) -> Path:
        """
        Write the bytes to disk. If ``dest`` is a directory (existing or trailing-slash), the
        file is written as ``dest/<filename>``; otherwise ``dest`` is treated as the full path.
        Parent directories are created. Records and returns the path written.
        """
        path = Path(dest)
        if path.is_dir() or str(dest).endswith(("/", "\\")):
            # Re-checked here, not only where the name is parsed: a caller can build a
            # DownloadedFile (or load a dumped one) with any filename (1.0.1).
            path = path / _safe_filename(self.filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.content)
        self.path = path
        logger.info(f"Saved {self.size} bytes -> {path}")
        return path


class FailedDownload(BaseModel):
    """One target that could not be downloaded, and why.

    A failed item used to leave the batch as ``None`` and be filtered out, so a partial batch was
    shaped exactly like a complete one and "I downloaded the filings" and "I downloaded some of the
    filings" had the same return value. The reason survives here instead of only in a log line.
    """

    target: str = Field(description="The resolved download URL (or the raw target string)")
    document: SecDocument | None = Field(
        default=None, description="The source SecDocument, when the target was one"
    )
    error: str = Field(description="The exception message")
    error_type: str = Field(
        description=(
            "The exception class name, e.g. 'FetchError'. Since 0.26.0 it names the kind of "
            "answer too: 'BlockedError', 'SoftNotFoundError' or 'UnexpectedPageError'."
        )
    )
    status_code: int | None = Field(
        default=None, description="The HTTP status of the answer, when there was one"
    )


class DownloadResult(BaseModel):
    """The files a bulk download produced, **plus the ones it could not**.

    Until 0.24.0 this was a ``list[DownloadedFile]`` subclass with ``failed`` / ``requested`` as
    instance attributes, which made the failure report a **side channel**: every operation that
    builds a *new* list — slicing, ``sorted()``, ``list()``, ``+``, a comprehension — returned a
    plain list without them, and nothing warned (issue #134)::

        for f in sorted(result, key=lambda f: f.size):   # .failed was gone from here
            ...

    So a partial batch was shaped exactly like a complete one the moment anyone touched it, which
    is the failure #128 had just finished closing. As a Pydantic model the report is a **field**:
    it survives ``model_dump()``, JSON and anything downstream, and ``is_complete`` is a computed
    field so the one-line check survives serialization too.

    Ordinary use is unchanged::

        files = await sec.download_all(docs)
        len(files), bool(files), files[0], [f.filename for f in files]   # all as before
        if not files.is_complete:
            print([f.target for f in files.failed])

    Same shape, and the same reasoning, as
    :class:`~settfex.services.sec.financial_report.SecDocumentList`.

    .. warning::
       **``isinstance(files, list)`` is now ``False``**, and that one fails *silently* — it takes
       the other branch rather than raising. Use ``files.files`` where a real list is required.
       Slicing returns a ``DownloadResult`` carrying the failure report of the whole batch, not of
       the slice; ``sorted()`` and ``list()`` still yield plain lists, because iteration is kept.
    """

    files: list[DownloadedFile] = Field(
        default_factory=list, description="The files that downloaded successfully"
    )
    failed: list[FailedDownload] = Field(
        default_factory=list,
        description="Every target that raised, with its reason. Empty on a complete batch",
    )
    requested: int = Field(
        default=0, description="How many unique files were attempted (duplicates already collapsed)"
    )

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True)

    @model_validator(mode="before")
    @classmethod
    def _default_requested(cls, data: Any) -> Any:
        """Default ``requested`` to what was attempted, as the old ``__init__`` did.

        Kept so the field stays a plain ``int`` in the schema rather than becoming nullable: a
        caller reading ``requested`` should never have to handle ``None``.
        """
        if isinstance(data, dict) and data.get("requested") is None:
            data = {
                **data,
                "requested": len(data.get("files") or ()) + len(data.get("failed") or ()),
            }
        return data

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_complete(self) -> bool:
        """True when every attempted download succeeded.

        A computed field, not a plain property, so it survives ``model_dump()`` — the check a
        consumer most wants is the one most likely to cross a serialization boundary.
        """
        return not self.failed

    def __iter__(self) -> Iterator[DownloadedFile]:  # type: ignore[override]
        return iter(self.files)

    def __len__(self) -> int:
        return len(self.files)

    def __contains__(self, item: object) -> bool:
        return item in self.files

    @overload
    def __getitem__(self, index: int) -> DownloadedFile: ...

    @overload
    def __getitem__(self, index: slice) -> DownloadResult: ...

    def __getitem__(self, index: int | slice) -> DownloadedFile | DownloadResult:
        """Integer indexing yields a file; slicing yields a **model**, never a bare list.

        Overloaded for the same reason as ``SecDocumentList.__getitem__``: without it every
        ``files[0].filename`` is a ``union-attr`` error for any consumer running mypy strict.
        """
        if isinstance(index, slice):
            return DownloadResult(
                files=self.files[index], failed=list(self.failed), requested=self.requested
            )
        return self.files[index]

    def __repr__(self) -> str:
        """A partial batch must not print like a complete one."""
        parts = [f"{len(self.files)}/{self.requested} file(s)"]
        if self.failed:
            shown = ", ".join(f.target for f in self.failed[:3])
            parts.append(f"{len(self.failed)} FAILED: {shown}")
            if len(self.failed) > 3:
                parts.append(f"and {len(self.failed) - 3} more")
        return f"<DownloadResult {' | '.join(parts)}>"


# Control characters, and ``:`` (a Windows drive or stream separator), never reach a filename.
_UNSAFE_FILENAME_CHARS = re.compile(r"[\x00-\x1f\x7f:]")
_DEFAULT_FILENAME = "sec_download"


def _safe_filename(name: str, fallback: str = _DEFAULT_FILENAME) -> str:
    """One harmless path component from an untrusted name, or ``fallback`` (1.0.1).

    A filename comes from the server (``Content-Disposition``) or from a URL, and either can be
    hostile: ``../../.bashrc``, ``..%2F..%2Fx`` once decoded, or an absolute ``/home/u/.x``, which
    ``Path(dest) / name`` would honour by discarding ``dest`` entirely. Only the last segment after
    either separator survives, control characters and ``:`` become ``_``, and ``""``/``.``/``..``
    give the fallback. Thai and other non-ASCII names pass unchanged.
    """
    base = re.split(r"[\\/]", name)[-1]
    base = _UNSAFE_FILENAME_CHARS.sub("_", base).strip()
    if base in ("", ".", ".."):
        return fallback
    return base


def _filename_from_disposition(disposition: str, fallback: str) -> str:
    """Extract a filename from a Content-Disposition header (handles both SEC variants).

    The result is always a single path component (:func:`_safe_filename`): the header is the
    server's word, and the server may be any host a caller passed as a URL.
    """
    if disposition:
        match = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", disposition, re.IGNORECASE)
        if match:
            return _safe_filename(unquote(match.group(1).strip().strip('"')), fallback)
        # IDISC returns the bare filename as the whole header value (no "filename=" key).
        bare = disposition.strip().strip('"')
        if bare and "=" not in bare:
            return _safe_filename(bare, fallback)
    return fallback


def _fallback_filename(file_url: str, document: SecDocument | None) -> str:
    """Best-effort filename when Content-Disposition is absent.

    A real FILEID is a path (``dat/news/…/0737FIN.zip``) whose last segment is the filename.
    The synthetic ids — ``ipos:<id>``, ``fsdl:<blob>`` — are not paths and must not be sliced
    like one; the colon is what tells them apart, since a FILEID path never contains one.
    """
    if document and document.file_id and ":" not in document.file_id:
        return _safe_filename(document.file_id)
    return _safe_filename(urlparse(file_url).path)


# SEC documents are large binaries (56-1/56-2 One Reports run 15-25 MB), so downloads default
# to a much longer per-file timeout than the 30 s used for JSON/listing calls.
def _set_weblink_url(url: str) -> str | None:
    """SET's copy of an SEC ``Download?FILEID=<path>`` file, or ``None`` when there is none known.

    Only SEC's own download endpoint is mapped, and only for a path with a verified prefix
    (:data:`~settfex.services.sec.constants.SET_WEBLINK_FILEID_PREFIXES`). The IPOS,
    ``FinancialStatementDownload``, ``viewdoc`` and ``capital.sec.or.th`` shapes live in other
    stores, so they get ``None``. A path that tries to climb out of the store is refused.
    """
    parsed = urlparse(url)
    if parsed.hostname != urlparse(SEC_BASE_URL).hostname:
        return None
    if parsed.path.rstrip("/").lower() != SEC_DOWNLOAD_ENDPOINT.lower():
        return None
    query = {key.lower(): values for key, values in parse_qs(parsed.query).items()}
    fileid = (query.get("fileid") or [""])[0]
    path = unquote(fileid).strip().lstrip("/")
    if ".." in path.split("/") or "\\" in path:
        return None
    if not path.lower().startswith(SET_WEBLINK_FILEID_PREFIXES):
        return None
    return f"{SET_WEBLINK_BASE_URL}/{path}"


class _SetFallbackState:
    """One batch's memory of SET's answers: after SET blocks once, the batch stops asking SET."""

    __slots__ = ("blocked",)

    def __init__(self) -> None:
        self.blocked: BlockedError | None = None


def _describe(exc: BaseException) -> str:
    """``"<ErrorType>: <message>"``, the form ``fallback_reason`` and the notes use."""
    return f"{type(exc).__name__}: {exc}"


DEFAULT_DOWNLOAD_TIMEOUT = 180


def _effective_download_config(config: FetcherConfig | None, timeout: int | None) -> FetcherConfig:
    """
    Resolve the fetcher config for a download (stateless host).

    Precedence: an explicit ``timeout`` wins; otherwise a caller-supplied ``config`` is honored
    as-is; otherwise the document default (:data:`DEFAULT_DOWNLOAD_TIMEOUT`) applies instead of
    the 30 s ``FetcherConfig`` default. ``use_session`` is always forced off.
    """
    if config is None:
        base = FetcherConfig(timeout=timeout if timeout is not None else DEFAULT_DOWNLOAD_TIMEOUT)
    elif timeout is not None:
        base = config.model_copy(update={"timeout": timeout})
    else:
        base = config
    return base.model_copy(update={"use_session": False})


# The capital.sec.or.th shape answers HTML whose entire body is a JavaScript redirect:
#
#     <script language = 'javascript' >
#             document.location = '/tmp/0653XP.zip';
#     </script>
#
# Strict on purpose, but in two parts rather than one. The pattern pins the assignment and the
# `.zip` suffix; the HOST and the path are then checked against the page's own origin after the
# join. Doing it that way keeps the host check LIVE: a pattern that also required the `/tmp/`
# prefix could never match an absolute URL, so the off-host branch below would have been dead
# code that looked like a safeguard. Every capture so far is a bare `/tmp/<id>.zip` path.
_CAPITAL_REDIRECT = re.compile(r"""document\.location\s*=\s*['"]([^'"]+\.zip)['"]""", re.IGNORECASE)


def _capital_redirect_target(body: bytes, url: str) -> str:
    """Resolve the JavaScript indirection to its absolute target, or raise.

    The target is **minted per request** — the same filing yielded ``/tmp/0653XP.zip``,
    ``/tmp/0653sD.zip`` and ``/tmp/0653V1.zip`` across three captures — so it is resolved at
    download time and never stored on the listing.

    The page is TIS-620, not UTF-8, so the body is decoded permissively; the line this reads is
    pure ASCII either way.
    """
    text = body.decode("utf-8", "replace")
    match = _CAPITAL_REDIRECT.search(text)
    if match is None:
        raise ParseError(
            f"The old-format filing page at {url} carried no JavaScript redirect to a zip. Its "
            f"shape may have changed; raised rather than returning the 2 KB HTML page as if it "
            f"were the document.",
            url=url,
        )
    target: str = urljoin(url, match.group(1))
    parsed = urlparse(target)
    if parsed.hostname != urlparse(url).hostname:
        raise FetchError(
            f"The redirect on {url} points off-host, to {target} — refusing to follow it."
        )
    if not parsed.path.lower().endswith(".zip"):
        raise ParseError(f"The redirect on {url} points at {target}, which is not a zip.", url=url)
    return target


class DocumentDownloadService:
    """Download SEC documents to bytes (and optionally disk). Stateless host — no SessionManager.

    ``set_fallback`` (default ``True``, 0.29.0): when SEC's answer for a ``Download?FILEID=`` file
    fails, fetch SET's copy at the same path, once (see :func:`_set_weblink_url` for which paths).
    The result then says ``source="set_weblink"``. Pass ``False`` when the bytes must come from
    SEC itself.
    """

    def __init__(
        self,
        config: FetcherConfig | None = None,
        *,
        timeout: int | None = None,
        set_fallback: bool = True,
    ) -> None:
        self.config = _effective_download_config(config, timeout)
        self.set_fallback = set_fallback
        logger.info(
            f"DocumentDownloadService initialized (host=market.sec.or.th, "
            f"timeout={self.config.timeout}s, set_fallback={set_fallback})"
        )

    @staticmethod
    def _resolve_url(target: SecDocument | str) -> tuple[str, SecDocument | None]:
        """Resolve a download target into (absolute_url, source_document|None)."""
        if isinstance(target, SecDocument):
            return target.file_url, target
        text = target.strip()
        if text.lower().startswith("http"):
            return text, None
        # Treat a bare string as a FILEID path.
        return f"{SEC_BASE_URL}{SEC_DOWNLOAD_ENDPOINT}?FILEID={text}", None

    async def download(
        self,
        target: SecDocument | str,
        *,
        fetcher: AsyncDataFetcher | None = None,
        referer: str = SEC_REFERER,
    ) -> DownloadedFile:
        """
        Download one document to a :class:`DownloadedFile`.

        Args:
            target: A :class:`SecDocument`, an absolute download URL, or a bare FILEID path.
            fetcher: Optional shared fetcher (used by ``download_all`` for concurrency).
            referer: Referer header for the request.

        Raises:
            BotChallengeError: The answer was a bot-management challenge page (Akamai's
                interstitial; 0.28.0), under any status, a ``BlockedError``. Never solved.
            BlockedError: The answer was a bot-protection block page, under any status. Stop and
                back off; never retry.
            SoftNotFoundError: The answer was the host's "file not found" page (a soft 404 under
                HTTP 200). **Not proof the file is gone** — see the class.
            OffHostRedirectError: The old-format (capital.sec.or.th) archive fetch was redirected
                to another host (0.28.0). Never followed; an ``UnexpectedPageError``.
            UnexpectedPageError: Any other HTML page where a document was expected, including an
                HTML error page under a non-200 status.
            FetchError: Any other non-200 answer, or a transport failure.

            The page errors are ``FetchError`` subclasses carrying the answer (status, headers,
            the cookie names, the first 8 KB of the body, the elapsed time); their messages are
            the ones 0.25.0 raised as plain ``FetchError``.

            **With the SET fallback (0.29.0)** these are raised only when SET's copy failed too,
            or the path has none. The raised error is SEC's, and a note
            (``exc.__notes__``) says what SET answered. A SET 404 next to a SEC "file not
            found" is the strongest sign the file is really gone.
        """
        downloaded, _ = await self._download(target, fetcher=fetcher, referer=referer)
        return downloaded

    async def _download(
        self,
        target: SecDocument | str,
        *,
        fetcher: AsyncDataFetcher | None,
        referer: str,
        set_state: _SetFallbackState | None = None,
    ) -> tuple[DownloadedFile, FetchError | None]:
        """:meth:`download`, plus SEC's error when SET's copy stood in for it.

        A batch needs that error even when the download succeeded: a block page from SEC must
        stop the batch sending to SEC, whoever then served the file.
        """
        url, document = self._resolve_url(target)
        headers = build_sec_headers(referer=referer)

        owns_fetcher = fetcher is None
        fetcher = fetcher or AsyncDataFetcher(config=self.config)
        try:
            try:
                resp, answered_url = await self._fetch_from_sec(fetcher, url, headers)
                _raise_for_non_document(resp, answered_url)
            except FetchError as sec_error:
                set_url = _set_weblink_url(url) if self.set_fallback else None
                if set_url is None:
                    raise
                downloaded = await self._download_set_copy(
                    fetcher,
                    set_url,
                    requested_url=url,
                    document=document,
                    reason=sec_error,
                    set_state=set_state,
                )
                return downloaded, sec_error
        finally:
            if owns_fetcher:
                await fetcher.__aexit__(None, None, None)

        logger.info(f"Downloaded {len(resp.content)} bytes from {answered_url}")
        return _to_downloaded_file(resp, answered_url, document, requested_url=url), None

    @staticmethod
    async def _fetch_from_sec(
        fetcher: AsyncDataFetcher, url: str, headers: dict[str, str]
    ) -> tuple[FetchResponse, str]:
        """SEC's answer for ``url``, and the URL that answered (an indirection may move it)."""
        resp = await fetcher.fetch(url, headers=headers, decode_text=False)
        if resp.status_code == 200 and _CAPITAL_HOST in (urlparse(url).hostname or ""):
            # The old-format shape is an indirection, so this costs one extra request. It is
            # done HERE, inside the fetcher's lifetime, rather than on the listing: the target
            # is minted per request and would be stale by the time anyone used it.
            url = _capital_redirect_target(resp.content, url)
            logger.debug(f"Resolved the old-format indirection to {url}")
            # Not a plain fetch since 0.28.0: an off-host 302 here used to be followed, and
            # its other host's status reported under this host's name (see _fetch_on_host).
            resp = await _fetch_on_host(fetcher, url, headers)
        return resp, url

    async def _download_set_copy(
        self,
        fetcher: AsyncDataFetcher,
        set_url: str,
        *,
        requested_url: str,
        document: SecDocument | None,
        reason: FetchError,
        set_state: _SetFallbackState | None = None,
    ) -> DownloadedFile:
        """Fetch SET's copy of a file whose SEC answer failed; re-raise ``reason`` if it fails too.

        The SET answer goes through the same page checks as SEC's, so a block, challenge or
        "not found" page from SET is never returned as a document. Within a batch
        (``set_state``), a block page from SET stops the batch asking SET too.
        """
        if set_state is not None and set_state.blocked is not None:
            reason.add_note(
                f"SET's copy ({set_url}) was not requested: SET answered "
                f"{type(set_state.blocked).__name__} earlier in this batch"
            )
            raise reason
        logger.warning(
            f"SEC could not serve {requested_url} ({type(reason).__name__}); fetching SET's copy "
            f"of the same file: {set_url}"
        )
        try:
            resp = await fetcher.fetch(
                set_url, headers={"Referer": SET_WEBLINK_REFERER}, decode_text=False
            )
            _raise_for_non_document(resp, set_url)
        except FetchError as set_error:
            if set_state is not None and isinstance(set_error, BlockedError):
                set_state.blocked = set_error
            status = getattr(set_error, "status_code", None)
            reason.add_note(
                f"settfex also tried SET's copy of this file ({set_url}): "
                f"{_describe(set_error)}"
                + (" (HTTP 404: SET has no file at this path either)" if status == 404 else "")
            )
            logger.warning(f"SET's copy failed too ({set_url}): {_describe(set_error)}")
            raise reason from None
        logger.warning(
            f"Downloaded {len(resp.content)} bytes from SET's copy {set_url}; SEC had answered "
            f"{type(reason).__name__}"
        )
        return _to_downloaded_file(
            resp,
            set_url,
            document,
            requested_url=requested_url,
            source="set_weblink",
            fallback_reason=_describe(reason),
        )

    async def download_all(
        self,
        targets: Sequence[SecDocument | str],
        *,
        dest_dir: str | Path | None = None,
        max_concurrency: int = 3,
        continue_on_error: bool = True,
        keep_bytes: bool | None = None,
        progress: bool = False,
    ) -> DownloadResult:
        """
        Download many documents concurrently (bounded), optionally saving each to ``dest_dir``.

        Duplicate targets that resolve to the **same URL** are downloaded once (a statement's
        Company and Consolidated rows share one zip), so the result has one entry per unique file.

        Args:
            targets: SecDocuments / URLs / FILEIDs to download (deduped by resolved URL). Any
                sequence is accepted, so a ``SecDocumentList`` / ``list[SecDocument]`` straight
                from :meth:`list_documents` can be passed as-is.
            dest_dir: If set, each file is written here (created if needed).
            max_concurrency: Max simultaneous downloads (default 3 — big files share bandwidth).
            continue_on_error: If True (default) a failed item is recorded on the result's
                ``.failed`` and skipped; if False the first failure propagates.
            keep_bytes: Whether to keep each file's bytes on the returned ``DownloadedFile``.
                Default (``None``) keeps bytes only when NOT saving to disk; when ``dest_dir`` is
                set the bytes are dropped after saving (``content=b""``, ``path`` set) to bound
                memory. Pass ``True`` to always keep bytes, ``False`` to always drop them.
            progress: Show a tqdm progress bar if the optional ``progress`` extra is installed.

        Returns:
            A :class:`DownloadResult` — a ``list[DownloadedFile]`` of the successes (one per unique
            URL; order not guaranteed) that also carries ``.failed``, ``.requested`` and
            ``.is_complete``, so a partial batch can be told from a complete one.
        """
        # Dedupe by resolved URL, preserving first-seen order.
        unique: list[SecDocument | str] = []
        seen: set[str] = set()
        for target in targets:
            url, _ = self._resolve_url(target)
            if url and url not in seen:
                seen.add(url)
                unique.append(target)
        if len(unique) != len(targets):
            logger.info(
                f"download_all: {len(targets)} targets -> {len(unique)} unique files "
                f"({len(targets) - len(unique)} duplicate(s) skipped)"
            )

        keep = keep_bytes if keep_bytes is not None else (dest_dir is None)
        semaphore = asyncio.Semaphore(max(1, max_concurrency))
        results: list[DownloadedFile] = []
        failures: list[FailedDownload] = []
        bar = _make_progress_bar(len(unique)) if progress else None

        # The first block page stops the batch from sending anything more TO SEC: every further
        # request to a host that is blocking us deepens the block. Items still queued are fetched
        # from SET's copy when they have one (0.29.0; no SEC request), and otherwise recorded as
        # failures WITHOUT being requested, so the result keeps its shape and says why.
        blocked: BlockedError | None = None
        set_state = _SetFallbackState()

        async with AsyncDataFetcher(config=self.config) as fetcher:

            async def one(target: SecDocument | str) -> DownloadedFile | FailedDownload:
                nonlocal blocked
                async with semaphore:
                    if blocked is not None:
                        url, document = self._resolve_url(target)
                        set_url = _set_weblink_url(url) if self.set_fallback else None
                        if set_url is not None:
                            try:
                                dl = await self._download_set_copy(
                                    fetcher,
                                    set_url,
                                    requested_url=url,
                                    document=document,
                                    reason=FetchError(
                                        f"not requested from SEC: {blocked.url} answered with a "
                                        f"bot-protection page earlier in this batch "
                                        f"({type(blocked).__name__})"
                                    ),
                                    set_state=set_state,
                                )
                            except FetchError as exc:
                                if not continue_on_error:
                                    raise
                                return FailedDownload(
                                    target=url,
                                    document=document,
                                    error=str(exc),
                                    error_type=type(blocked).__name__,
                                )
                            return self._finish(dl, dest_dir, keep)
                        return FailedDownload(
                            target=url,
                            document=document,
                            error=(
                                f"not requested: {blocked.url} answered with a bot-protection "
                                f"block page earlier in this batch"
                            ),
                            error_type=type(blocked).__name__,
                        )
                    try:
                        dl, sec_error = await self._download(
                            target, fetcher=fetcher, referer=SEC_REFERER, set_state=set_state
                        )
                        if isinstance(sec_error, BlockedError) and blocked is None:
                            # SET's copy served this one, but SEC is refusing: stop asking SEC.
                            blocked = sec_error
                    except Exception as exc:  # noqa: BLE001 - tolerant batch download
                        if isinstance(exc, BlockedError) and blocked is None:
                            blocked = exc
                        if not continue_on_error:
                            raise
                        url, document = self._resolve_url(target)
                        logger.warning(f"Skipping download that failed ({url}): {exc}")
                        return FailedDownload(
                            target=url,
                            document=document,
                            error=str(exc),
                            error_type=type(exc).__name__,
                            status_code=getattr(exc, "status_code", None),
                        )
                    return self._finish(dl, dest_dir, keep)

            tasks = [asyncio.create_task(one(t)) for t in unique]
            for coro in asyncio.as_completed(tasks):
                outcome = await coro
                if bar is not None:
                    bar.update(1)
                if isinstance(outcome, FailedDownload):
                    failures.append(outcome)
                else:
                    results.append(outcome)

        if bar is not None:
            bar.close()
        if failures:
            logger.warning(
                f"Downloaded {len(results)}/{len(unique)} document(s); {len(failures)} failed and "
                f"are on the result's `.failed` (targets: "
                f"{', '.join(f.target for f in failures[:3])}"
                f"{', …' if len(failures) > 3 else ''})"
            )
        else:
            logger.info(f"Downloaded {len(results)}/{len(unique)} document(s)")
        from_set = sum(1 for f in results if f.source == "set_weblink")
        if from_set:
            logger.warning(
                f"{from_set} of {len(results)} file(s) came from SET's copy because SEC could not "
                f"serve them (see each file's `source` / `fallback_reason`)"
            )
        return DownloadResult(files=results, failed=failures, requested=len(unique))

    @staticmethod
    def _finish(dl: DownloadedFile, dest_dir: str | Path | None, keep: bool) -> DownloadedFile:
        """Save a batch item if asked, and drop its bytes unless they are wanted."""
        if dest_dir is not None:
            # A batch's dest_dir is always a directory. save() reads a path that does not exist
            # yet as a FILE path, so until 1.0.1 a batch into a new directory wrote every item
            # to one file named after it, each overwriting the last, and still reported
            # is_complete.
            directory = Path(dest_dir)
            directory.mkdir(parents=True, exist_ok=True)
            dl.save(directory)
        if not keep:
            dl.content = b""  # bytes are on disk (or unwanted); free the memory
        return dl


def _to_downloaded_file(
    resp: FetchResponse,
    url: str,
    document: SecDocument | None,
    *,
    requested_url: str,
    source: Literal["sec", "set_weblink"] = "sec",
    fallback_reason: str | None = None,
) -> DownloadedFile:
    """A :class:`DownloadedFile` for an answer that passed the page checks."""
    content_type = resp.headers.get("Content-Type") or resp.headers.get("content-type") or ""
    disposition = (
        resp.headers.get("Content-Disposition") or resp.headers.get("content-disposition") or ""
    )
    return DownloadedFile(
        filename=_filename_from_disposition(disposition, _fallback_filename(url, document)),
        content=resp.content,
        content_type=content_type,
        size=len(resp.content),
        file_url=url,
        document=document,
        elapsed_seconds=resp.elapsed,
        source=source,
        fallback_reason=fallback_reason,
        requested_url=requested_url,
    )


def _looks_like_html(content: bytes, content_type: str) -> bool:
    """An HTML answer: declared as one, or — with no declared type — starting like a page."""
    if "text/html" in content_type.lower():
        return True
    head = content[:64].lstrip().lower()
    return head.startswith((b"<html", b"<!doctype html"))


def _soft_404_marker(snippet: str) -> str | None:
    """Which :data:`SOFT_404_MARKERS` key matches ``snippet`` — the SEC's own text first."""
    # SEC_FILE_NOT_FOUND_MARKER is SOFT_404_MARKERS["sec-thai"]; kept imported here because this
    # module has exposed the name since before 0.26.0 (the L1 golden records it).
    if SEC_FILE_NOT_FOUND_MARKER in snippet:
        return "sec-thai"
    if SOFT_404_MARKERS["generic-not-found"] in snippet.lower():
        return "generic-not-found"
    return None


_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
#: Redirects followed while they stay on the host. None was ever needed on the observed path.
_MAX_ON_HOST_REDIRECTS = 5


async def _fetch_on_host(
    fetcher: AsyncDataFetcher, url: str, headers: dict[str, str]
) -> FetchResponse:
    """Fetch ``url``, following a redirect only while it stays on ``url``'s host.

    Evidence (a downstream archive's raw-byte capture, 2026-10-09): for some old-format filings,
    BigIP answers ``capital.sec.or.th/tmp/<id>.zip`` with ``HTTP/1.0 302`` to an Azure fallback
    host serving SEC's maintenance page. Followed, that hop answered 505. The JavaScript
    indirection already refused an off-host target (``_capital_redirect_target``); this applies the
    same rule to an HTTP redirect, before any request leaves the host.
    """
    host = urlparse(url).hostname
    current = url
    for _ in range(_MAX_ON_HOST_REDIRECTS + 1):
        resp = await fetcher.fetch(
            current, headers=headers, decode_text=False, follow_redirects=False
        )
        if resp.status_code not in _REDIRECT_STATUSES:
            return resp
        location = resp.headers.get("Location") or resp.headers.get("location") or ""
        target = urljoin(current, location)
        target_host = urlparse(target).hostname
        if not location or target_host != host:
            logger.error(f"{current} redirected off-host to {target_host}; not following it.")
            raise OffHostRedirectError(
                f"{current} redirected (HTTP {resp.status_code}) off-host to {target_host} — "
                f"refusing to follow it. On this host that has meant the archive was not built "
                f"for this filing and BigIP sent its fallback host instead.",
                location=target or None,
                target_host=target_host,
                url=current,
                **_page_evidence(resp),
            )
        current = target
    raise FetchError(f"Too many on-host redirects downloading {url}", status_code=resp.status_code)


def _answered_by(resp: FetchResponse, url: str) -> str:
    """`` (answered by <host>)`` when a followed redirect left the requested host, else ``""``.

    So the status in a download error is never attributed to a host that did not send it. When
    the hosts match, the message is exactly what it was before 0.28.0.
    """
    asked, answered = urlparse(url).hostname, urlparse(resp.url or url).hostname
    return f" (answered by {answered})" if answered and answered != asked else ""


def _raise_for_non_document(resp: FetchResponse, url: str) -> None:
    """Raise the typed error for an answer that is not a document; return if it is one.

    Every error raised here carries the answer (:func:`~settfex.utils.parsing._page_evidence`),
    because the answer decides what a caller does next: a block page means back off for days, an
    upstream error page means try again later, a genuine "file not found" means stop asking. Until
    0.26.0 the body was discarded and only the message survived (#135).

    The messages are exactly the ones 0.25.0 raised as plain ``FetchError``s, and every class here
    is a ``FetchError`` subclass, so existing handlers behave as before.
    """
    # A bot-management challenge (Akamai's interstitial, 0.28.0) under ANY status: recognised,
    # never solved. The fetcher already raises for a 2xx one; this covers a non-2xx one. Every
    # previous outcome for this page was a FetchError (or, with no Content-Type, an accepted
    # "document"), so BotChallengeError is a strict subclass of what callers caught.
    if looks_like_bot_challenge(resp.content):
        logger.error(
            f"{url} answered HTTP {resp.status_code} with a bot-management challenge page. "
            f"settfex does not solve challenges: stop and back off."
        )
        raise BotChallengeError(
            f"{url} answered with a bot-management challenge page (HTTP {resp.status_code}), "
            f"not a document. settfex does not solve challenges — stop and back off.",
            url=url,
            **_page_evidence(resp),
        )

    # A block page under ANY status. The fetcher already raises for a 2xx one; a non-2xx one
    # reaches here, where a plain FetchError used to be raised, so BlockedError is a strict
    # subclass of what callers caught. (JSON endpoints keep raising HTTPStatusError instead.)
    if looks_like_block_page(resp.content):
        logger.error(
            f"{url} answered HTTP {resp.status_code} with a bot-protection block page. "
            f"Stop and back off: retrying deepens the block."
        )
        raise BlockedError(
            f"{url} answered with a bot-protection block page (HTTP {resp.status_code}). "
            f"Stop and back off — every retry deepens the block.",
            url=url,
            **_page_evidence(resp),
        )

    # The evidence is built only on the paths that raise: a document needs none of it.
    content_type = resp.headers.get("Content-Type") or resp.headers.get("content-type") or ""
    if resp.status_code != 200:
        message = f"Failed to download {url}: HTTP {resp.status_code}{_answered_by(resp, url)}"
        if _looks_like_html(resp.content, content_type):
            raise UnexpectedPageError(message, url=url, **_page_evidence(resp))
        # Not a page: nothing to show beyond the status, which is all 0.25.0 kept.
        raise FetchError(message, status_code=resp.status_code)

    # A real document is a binary type; an HTML body means the host answered with a page.
    if "text/html" in content_type.lower():
        snippet = resp.content[:SOFT_404_WINDOW_BYTES].decode("utf-8", "replace")
        marker = _soft_404_marker(snippet)
        if marker is not None:
            raise SoftNotFoundError(
                f"SEC reports the file does not exist (soft 404): {url}{_answered_by(resp, url)}",
                matched_marker=marker,
                url=url,
                **_page_evidence(resp),
            )
        raise UnexpectedPageError(
            f"Unexpected HTML response (not a document) downloading {url}{_answered_by(resp, url)}",
            url=url,
            **_page_evidence(resp),
        )


def _make_progress_bar(total: int) -> Any | None:
    """Return a tqdm bar if the optional 'progress' extra is installed, else None."""
    try:
        from tqdm.auto import tqdm
    except ImportError:
        logger.warning("progress=True but tqdm is not installed; install settfex[progress]")
        return None
    return tqdm(total=total, desc="Downloading SEC documents", unit="file")


async def download_sec_document(
    target: SecDocument | str,
    *,
    dest_dir: str | Path | None = None,
    timeout: int | None = None,
    config: FetcherConfig | None = None,
    set_fallback: bool = True,
) -> DownloadedFile:
    """
    Convenience: download one SEC document (optionally saving it to ``dest_dir``).

    Args:
        target: A :class:`SecDocument`, an absolute URL, or a bare FILEID path.
        dest_dir: If set, also write the file here (``.path`` is recorded).
        timeout: Per-file timeout in seconds (default 180 — documents are large). Bump for very
            large files on a slow link (max 300).
        config: Optional fetcher configuration.
        set_fallback: When SEC's answer fails, fetch SET's copy of the same file (default True,
            0.29.0). The result's ``source`` says which host served it.
    """
    service = DocumentDownloadService(config=config, timeout=timeout, set_fallback=set_fallback)
    dl = await service.download(target)
    if dest_dir is not None:
        dl.save(dest_dir)
    return dl


async def download_sec_documents(
    targets: Sequence[SecDocument | str],
    *,
    dest_dir: str | Path | None = None,
    max_concurrency: int = 3,
    continue_on_error: bool = True,
    keep_bytes: bool | None = None,
    timeout: int | None = None,
    progress: bool = False,
    config: FetcherConfig | None = None,
    set_fallback: bool = True,
) -> DownloadResult:
    """
    Convenience: download many SEC documents concurrently (optionally saving to ``dest_dir``).

    Duplicate targets sharing a URL are downloaded once. ``timeout`` sets the per-file timeout
    (default 180s). Returns a :class:`DownloadResult` — still a list of the successes, and also
    carrying ``.failed``. ``set_fallback`` (default True, 0.29.0) fetches SET's copy of a file SEC
    could not serve. See :meth:`DocumentDownloadService.download_all` for the rest.
    """
    service = DocumentDownloadService(config=config, timeout=timeout, set_fallback=set_fallback)
    return await service.download_all(
        targets,
        dest_dir=dest_dir,
        max_concurrency=max_concurrency,
        continue_on_error=continue_on_error,
        keep_bytes=keep_bytes,
        progress=progress,
    )
