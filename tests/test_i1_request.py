"""Pedido ao I1 do modelo da VER-1: START, HEARTBEAT periódico e STOP."""
import json
import threading

import pytest

from src.i1_request import TOPIC, I1Requester, command


class ProducerDouble:
    def __init__(self, fail=False):
        self.messages, self.fail = [], fail

    def produce(self, topic, key, value):
        if self.fail:
            raise RuntimeError("broker fora")
        self.messages.append((topic, key, json.loads(value)))

    def flush(self, timeout):
        return 0


def test_command_carries_squad_lease_and_optional_source():
    message = command("START", source="/videos-p3/VER1.mp4", source_id="file_VER1")
    assert message["schema"] == TOPIC and message["producer"] == "I8"
    assert message["payload"] == {"action": "START", "squad": "VER1", "ttl_seconds": 60.0,
                                  "source": "/videos-p3/VER1.mp4", "source_id": "file_VER1"}
    assert "source" not in command("HEARTBEAT")["payload"]


def test_run_sends_start_heartbeats_and_stop():
    producer, stop = ProducerDouble(), threading.Event()
    requester = I1Requester(producer, ttl_seconds=1.0, heartbeat_s=0.05)
    thread = requester.start(stop)
    threading.Event().wait(0.18)
    stop.set()
    thread.join(2)
    actions = [m["payload"]["action"] for _, _, m in producer.messages]
    assert actions[0] == "START" and actions[-1] == "STOP"
    assert actions.count("HEARTBEAT") >= 2
    assert all(topic == TOPIC and key == "VER1" for topic, key, _ in producer.messages)


def test_lost_send_is_logged_and_does_not_stop_the_service():
    logged = []
    requester = I1Requester(ProducerDouble(fail=True), log=lambda event, **fields: logged.append(event))
    assert requester.send("START") is None
    assert logged == ["pedido_i1_falhou"]


def test_heartbeat_must_be_shorter_than_lease():
    with pytest.raises(ValueError):
        I1Requester(ProducerDouble(), ttl_seconds=10, heartbeat_s=10)
