from threading import Event

import pytest

from config import SwiftConfig
from ips.faa.feed_subscriber import FeedSubscriber


class FakeConsumer:
    def __init__(self):
        self.payloads = []

    def handle_message(self, payload, headers):
        self.payloads.append(payload)
        if payload == 'bad':
            raise ValueError('unreadable message')

    def expire(self):
        pass


class FakeMessage:
    def __init__(self, payload):
        self.payload = payload

    def get_payload_as_string(self):
        return self.payload

    def get_properties(self):
        return None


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
def subscriber():
    return FeedSubscriber(
        SwiftConfig(queue='q', username='u', password='p'), FakeConsumer()
    )


def test_every_message_is_acknowledged_and_stop_interrupts_waiting(
    subscriber, monkeypatch
):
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
    assert subscriber._consumer.payloads == ['first', 'bad', 'last']
    assert receiver.acknowledged == ['first', 'bad', 'last']
    assert not service.connected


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
