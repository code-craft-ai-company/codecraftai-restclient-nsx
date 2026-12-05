"""
    .. module:: nsxsession
    :platform: Darwin, Linux, Unix, Windows
    :synopsis: NSX-T Manager session-token mint helpers, separated so
        they can be unit-tested without the full :class:`NsxClient`.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2025, Code Craft AI LLC"
__credits__ = []


import os

from http import HTTPStatus
from typing import Any, Optional, Sequence, TYPE_CHECKING

from requests import Session, Response

from ccai.credentials.basiccredential import BasicCredential
from ccai.errors.exceptions import HttpForbiddenError

from ccai.restclient.nsx.aspectsnsx import AspectsNsx, DEFAULT_NSX_ASPECTS


if TYPE_CHECKING:
    from ccai.restclient.nsx.nsxclient import NsxClient


# NSX-T Manager session-create endpoint.  It is intentionally NOT under
# the ``/policy/api/v1`` prefix; it lives at the appliance root.
AUTH_LEAF = "/api/session/create"

# Header carrying the minted session cookie/token on subsequent calls.
SESSION_COOKIE_NAME = "JSESSIONID"

# NSX-T requires the XSRF token to be echoed back on every mutating call.
XSRF_HEADER = "X-XSRF-TOKEN"


def mint_session_token(
    *,
    session: Session,
    base_url: str,
    credential: BasicCredential,
    verify_certificate: bool,
    aspects: Optional[AspectsNsx] = None,
) -> str:
    """
        POST credentials to the NSX-T Manager session-create endpoint
        and return the minted XSRF token string.

        NSX-T's form-based session login sets a ``JSESSIONID`` cookie on
        the session and returns an ``X-XSRF-TOKEN`` response header.
        Both must accompany subsequent calls; the cookie rides on the
        session jar automatically while the XSRF token is applied to the
        default headers by :func:`apply_session_token`.

        :param session: An open :class:`requests.Session` to POST on.
        :param base_url: The manager host URL (e.g.
            ``https://nsx.example.com``).
        :param credential: Username / password credential.
        :param verify_certificate: TLS verification flag.
        :param aspects: Behaviour controls; ``connection_timeout`` and
            ``inactivity_timeout`` bound the POST.  Defaults to
            ``DEFAULT_NSX_ASPECTS``.

        :returns: The minted XSRF token string.

        :raises: HttpForbiddenError
    """
    if aspects is None:
        aspects = DEFAULT_NSX_ASPECTS

    auth_url = "{}{}".format(base_url.rstrip("/"), AUTH_LEAF)
    auth_timeouts = (aspects.connection_timeout, aspects.inactivity_timeout)

    form_body = {
        "j_username": credential.username,
        "j_password": credential.password,
    }

    resp: Response = session.post(
        auth_url,
        data=form_body,
        verify=verify_certificate,
        timeout=auth_timeouts,
    )

    status_code = resp.status_code
    if status_code != HTTPStatus.OK:
        err_msg_lines = [
            "Failed to mint NSX-T Manager session token.",
            "URL: {}".format(auth_url),
            "STATUS: {}".format(status_code),
            "BODY: {!r}".format(resp.content),
        ]
        err_msg = os.linesep.join(err_msg_lines)
        raise HttpForbiddenError(err_msg)

    token = resp.headers.get(XSRF_HEADER)
    if token is None:
        err_msg_lines = [
            "NSX-T session response missing the {!r} header.".format(
                XSRF_HEADER
            ),
            "URL: {}".format(auth_url),
        ]
        err_msg = os.linesep.join(err_msg_lines)
        raise HttpForbiddenError(err_msg)

    rtnval = token
    return rtnval


def apply_session_token(*, session: Session, token: str) -> None:
    """
        Install the minted XSRF token on the session's default headers
        so every subsequent request carries it.

        :param session: The session to mutate.
        :param token: The XSRF token string.

        :returns: ``None``
    """
    session.headers[XSRF_HEADER] = token
    return None


def send_session_request(
    *,
    client: "NsxClient",
    method: str,
    url: str,
    exp_status: Sequence[int],
    aspects: AspectsNsx,
    **request_kwargs: Any,
) -> Response:
    """
        Send one request on the client's session.  When the manager
        answers with one of the client's ``AUTHENTICATION_FAILURE_STATUSES``
        (an expired or revoked session) and ``aspects.reauthenticate``
        allows it, the session is discarded, a new token is minted and
        the request is sent once more.  The status of the final response
        is not checked here; the caller checks it against ``exp_status``.

        :param client: The owning :class:`NsxClient`.
        :param method: HTTP method name (``GET``, ``PATCH``, ``DELETE``).
        :param url: Fully-qualified request URL.
        :param exp_status: Status codes the caller expects; an expected
            status never triggers re-authentication.
        :param aspects: Behaviour controls; ``reauthenticate`` decides
            whether an authentication failure is answered by minting a
            new session.
        :param request_kwargs: Keyword arguments passed to the session
            verb (``params``, ``json``, ``timeout``).

        :returns: The final :class:`requests.Response`.
    """
    sender_name = method.lower()

    auth_retry = False
    while True:
        session = client.ensure_session(aspects=aspects)
        sender = getattr(session, sender_name)
        resp: Response = sender(url, **request_kwargs)

        status_code = resp.status_code
        if (
            not auth_retry
            and aspects.reauthenticate
            and status_code in client.AUTHENTICATION_FAILURE_STATUSES
            and status_code not in exp_status
        ):
            auth_retry = True
            client.discard_session()
            continue

        break

    rtnval = resp
    return rtnval
