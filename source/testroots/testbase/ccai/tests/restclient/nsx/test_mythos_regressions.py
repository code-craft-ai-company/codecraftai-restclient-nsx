"""
    Regression tests for the Mythos 2026-12 findings fixed in
    codecraftai-restclient-nsx (MYT-173, MYT-234, MYT-448, MYT-668) and
    for the D31 realization wait loop.  No network: HTTP goes through
    MagicMock sessions installed on the client.
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2026, Code Craft AI LLC"
__credits__ = []


import json

from unittest.mock import MagicMock, patch

from requests.exceptions import ConnectTimeout, ReadTimeout

from ccai import testbase

from ccai.errors.exceptions import HttpForbiddenError

from ccai.restclient.nsx.aspectsnsx import AspectsNsx
from ccai.restclient.nsx.nsxclient import NsxClient
from ccai.restclient.nsx.nsxrealizationhandle import (
    NsxRealizationError,
    NsxRealizationHandle,
    NsxRealizationTimeoutError,
)
from ccai.restclient.nsx.nsxsession import mint_session_token

from .nsxtestsupport import make_credential


def _resp(status, body=None, headers=None):
    resp = MagicMock()
    resp.status_code = status
    resp.content = b"" if body is None else json.dumps(body).encode()
    resp.json.return_value = body
    resp.headers = headers or {}
    return resp


def _make_client(**kwargs) -> NsxClient:
    client = NsxClient(
        host="nsx.example.com", credential=make_credential(), **kwargs
    )
    client._session = MagicMock()
    client._auth_token = "tok"
    return client


def _ticking_clock():
    ticks = iter(range(0, 1000))

    def clock():
        rtnval = float(next(ticks))
        return rtnval

    return clock


def _handle_for(fetcher) -> NsxRealizationHandle:
    rtnval = NsxRealizationHandle(
        intent_path="/infra/segments/web",
        client=MagicMock(),
        status_fetcher=fetcher,
        sleeper=lambda seconds: None,
        clock=_ticking_clock(),
    )
    return rtnval


# ----------------------------------------------------------------------
# MYT-173: documented ConsolidatedRealizedStatus payload
# ----------------------------------------------------------------------

def test_myt173_documented_status_payload_reaches_realized() -> None:
    payload = {
        "intent_path": "/infra/segments/web",
        "publish_status": "REALIZED",
        "consolidated_status": {"consolidated_status": "SUCCESS"},
    }
    handle = _handle_for(lambda path: payload)
    aspects = AspectsNsx(completion_timeout=5, completion_interval=1)
    result = handle.wait(aspects=aspects)
    assert result is not None
    assert handle.is_done()
    return


def test_myt173_documented_error_payload_raises_realization_error() -> None:
    payload = {
        "intent_path": "/infra/segments/web",
        "publish_status": "ERROR",
        "consolidated_status": {"consolidated_status": "ERROR"},
    }
    handle = _handle_for(lambda path: payload)
    aspects = AspectsNsx(completion_timeout=5, completion_interval=1)
    with testbase.raises(NsxRealizationError):
        handle.wait(aspects=aspects)
    return


def test_myt173_unrealized_publish_status_is_not_terminal() -> None:
    payloads = [
        {"publish_status": "UNREALIZED",
         "consolidated_status": {"consolidated_status": "IN_PROGRESS"}},
        {"publish_status": "UNAVAILABLE"},
        {"publish_status": "REALIZED",
         "consolidated_status": {"consolidated_status": "SUCCESS"}},
    ]
    handle = _handle_for(lambda path: payloads.pop(0))
    aspects = AspectsNsx(completion_timeout=50, completion_interval=1)
    handle.wait(aspects=aspects)
    assert len(payloads) == 0
    return


def test_myt173_consolidated_status_object_alone_is_read() -> None:
    payload = {"consolidated_status": {"consolidated_status": "SUCCESS"}}
    handle = _handle_for(lambda path: payload)
    info = handle.status(aspects=AspectsNsx())
    assert info.state == "REALIZED"
    assert handle.is_done()
    return


# ----------------------------------------------------------------------
# MYT-234: TLS verification default (decision D2)
# ----------------------------------------------------------------------

def test_myt234_verify_certificate_defaults_true() -> None:
    client = NsxClient(host="nsx.example.com", credential=make_credential())
    assert client._verify_certificate is True
    return


def test_myt234_verify_certificate_opt_out_still_works() -> None:
    client = NsxClient(
        host="nsx.example.com", credential=make_credential(),
        verify_certificate=False,
    )
    assert client._verify_certificate is False
    return


# ----------------------------------------------------------------------
# MYT-448: no timeout on session create; no re-mint after expiry
# ----------------------------------------------------------------------

def test_myt448_mint_session_token_passes_timeout() -> None:
    session = MagicMock()
    session.post.return_value = _resp(
        200, {}, headers={"X-XSRF-TOKEN": "x"}
    )
    aspects = AspectsNsx(connection_timeout=7, inactivity_timeout=11)
    mint_session_token(
        session=session, base_url="https://nsx.example.com",
        credential=make_credential(), verify_certificate=True,
        aspects=aspects,
    )
    assert session.post.call_args.kwargs.get("timeout") == (7, 11)
    return


def test_myt448_authenticate_uses_client_aspects_timeouts() -> None:
    aspects = AspectsNsx(connection_timeout=3, inactivity_timeout=9)
    client = NsxClient(
        host="nsx.example.com", credential=make_credential(),
        aspects=aspects,
    )
    session = MagicMock()
    session.headers = {}
    session.post.return_value = _resp(
        200, {}, headers={"X-XSRF-TOKEN": "x"}
    )
    with patch(
        "ccai.restclient.nsx.nsxclient.Session", return_value=session
    ):
        client.authenticate()
    assert session.post.call_args.kwargs.get("timeout") == (3, 9)
    return


def _stale_client():
    client = NsxClient(host="nsx.example.com", credential=make_credential())
    stale = MagicMock()
    stale.get.return_value = _resp(403, {"error_message": "session expired"})
    fresh = MagicMock()
    fresh.get.return_value = _resp(200, {"results": []})
    client._session = stale
    client._auth_token = "old"
    mints = []

    def _auth():
        mints.append(1)
        client._session = fresh
        client._auth_token = "new"
        return None

    return client, fresh, mints, _auth


def test_myt448_expired_session_is_reminted_once() -> None:
    client, fresh, mints, auth = _stale_client()
    with patch.object(client, "authenticate", side_effect=auth):
        result = client.Segments.list()
    assert result == []
    assert len(mints) == 1
    assert fresh.get.call_count == 1
    return


def test_myt448_reauthenticate_false_propagates_auth_failure() -> None:
    client, fresh, mints, auth = _stale_client()
    aspects = AspectsNsx(reauthenticate=False)
    with patch.object(client, "authenticate", side_effect=auth):
        with testbase.raises(HttpForbiddenError):
            client.Segments.list(aspects=aspects)
    assert len(mints) == 0
    return


def test_myt448_second_auth_failure_is_not_retried_again() -> None:
    client, fresh, mints, auth = _stale_client()
    fresh.get.return_value = _resp(403, {"error_message": "denied"})
    with patch.object(client, "authenticate", side_effect=auth):
        with testbase.raises(HttpForbiddenError):
            client.Segments.list()
    assert len(mints) == 1
    return


# ----------------------------------------------------------------------
# MYT-668: identifiers percent-encoded in URL paths
# ----------------------------------------------------------------------

def test_myt668_nsx_segment_id_is_percent_encoded() -> None:
    client = _make_client()
    url = client.Segments.compose_url(parts=["web/../../tier-0s/t0?x=1"])
    assert url.endswith(
        "/infra/segments/web%2F..%2F..%2Ftier-0s%2Ft0%3Fx%3D1"
    ), url
    return


def test_myt668_nsx_delete_does_not_escape_collection() -> None:
    client = _make_client()
    client._session.delete.return_value = _resp(200)
    client.Segments.delete(segment_id="web/../../tier-0s/t0")
    url = client._session.delete.call_args.args[0]
    assert "/tier-0s/t0" not in url, url
    return


def test_myt668_dot_segment_id_is_rejected() -> None:
    client = _make_client()
    with testbase.raises(ValueError):
        client.Segments.compose_url(parts=[".."])
    return


def test_myt668_lb_pool_id_is_percent_encoded() -> None:
    client = _make_client()
    client._session.patch.return_value = _resp(200)
    spec = MagicMock()
    spec.to_dict.return_value = {}
    client.LoadBalancers.create_or_update_pool(pool_id="p 1/x", spec=spec)
    url = client._session.patch.call_args.args[0]
    assert url.endswith("/policy/api/v1/infra/lb-pools/p%201%2Fx"), url
    return


# ----------------------------------------------------------------------
# D31: the realization wait loop takes poll-failure decisions from aspects
# ----------------------------------------------------------------------

def _failing_then(exc, payload):
    calls = []

    def fetcher(path):
        calls.append(path)
        if len(calls) == 1:
            raise exc
        return payload

    return fetcher, calls


def test_d31_wait_repeats_poll_after_allowed_connection_failure() -> None:
    fetcher, calls = _failing_then(
        ConnectTimeout("connect timed out"), {"publish_status": "REALIZED"}
    )
    handle = _handle_for(fetcher)
    aspects = AspectsNsx(completion_timeout=50, completion_interval=1)
    handle.wait(aspects=aspects)
    assert len(calls) == 2
    return


def test_d31_wait_propagates_failure_the_aspects_do_not_allow() -> None:
    fetcher, calls = _failing_then(
        ReadTimeout("read timed out"), {"publish_status": "REALIZED"}
    )
    handle = _handle_for(fetcher)
    aspects = AspectsNsx(completion_timeout=50, completion_interval=1)
    with testbase.raises(ReadTimeout):
        handle.wait(aspects=aspects)
    assert len(calls) == 1
    return


def test_d31_wait_honours_allowed_connection_exceptions() -> None:
    fetcher, calls = _failing_then(
        ReadTimeout("read timed out"), {"publish_status": "REALIZED"}
    )
    handle = _handle_for(fetcher)
    aspects = AspectsNsx(
        completion_timeout=50, completion_interval=1,
        allowed_connection_exceptions=(ReadTimeout,),
    )
    handle.wait(aspects=aspects)
    assert len(calls) == 2
    return


def test_d31_wait_with_no_allowed_failures_propagates_connect_timeout() -> None:
    fetcher, calls = _failing_then(
        ConnectTimeout("connect timed out"), {"publish_status": "REALIZED"}
    )
    handle = _handle_for(fetcher)
    aspects = AspectsNsx(
        completion_timeout=50, completion_interval=1,
        connection_exception_filter=None,
    )
    with testbase.raises(ConnectTimeout):
        handle.wait(aspects=aspects)
    return


def test_d31_wait_times_out_when_polls_keep_failing() -> None:
    def fetcher(path):
        raise ConnectTimeout("connect timed out")

    handle = _handle_for(fetcher)
    aspects = AspectsNsx(completion_timeout=5, completion_interval=1)
    with testbase.raises(NsxRealizationTimeoutError):
        handle.wait(aspects=aspects)
    return
