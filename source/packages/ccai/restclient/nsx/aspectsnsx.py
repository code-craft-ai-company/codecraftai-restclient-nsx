"""
    .. module:: aspectsnsx
    :platform: Darwin, Linux, Unix, Windows
    :synopsis: Provides the :class:`AspectsNsx` subclass and the
        ``DEFAULT_NSX_ASPECTS`` instance used by every call on
        :class:`NsxClient` and its API groups.

    .. moduleauthor:: Myron Walker <myron.walker@gmail.com>
"""

__author__ = "Myron Walker"
__copyright__ = "Copyright 2025, Code Craft AI LLC"
__credits__ = []


import logging

from typing import Callable, Optional, Tuple, Type

from ccai.restclient.base.aspectsrest import (
    AspectsRest,
    ActionPattern,
    LoggingPattern,
    DEFAULT_ALLOWED_CONNECTION_EXCEPTIONS,
    DEFAULT_CONNECTION_EXCEPTION_FILTER,
    DEFAULT_REAUTHENTICATE,
)


class AspectsNsx(AspectsRest):
    """
        NSX-T-specialised :class:`AspectsRest`.

        The subclass exists so callers can annotate ``aspects: AspectsNsx``
        for clarity at call sites and so NSX-specific behaviour (such as
        realization-state poll cadence) can evolve without churning the
        public type signature on every group method.
    """

    def __init__(
        self,
        *,
        action_pattern: ActionPattern = ActionPattern.SINGLE_CALL,
        completion_timeout: float = 120.0,
        completion_interval: float = 3.0,
        connection_timeout: float = 16.0,
        inactivity_timeout: float = 60.0,
        monitor_delay: float = 30.0,
        logging_pattern: int = LoggingPattern.ALL_RESULTS,
        retry_logging_interval: int = 5,
        must_connect: bool = False,
        logger: Optional[logging.Logger] = None,
        allowed_connection_exceptions: Tuple[Type[BaseException], ...] = (
            DEFAULT_ALLOWED_CONNECTION_EXCEPTIONS
        ),
        connection_exception_filter: Optional[
            Callable[[BaseException], bool]
        ] = DEFAULT_CONNECTION_EXCEPTION_FILTER,
        reauthenticate: bool = DEFAULT_REAUTHENTICATE,
    ) -> None:
        """
            Initialise an NSX-flavoured aspects bundle.

            :param action_pattern: Action pattern for the call.
            :param completion_timeout: Overall completion timeout in
                seconds.  NSX realization can take longer than vCenter
                tasks, hence the larger default.
            :param completion_interval: Poll interval for waiters in
                seconds.
            :param connection_timeout: TCP connection establishment
                timeout.
            :param inactivity_timeout: Per-read inactivity timeout.
            :param monitor_delay: Delay before background monitoring
                begins.
            :param logging_pattern: Logging pattern controlling
                verbosity.
            :param retry_logging_interval: Cadence at which retry
                attempts log.
            :param must_connect: Whether a connection failure is fatal.
            :param logger: Optional logger override.
            :param allowed_connection_exceptions: Exception types that
                count as connection failures; a realization poll that
                fails with one is repeated at the next interval.
            :param connection_exception_filter: Predicate classifying
                other exceptions as connection failures (default:
                connect-phase failures only).  ``None`` accepts nothing
                beyond ``allowed_connection_exceptions``.
            :param reauthenticate: Whether a call answered with 401/403
                discards the session, mints a new token and re-sends the
                call once.  ``False`` lets the failure propagate.

            :returns: ``None``
        """
        super().__init__(
            action_pattern=action_pattern,
            completion_timeout=completion_timeout,
            completion_interval=completion_interval,
            connection_timeout=connection_timeout,
            inactivity_timeout=inactivity_timeout,
            monitor_delay=monitor_delay,
            logging_pattern=logging_pattern,
            retry_logging_interval=retry_logging_interval,
            must_connect=must_connect,
            logger=logger,
            allowed_connection_exceptions=allowed_connection_exceptions,
            connection_exception_filter=connection_exception_filter,
            reauthenticate=reauthenticate,
        )
        return


DEFAULT_NSX_ASPECTS = AspectsNsx()
