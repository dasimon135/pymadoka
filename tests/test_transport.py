"""Unit tests for the BLE transport chunking layer."""

import pytest

from pymadoka.transport import MAX_CHUNK_SIZE, Transport, TransportDelegate


class RecordingDelegate(TransportDelegate):
    """Delegate that records rebuilt and failed messages."""

    def __init__(self):
        self.rebuilt = []
        self.failed = []

    def response_rebuilt(self, data: bytearray):
        self.rebuilt.append(bytes(data))

    def response_failed(self, data: bytearray):
        self.failed.append(bytes(data))


def make_message(payload_size: int) -> bytearray:
    """Build a protocol message: first byte is the total message length."""
    body = bytes(range(1, payload_size))[: payload_size - 1]
    message = bytearray([payload_size]) + bytearray(body)
    assert len(message) == payload_size
    return message


@pytest.fixture
def delegate():
    return RecordingDelegate()


@pytest.fixture
def transport(delegate):
    return Transport(delegate)


@pytest.mark.parametrize("size", [5, 19, 30, 45])
def test_split_and_rebuild_round_trip(transport, delegate, size):
    """Chunks produced by split_in_chunks rebuild into the original message."""
    message = make_message(size)

    chunks = transport.split_in_chunks(message)

    # Every chunk fits in one BLE write and is sequence-numbered.
    for i, chunk in enumerate(chunks):
        assert len(chunk) <= MAX_CHUNK_SIZE
        assert chunk[0] == i

    for chunk in chunks:
        transport.rebuild_chunk(chunk)

    assert delegate.rebuilt == [bytes(message)]
    assert delegate.failed == []


def test_single_chunk_message(transport, delegate):
    message = make_message(7)
    transport.rebuild_chunk(bytearray([0]) + message)
    assert delegate.rebuilt == [bytes(message)]


def test_short_chunk_is_discarded(transport, delegate):
    transport.rebuild_chunk(bytearray([0]))
    assert delegate.rebuilt == []
    assert delegate.failed == []
    assert transport.chunks == []


def test_restarted_sequence_discards_previous_chunks(transport, delegate):
    """A chunk id that does not advance the sequence flushes the partial message."""
    # First chunk of a 30-byte message (needs 2 chunks, so incomplete).
    message = make_message(30)
    first_chunk = transport.split_in_chunks(message)[0]
    transport.rebuild_chunk(first_chunk)
    assert delegate.rebuilt == []

    # A new message starting over at id 0 discards the partial one.
    transport.rebuild_chunk(bytearray([0]) + make_message(7))

    assert len(delegate.failed) == 1
    assert delegate.rebuilt == [bytes(make_message(7))]


@pytest.mark.parametrize("size", range(2, 121))
def test_every_length_rebuilds_whole(transport, delegate, size):
    """Each chunk carries 19 payload bytes after its id, so the chunk count is
    ceil(size / 19). Counting with the 20-byte chunk size declared some lengths
    (20, 39-40, 58-60, 77-80, 96-100, ...) complete one chunk early, delivered
    them truncated, and left the last chunk behind for the next message."""
    message = make_message(size)

    for chunk in transport.split_in_chunks(message):
        transport.rebuild_chunk(chunk)
    # The next message must not inherit anything from this one.
    follow_up = make_message(7)
    transport.rebuild_chunk(bytearray([0]) + follow_up)

    assert delegate.rebuilt == [bytes(message), bytes(follow_up)]
    assert delegate.failed == []


def test_clear_forgets_the_unfinished_message_and_its_sequence(transport, delegate):
    for chunk in transport.split_in_chunks(make_message(45))[:2]:
        transport.rebuild_chunk(chunk)

    transport.clear()
    message = make_message(30)
    for chunk in transport.split_in_chunks(message):
        transport.rebuild_chunk(chunk)

    assert delegate.rebuilt == [bytes(message)]
    assert delegate.failed == []


def test_chunk_that_starts_no_message_is_dropped(transport, delegate):
    """With nothing being rebuilt, only chunk 0 can open a message: any other
    is the end of one that was given up on."""
    transport.rebuild_chunk(transport.split_in_chunks(make_message(45))[2])
    assert transport.chunks == []

    message = make_message(7)
    transport.rebuild_chunk(bytearray([0]) + message)

    assert delegate.rebuilt == [bytes(message)]
    assert delegate.failed == []
