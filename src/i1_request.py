"""Pede ao I1 as detecções de peça da VER-1 (ods.i1.command: START, HEARTBEAT, STOP).

O orquestrador do I1 roda um modelo por vez e só para a equipe que pede. Sem
o START da VER-1 o I1 não procura caixas e o I8 não recebe detecções. O lease
expira se o HEARTBEAT parar; ao encerrar, o STOP libera o I1 para outra equipe.
Ligado só por I8_I1_REQUEST=1, no horário do teste da A1: ligado o tempo todo,
prenderia o I1 no modelo da VER-1 e deixaria as outras aplicações sem detecções.
"""
from datetime import datetime, timezone
import json
import threading
import uuid

TOPIC = "ods.i1.command"


def command(action, *, squad="VER1", ttl_seconds=60.0, source=None, source_id=None, now=None):
    payload = {"action": action, "squad": squad, "ttl_seconds": ttl_seconds}
    if source:
        payload["source"] = source
    if source_id:
        payload["source_id"] = source_id
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {"message_type": "command", "message_id": str(uuid.uuid4()), "schema": TOPIC,
            "producer": "I8", "target": "I1", "published_at": stamp, "payload": payload}


class I1Requester:
    def __init__(self, producer, *, squad="VER1", ttl_seconds=60.0, heartbeat_s=20.0,
                 source=None, source_id=None, log=None, topic=TOPIC):
        if not 0 < heartbeat_s < ttl_seconds:
            raise ValueError("o HEARTBEAT precisa ser mais frequente que o TTL do lease")
        self.producer, self.topic, self.log = producer, topic, log or (lambda *a, **k: None)
        self.options = dict(squad=squad, ttl_seconds=ttl_seconds, source=source, source_id=source_id)
        self.heartbeat_s = heartbeat_s
        self.sent = []

    def send(self, action):
        message = command(action, **self.options)
        try:
            self.producer.produce(self.topic, key=self.options["squad"], value=json.dumps(message).encode())
            pending = self.producer.flush(5)
        except Exception as exc:  # o I1 tolera um HEARTBEAT perdido; o próximo renova o lease
            self.log("pedido_i1_falhou", message_id=message["message_id"], action=action, error=str(exc))
            return None
        self.sent.append(message)
        self.log("pedido_i1", message_id=message["message_id"], action=action, pending=pending, **self.options)
        return message

    def run(self, stop):
        """START, HEARTBEAT a cada heartbeat_s até stop, e STOP no fim."""
        self.send("START")
        while not stop.wait(self.heartbeat_s):
            self.send("HEARTBEAT")
        self.send("STOP")

    def start(self, stop):
        thread = threading.Thread(target=self.run, args=(stop,), name="i1-request", daemon=True)
        thread.start()
        return thread
