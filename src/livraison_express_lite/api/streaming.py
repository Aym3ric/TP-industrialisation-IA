"""Server-Sent Events : le canal temps réel vers les logisticiens.

Pourquoi SSE plutôt que WebSocket ? Le flux est à sens unique (serveur → navigateur),
SSE passe par HTTP standard (proxys, TLS, authentification inchangés) et le
navigateur se reconnecte tout seul (`EventSource`). Aucune dépendance de plus.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable

from ..core.express_stream import ExpressBroadcaster

KEEPALIVE_SECONDS = 15.0


async def sse_stream(
    broadcaster: ExpressBroadcaster,
    limit: int | None = None,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    keepalive_seconds: float = KEEPALIVE_SECONDS,
    on_change: Callable[[int], None] | None = None,
) -> AsyncIterator[str]:
    """Produit les messages SSE d'un abonné jusqu'à sa déconnexion.

    Args:
        broadcaster: source des événements express.
        limit: arrêter après ce nombre d'événements (scripts, tests). `None` = sans fin.
        is_disconnected: test de déconnexion du client (fourni par Starlette).
        keepalive_seconds: un commentaire est envoyé à ce rythme quand rien ne se
            passe, pour que proxys et navigateurs ne coupent pas la connexion.
        on_change: reçoit le nombre d'abonnés après connexion / déconnexion.
    """
    queue = broadcaster.subscribe()
    if on_change:
        on_change(broadcaster.subscriber_count)
    sent = 0
    try:
        # `retry` : délai de reconnexion automatique du navigateur, en millisecondes.
        yield "retry: 3000\n: connecté au flux des commandes express\n\n"
        while limit is None or sent < limit:
            if is_disconnected is not None and await is_disconnected():
                break
            try:
                event = await asyncio.wait_for(queue.get(), timeout=keepalive_seconds)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            sent += 1
            payload = json.dumps(event, ensure_ascii=False)
            yield f"event: express\nid: {event.get('order_id') or sent}\ndata: {payload}\n\n"
    finally:
        broadcaster.unsubscribe(queue)
        if on_change:
            on_change(broadcaster.subscriber_count)
