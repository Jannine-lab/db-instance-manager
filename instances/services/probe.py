import logging
import socket
import time
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from instances.models import DatabaseInstance

logger = logging.getLogger("instances.probe")


@dataclass(frozen=True)
class TcpProbeResult:
    host: str
    port: int
    reachable: bool
    latency_ms: float
    error: str
    probed_at: datetime


def probe_tcp_port(host: str, port: int, timeout: float | None = None) -> TcpProbeResult:
    """Attempt a TCP handshake against host:port within bounded timeout."""
    default_timeout = float(getattr(settings, "TCP_PROBE_DEFAULT_TIMEOUT", 3.0))
    max_timeout = float(getattr(settings, "TCP_PROBE_MAX_TIMEOUT", 10.0))
    effective_timeout = default_timeout if timeout is None else float(timeout)
    if effective_timeout <= 0 or effective_timeout > max_timeout:
        raise ValueError(f"timeout must be within (0, {max_timeout}] seconds.")

    start = time.perf_counter()
    reachable = False
    error = ""

    try:
        with socket.create_connection((host, int(port)), timeout=effective_timeout):
            reachable = True
    except (socket.timeout, TimeoutError):
        error = f"TCP connection timed out after {effective_timeout:.2f}s"
    except socket.gaierror as exc:
        error = f"DNS resolution failed: {exc}"
    except ConnectionRefusedError:
        error = "Connection refused"
    except OSError as exc:
        error = str(exc)

    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    probed_at = timezone.now()

    logger.info(
        "TCP probe host=%s port=%s reachable=%s latency_ms=%.2f error=%r",
        host,
        port,
        reachable,
        latency_ms,
        error,
    )
    return TcpProbeResult(
        host=host,
        port=int(port),
        reachable=reachable,
        latency_ms=latency_ms,
        error=error,
        probed_at=probed_at,
    )


def probe_instance(
    instance: DatabaseInstance,
    timeout: float | None = None,
    persist: bool = True,
) -> TcpProbeResult:
    """Probe a managed DatabaseInstance and optionally persist its latest probe snapshot."""
    result = probe_tcp_port(instance.host, instance.port, timeout=timeout)
    if persist:
        instance.last_probe_reachable = result.reachable
        instance.last_probe_latency_ms = result.latency_ms
        instance.last_probed_at = result.probed_at
        instance.save(
            update_fields=[
                "last_probe_reachable",
                "last_probe_latency_ms",
                "last_probed_at",
                "updated_at",
            ]
        )
    return result
