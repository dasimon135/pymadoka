"""What a Connection owes its callers when a link goes away.

Three leftovers of a link that ended:

- a query already sent kept waiting for its answer until its own ten-second
  timeout, holding the operation lock, although the disconnect had been
  reported at once;
- `cleanup()` cancelled every background task, including the one closing a
  link orphaned by a cancelled connect. The BRC1H accepts a single central: a
  link left open there keeps everyone else out;
- on the standalone path the status read CONNECTED before the notification
  subscription, and stayed so when the subscription failed.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from pymadoka.connection import Connection, ConnectionException, ConnectionStatus
from pymadoka.features.power import PowerState

ADDRESS = "00:11:22:33:44:55"


def make_client(connected=True):
    client = AsyncMock()
    client.is_connected = connected
    return client


def make_connection():
    conn = Connection(
        ADDRESS, adapter=None, reconnect=False, hass=object(),
        candidates_callback=lambda: [SimpleNamespace(
            address=ADDRESS, name="Daikin", details={"source": "PROXY_A"})],
    )
    conn.client = make_client()
    conn.connection_status = ConnectionStatus.CONNECTED
    return conn


async def turns(count=5):
    for _ in range(count):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_lost_link_releases_the_requests_waiting_on_it():
    conn = make_connection()
    waiting = asyncio.get_event_loop().create_future()
    conn.requests[0x0020] = [waiting]

    conn.on_disconnect(conn.client)

    assert waiting.cancelled()
    assert conn.requests[0x0020] == []


@pytest.mark.asyncio
async def test_query_in_flight_fails_as_soon_as_the_link_is_lost():
    conn = make_connection()
    query = asyncio.ensure_future(PowerState(conn).query())
    await turns()  # written, now waiting for the answer
    conn.client.write_gatt_char.assert_awaited()

    conn.on_disconnect(conn.client)

    with pytest.raises(ConnectionException):
        await asyncio.wait_for(query, timeout=1)
    assert not conn._operation_lock.locked()


@pytest.mark.asyncio
async def test_link_of_a_replaced_client_does_not_release_the_requests():
    conn = make_connection()
    waiting = asyncio.get_event_loop().create_future()
    conn.requests[0x0020] = [waiting]

    conn.on_disconnect(make_client(connected=False))

    assert not waiting.done()


@pytest.mark.asyncio
async def test_cleanup_lets_an_orphaned_link_be_closed():
    conn = make_connection()
    conn.client = None
    conn.connection_status = ConnectionStatus.DISCONNECTED
    orphan = make_client()
    reached_pairing = asyncio.Event()
    closed = []

    async def pair():
        reached_pairing.set()
        await asyncio.Event().wait()  # a prompt nobody answers

    async def disconnect():
        await turns(3)  # closing a link takes a round trip
        closed.append(True)

    orphan.pair.side_effect = pair
    orphan.disconnect.side_effect = disconnect

    with patch("bleak_retry_connector.establish_connection", AsyncMock(return_value=orphan)):
        connecting = asyncio.ensure_future(conn._connect_via_ha())
        await asyncio.wait_for(reached_pairing.wait(), timeout=1)
        connecting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await connecting

    await conn.cleanup()

    assert closed == [True]


@pytest.mark.asyncio
async def test_standalone_link_without_notifications_is_not_connected():
    conn = Connection(ADDRESS, adapter=None, reconnect=True)
    conn.client = make_client()
    conn.client.start_notify.side_effect = OSError("subscription refused")

    await conn._connect()

    assert conn.connection_status is not ConnectionStatus.CONNECTED
