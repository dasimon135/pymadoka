"""A half-received answer must not outlive the request it answered.

The transport kept the chunks of an unfinished message, and the id of the last
one, for as long as the Connection lived: nothing cleared them when the link
dropped or when the query waiting for them gave up.

The first chunk of the next answer then read as "a new message started while
another was being rebuilt". The leftover was handed to `response_failed`, which
cancels the oldest pending request for the command id found in it. By then the
request the leftover belonged to was gone, so the one cancelled was its retry:
the query that had just been sent, and whose answer was arriving intact.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from pymadoka.connection import Connection, ConnectionException, ConnectionStatus
from pymadoka.transport import Transport

CMD = 0x0040


def answer(cmd_id: int = CMD, size: int = 45) -> bytearray:
    """A device message: its length, a zero, the command id, then filler."""
    body = bytearray([size, 0x00]) + cmd_id.to_bytes(2, "big")
    return body + bytearray(range(size - len(body)))


def chunks_of(message: bytearray) -> list:
    return Transport(None).split_in_chunks(message)


def make_connection():
    conn = Connection(
        "00:11:22:33:44:55", adapter=None, reconnect=False, hass=object(),
        candidates_callback=lambda: [SimpleNamespace(
            address="00:11:22:33:44:55", name="Daikin", details={"source": "PROXY_A"})],
    )
    conn.client = AsyncMock()
    conn.client.is_connected = True
    conn.connection_status = ConnectionStatus.CONNECTED
    return conn


def pending(conn, cmd_id: int = CMD):
    future = asyncio.get_event_loop().create_future()
    conn.requests.setdefault(cmd_id, []).append(future)
    return future


def receive(conn, chunks) -> None:
    for chunk in chunks:
        conn.notification_handler("sender", chunk)


@pytest.mark.asyncio
async def test_answer_cut_by_a_lost_link_does_not_cancel_the_retry():
    conn = make_connection()
    first = pending(conn)
    receive(conn, chunks_of(answer())[:2])  # three chunks expected, the link drops after two

    conn.on_disconnect(conn.client)
    conn.discard_request(CMD, first)  # what the waiting query does when it gives up
    conn.connection_status = ConnectionStatus.CONNECTED

    retry = pending(conn)
    receive(conn, chunks_of(answer()))

    assert retry.done() and not retry.cancelled()
    assert retry.result() == answer()


@pytest.mark.asyncio
async def test_answer_abandoned_on_timeout_does_not_cancel_the_retry():
    conn = make_connection()
    first = pending(conn)
    receive(conn, chunks_of(answer())[:1])

    conn.discard_request(CMD, first)  # ten seconds went by, the link is still up

    retry = pending(conn)
    receive(conn, chunks_of(answer()))

    assert retry.done() and not retry.cancelled()
    assert retry.result() == answer()


@pytest.mark.asyncio
async def test_giving_up_on_one_command_keeps_the_answer_to_another():
    conn = make_connection()
    other = pending(conn, 0x0020)
    waiting = pending(conn)
    receive(conn, chunks_of(answer())[:2])

    conn.discard_request(0x0020, other)
    receive(conn, chunks_of(answer())[2:])

    assert waiting.result() == answer()


@pytest.mark.asyncio
async def test_late_end_of_an_abandoned_answer_is_dropped():
    conn = make_connection()
    first = pending(conn)
    receive(conn, chunks_of(answer())[:1])
    conn.discard_request(CMD, first)

    retry = pending(conn)
    receive(conn, chunks_of(answer())[1:])  # the rest of the first answer, after all
    assert not retry.done()

    receive(conn, chunks_of(answer()))
    assert retry.result() == answer()


@pytest.mark.asyncio
async def test_request_refused_while_disconnected_leaves_nothing_queued():
    conn = make_connection()
    conn.connection_status = ConnectionStatus.DISCONNECTED

    refused = await conn.send(CMD, bytearray([0x00, 0x00]))

    assert refused.cancelled()
    assert conn.requests.get(CMD, []) == []


@pytest.mark.asyncio
async def test_request_that_could_not_be_written_leaves_nothing_queued():
    conn = make_connection()
    conn.client.write_gatt_char.side_effect = OSError("write failed")

    with patch("pymadoka.connection.asyncio.sleep", AsyncMock()), pytest.raises(ConnectionException):
        await conn.send(CMD, bytearray([0x00, 0x00]))

    assert conn.requests.get(CMD, []) == []


@pytest.mark.asyncio
async def test_request_cancelled_while_writing_leaves_nothing_queued():
    conn = make_connection()
    conn.client.write_gatt_char.side_effect = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await conn.send(CMD, bytearray([0x00, 0x00]))

    assert conn.requests.get(CMD, []) == []


@pytest.mark.asyncio
async def test_answer_cut_by_a_replaced_link_does_not_cancel_the_retry():
    """A client still connected when a new connect starts is closed without
    its disconnect callback counting: the leftover must go there too."""
    conn = make_connection()
    first = pending(conn)
    receive(conn, chunks_of(answer())[:2])

    await conn._close_previous_client()
    conn.discard_request(0x0020, first)  # whoever gives up later no longer names this answer
    conn.requests[CMD].clear()
    conn.client = AsyncMock()

    retry = pending(conn)
    receive(conn, chunks_of(answer()))

    assert retry.result() == answer()
