import shutil
from pathlib import Path
from threading import Event

import pytest

from config import SwiftConfig
from ips.faa import feed_subscriber
from ips.faa.feed_subscriber import FeedSubscriber
from tests.helpers import Clock

HEADERS = {'FDPS_Sensitive': 'true'}


class FakeConsumer:
    def __init__(self):
        self.payloads = []
        self.headers = None
        self.expire_count = 0

    def handle_message(self, payload, headers):
        self.payloads.append(payload)
        self.headers = headers
        if payload == 'bad':
            raise ValueError('unreadable message')

    def expire(self):
        self.expire_count += 1


class FakeMessage:
    def __init__(self, payload):
        self.payload = payload

    def get_payload_as_string(self):
        return self.payload

    def get_properties(self):
        return HEADERS


class FakeReceiver:
    """Delivers its messages, then blocks until terminated."""

    def __init__(self, *payloads):
        self.messages = [FakeMessage(payload) for payload in payloads]
        self.acknowledged = []
        self.idle = Event()
        self.terminated = Event()

    def receive_message(self, timeout):
        if self.messages:
            return self.messages.pop(0)
        self.idle.set()
        self.terminated.wait(10)
        raise RuntimeError('receiver terminated')

    def ack(self, message):
        self.acknowledged.append(message.payload)

    def terminate(self):
        self.terminated.set()


class FakeService:
    def __init__(self):
        self.connected = True

    def disconnect(self):
        self.connected = False


@pytest.fixture
def consumer():
    return FakeConsumer()


@pytest.fixture
def subscriber(consumer):
    return FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), [consumer], 'FDPS'
    )


def test_every_message_is_acknowledged_and_stop_interrupts_waiting(
    subscriber, consumer, monkeypatch
):
    monkeypatch.setattr(feed_subscriber, 'EXPIRE_INTERVAL_SECONDS', 0)
    receiver = FakeReceiver('first', 'bad', 'last')
    service = FakeService()

    def connect():
        subscriber._messaging_service = service
        subscriber._receiver = receiver

    monkeypatch.setattr(subscriber, '_connect', connect)
    subscriber.start()
    assert receiver.idle.wait(5)
    subscriber.stop()

    assert not subscriber._thread.is_alive()
    assert consumer.payloads == ['first', 'bad', 'last']
    assert receiver.acknowledged == ['first', 'bad', 'last']
    assert not service.connected
    # Once before connecting, then after each message.
    assert consumer.expire_count == 4


def test_every_consumer_gets_the_message_and_its_headers():
    consumers = [FakeConsumer(), FakeConsumer()]
    subscriber = FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), consumers, 'TFMS'
    )
    subscriber._receiver = FakeReceiver()
    subscriber._handle(FakeMessage('message'))
    for consumer in consumers:
        assert consumer.payloads == ['message']
        assert consumer.headers == HEADERS


def test_a_connection_made_while_stopping_is_closed(subscriber, monkeypatch):
    service = FakeService()
    connecting = Event()
    stopping = Event()

    def disconnect():
        service.connected = False
        stopping.set()

    def connect():
        subscriber._messaging_service = service
        connecting.set()
        stopping.wait(5)
        service.connected = True
        subscriber._receiver = FakeReceiver()

    monkeypatch.setattr(service, 'disconnect', disconnect)
    monkeypatch.setattr(subscriber, '_connect', connect)
    subscriber.start()
    assert connecting.wait(5)
    subscriber.stop()

    assert not subscriber._thread.is_alive()
    assert not service.connected


def test_consumers_drop_old_data_once_a_minute(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(feed_subscriber.time, 'monotonic', clock)
    consumers = [FakeConsumer(), FakeConsumer()]
    subscriber = FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), consumers, 'TFMS'
    )
    for seconds in (59, 1, 59, 1):
        clock.now += seconds
        subscriber._expire()
    assert [consumer.expire_count for consumer in consumers] == [2, 2]


def test_swift_default_trust_store_holds_certifi_bundle():
    certifi = pytest.importorskip('certifi')
    subscriber = FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), [], 'FDPS'
    )
    folder = Path(subscriber._trust_store_dir())
    assert subscriber._trust_store_dir() == str(folder)  # created once
    files = list(folder.iterdir())
    assert [f.read_bytes() for f in files] == [
        Path(certifi.where()).read_bytes()
    ]
    subscriber._default_trust_store.cleanup()
    assert not folder.exists()


def test_swift_default_trust_store_is_recreated_after_temp_cleanup():
    pytest.importorskip('certifi')
    subscriber = FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), [], 'FDPS'
    )
    # The OS deletes just the file...
    first = Path(subscriber._trust_store_dir())
    (first / 'cacert.pem').unlink()
    second = Path(subscriber._trust_store_dir())
    assert (second / 'cacert.pem').is_file()
    assert not first.exists()
    # ...or the whole folder.
    shutil.rmtree(second)
    third = Path(subscriber._trust_store_dir())
    assert (third / 'cacert.pem').is_file()
    subscriber._default_trust_store.cleanup()
    assert not third.exists()


def test_swift_configured_ca_dir_is_used_as_is(tmp_path):
    subscriber = FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p', ca_dir=tmp_path),
        [],
        'FDPS',
    )
    assert subscriber._trust_store_dir() == str(tmp_path)
    assert subscriber._default_trust_store is None
