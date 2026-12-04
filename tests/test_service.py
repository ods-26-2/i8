"""Serviço contínuo I1 + P4 com dublês: Kafka falso, SHM falso no protocolo P4R1 real."""
import json
import struct
import threading
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
import numpy as np
import pytest

from src.publisher import EventPublisher, MemoryTransport
from src.runtime import FrameCorrelator
from src.service import (BGRImage, PieceAnalysisService, VideoFrames, detections_from_message, frame_from_p4r1,
                         parse_p4r1, read_shm, run)
from test_kafka_publisher import Taxonomy

ROOT = Path(__file__).resolve().parents[1]
B1 = ROOT / "shared/schemas/b1"
SESSION = str(uuid4())


def b1_validator(name):
    schema = json.loads((B1 / name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def p4r1_packet(frame_index, image, *, source_id="file_VER1", session_id=SESSION, fmt="BGR8"):
    """Mesmo layout de criar_cabecalho do P4 (src/shm_protocol.py)."""
    data = image.tobytes()
    header = json.dumps({"source_id": source_id, "session_id": session_id, "frame_id": frame_index,
                         "timestamp": None, "width": image.shape[1], "height": image.shape[0],
                         "format": fmt, "raw": True, "data_size": len(data)}).encode("utf-8")
    return b"P4R1" + struct.pack("!I", len(header)) + header + data


def synthetic_frame(frame_index, height=48, width=64):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[..., 0] = 200            # azul no BGR
    image[..., 2] = frame_index    # vermelho identifica o quadro
    return image


def i1_message(frame_index, detections, *, source_id="file_VER1", session_id=SESSION):
    return {"message_type": "event", "message_id": str(uuid4()), "schema": "ods.i1.detections",
            "schema_version": "1.0", "producer": "I1", "published_at": "2026-12-02T10:00:00.050Z",
            "captured_at": "2026-12-02T10:00:00.000Z", "source_id": source_id, "session_id": session_id,
            "sequence": frame_index, "artifact_version": "app-industry-1.0.0-fp16",
            "payload": {"frame_index": frame_index, "image_width": 64, "image_height": 48,
                        "detections": detections}}


class Record:
    def __init__(self, message):
        self.raw = message if isinstance(message, bytes) else json.dumps(message).encode()

    def value(self): return self.raw
    def offset(self): return 0
    def error(self): return None


class FakeConsumer:
    def __init__(self, messages, stop):
        self.records, self.stop = [Record(m) for m in messages], stop

    def poll(self, timeout):
        if not self.records:
            self.stop.set()
            return None
        return self.records.pop(0)


def make_service(infer=None, **kwargs):
    crops = []

    def default_infer(crop):
        crops.append(crop.copy())
        return SimpleNamespace(result="NON_CONFORMING", confidence=.91, similarity=.3,
                               defect_class="AMASSADO")
    transport = MemoryTransport()
    service = PieceAnalysisService(infer=infer or default_infer,
                                   publisher=EventPublisher(Taxonomy(), transport),
                                   artifact_version="i8-composicao-teste", schema_version="1.0",
                                   classes=["peca"], **kwargs)
    return service, transport, crops


def test_p4r1_packet_becomes_bgr_frame_and_rgb_crop():
    frame = frame_from_p4r1(p4r1_packet(7, synthetic_frame(7)))
    assert (frame.source_id, frame.session_id, frame.frame_index) == ("file_VER1", SESSION, 7)
    assert frame.image.size == (64, 48)
    assert frame.image.crop((0, 0, 4, 2)).getpixel((0, 0)) == (7, 0, 200)


@pytest.mark.parametrize("packet,error", [
    (b"P4R0" + b"\0" * 20, "identificador"),
    (p4r1_packet(0, synthetic_frame(0))[:-1], "tamanho"),
    (p4r1_packet(0, synthetic_frame(0)[..., :1].copy(), fmt="GRAY"), "formato"),
    (p4r1_packet(0, synthetic_frame(0), fmt="RG10"), "formato"),
], ids=["magic", "truncado", "gray", "rg10"])
def test_invalid_p4r1_packets_are_rejected(packet, error):
    with pytest.raises(ValueError, match=error):
        frame_from_p4r1(packet)


def test_parse_matches_p4_protocol_fields():
    header, data = parse_p4r1(p4r1_packet(3, synthetic_frame(3)))
    assert header["frame_id"] == 3 and len(data) == 64 * 48 * 3


def test_shm_reader_and_kafka_loop_publish_b1_valid_events(capsys):
    service, transport, crops = make_service()
    stop = threading.Event()
    packets = [p4r1_packet(i, synthetic_frame(i)) for i in range(3)]
    packets.insert(1, b"lixo")
    calls = []

    def fake_packets():
        calls.append(1)
        if len(calls) > 1:
            stop.set()
            return iter(())
        return iter(packets)
    read_shm(service, stop, fake_packets, retry_s=0)
    detections = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [10, 5, 30, 25]},
                  {"detection_id": 1, "class": "pessoa", "confidence": .9, "bbox": [0, 0, 5, 5]},
                  {"detection_id": 2, "class": "peca", "confidence": .8, "bbox": [40, 10, 64, 48]}]
    messages = [i1_message(1, detections), i1_message(2, detections[:1]),
                i1_message(9, detections[:1]),                      # quadro ausente
                i1_message(1, detections[:1], source_id="outra")]  # outra fonte, sem quadro
    i1 = b1_validator("I1/detectionsEvent.schema.json")
    assert all(not list(i1.iter_errors(m)) for m in messages)
    stop.clear()
    run(service, FakeConsumer(messages + [b"{nao-json"], stop), stop)

    events = transport.events
    assert [(e["payload"]["frame_index"], e["payload"]["detection_id"]) for e in events] == [(1, 0), (1, 2), (2, 0)]
    assert [e["sequence"] for e in events] == [0, 1, 2]
    assert [c.size for c in crops] == [(20, 20), (24, 38), (20, 20)]
    assert crops[0].getpixel((0, 0)) == (1, 0, 200) and crops[2].getpixel((0, 0)) == (2, 0, 200)
    b1 = b1_validator("I8/pieceAnalysisEvent.schema.json")
    for event in events:
        assert not list(b1.iter_errors(event))
        assert event["schema"] == "ods.i8.piece_analysis" and event["producer"] == "I8"
        assert event["session_id"] == SESSION and event["source_id"] == "file_VER1"
        assert event["captured_at"] == "2026-12-02T10:00:00.000Z"
        assert event["artifact_version"] == "i8-composicao-teste"
        assert event["payload"]["defect_class"] == "AMASSADO"
    assert events[1]["payload"]["bbox"] == [40, 10, 64, 48]
    assert service.stats == {"published": 3, "skipped": 2, "gated": 0}
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert all(line["ts"].endswith("Z") and line["component"] == "I8" for line in lines)
    published = [line for line in lines if line["event"] == "evento_publicado"]
    assert [line["message_id"] for line in published] == [e["message_id"] for e in events]
    assert all(line["i1_message_id"] for line in published)
    assert {line["event"] for line in lines} >= {"quadro_p4_invalido", "deteccao_descartada",
                                                 "i1_mensagem_ignorada", "p4_shm_encerrado"}


def test_source_filter_stride_and_contract_errors_do_not_stop_the_service():
    service, transport, _ = make_service(source_id="file_VER1", frame_stride=2)
    for index in range(4):
        service.add_frame(frame_from_p4r1(p4r1_packet(index, synthetic_frame(index))))
    peca = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [0, 0, 10, 10]}]
    assert service.handle_message(i1_message(1, peca)) == []            # stride
    assert service.handle_message(i1_message(2, peca, source_id="x")) == []
    assert service.handle_message(i1_message(2, peca, source_id="file_VER1x")) == []
    bad = i1_message(2, peca, session_id="nao-uuid")
    service.add_frame(frame_from_p4r1(p4r1_packet(2, synthetic_frame(2), session_id="nao-uuid")))
    assert service.handle_message(bad) == []                            # contrato recusa session_id
    assert len(service.handle_message(i1_message(2, peca))) == 1
    assert len(transport.events) == 1 and service.stats["skipped"] == 1


def test_industrial_2_0_still_available_with_occurred_at():
    service, transport, _ = make_service()
    service.schema_version = "2.0"
    service.clock = lambda: "2026-12-02T10:00:00.200Z"
    service.add_frame(frame_from_p4r1(p4r1_packet(0, synthetic_frame(0))))
    service.handle_message(i1_message(0, [{"detection_id": 4, "class": "peca", "confidence": .9,
                                           "bbox": [0, 0, 8, 8]}]))
    event = transport.events[0]
    assert event["schema"] == "ods.industria.defeito_classificado" and event["schema_version"] == "2.0"
    assert event["occurred_at"] == "2026-12-02T10:00:00.200Z"


class FakeCapture:
    """Dublê de cv2.VideoCapture: quadro i tem vermelho = i."""

    def __init__(self, path, total=6):
        self.position, self.total, self.reads, self.released = 0, total, [], False

    def isOpened(self): return True

    def grab(self):
        self.position += 1
        return self.position <= self.total

    def read(self):
        index = self.position
        if not self.grab():
            return False, None
        self.reads.append(index)
        return True, synthetic_frame(index)

    def release(self): self.released = True


def test_video_mode_reads_the_frame_requested_by_detection():
    captures = []
    service, transport, crops = make_service()
    video = VideoFrames("VER1.mp4", service.correlator,
                        capture_factory=lambda path: captures.append(FakeCapture(path)) or captures[-1])
    peca = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [0, 0, 10, 10]}]
    for index in (2, 2, 4):
        service.handle_message(i1_message(index, peca), video.before_detection)
    service.handle_message(i1_message(1, peca, session_id=str(uuid4())), video.before_detection)
    service.handle_message(i1_message(50, peca), video.before_detection)  # P4 repetindo: 50 % 6 = 2
    assert [crop.getpixel((0, 0))[0] for crop in crops] == [2, 2, 4, 1, 2]
    assert captures[0].reads == [2, 4] and len(captures) == 4 and captures[0].released
    assert video.length == 6 and captures[-1].reads == [2]
    assert transport.events[-1]["payload"]["frame_index"] == 50
    assert len(transport.events) == 5 and service.stats["skipped"] == 0


def test_video_mode_with_real_opencv_file(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "linha.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for index in range(5):
        writer.write(np.full((48, 64, 3), index * 50, dtype=np.uint8))
    writer.release()
    service, transport, crops = make_service()
    video = VideoFrames(path, service.correlator)
    service.handle_message(i1_message(3, [{"detection_id": 0, "class": "peca", "confidence": .9,
                                           "bbox": [8, 8, 40, 40]}]), video.before_detection)
    video.close()
    assert crops[0].size == (32, 32) and abs(crops[0].getpixel((5, 5))[0] - 150) < 12
    assert transport.events[0]["payload"]["frame_index"] == 3


def test_correlator_can_ignore_captured_at_from_another_clock():
    from src.runtime import Detection, Frame
    strict, loose = FrameCorrelator(), FrameCorrelator(match_captured_at=False)
    for correlator in (strict, loose):
        correlator.add(Frame("cam", SESSION, 0, "2026-12-02T10:00:00.001Z", BGRImage(synthetic_frame(0))))
    detection = Detection("cam", SESSION, 0, 0, "2026-12-02T10:00:00.000Z", [0, 0, 2, 2])
    with pytest.raises(ValueError, match="captured_at"):
        strict.crop(detection)
    assert loose.crop(detection).size == (2, 2)


def test_cli_wires_env_video_mode_and_dry_run(monkeypatch, capsys):
    from scripts import serve
    stop_holder = {}
    # caixa centralizada no quadro de 64 px: passa pelo portão de centro, ligado por padrão
    peca = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [27, 10, 37, 30]}]
    infer = lambda crop: SimpleNamespace(result="CONFORMING", confidence=.9, similarity=.9, defect_class=None)
    monkeypatch.setattr(serve, "load_taxonomy", lambda *a, **k: Taxonomy())
    monkeypatch.setattr("scripts.replay.load_pipeline", lambda args, taxonomy: SimpleNamespace(infer=infer))
    readers = []
    monkeypatch.setattr(serve, "read_shm", lambda service, stop, packets, retry_s: readers.append(retry_s))
    monkeypatch.setattr(serve, "VideoFrames", lambda path, correlator: VideoFrames(
        path, correlator, capture_factory=FakeCapture))

    class Consumer(FakeConsumer):
        def close(self): stop_holder["closed"] = True

    def consumer_for(args, broker_url):
        assert (args.input_topic, args.group_id, broker_url) == ("ods.i1.detections", "VER-1-I8-Servico", "k:9093")
        stop = threading.Event()
        # quadro 4 com a caixa já se afastando do centro: o portão libera a do quadro 3
        consumer = Consumer([i1_message(3, peca), i1_message(4, [dict(peca[0], bbox=[29, 10, 39, 30])])], stop)
        original = serve.run
        monkeypatch.setattr(serve, "run", lambda service, _, __, before: original(service, consumer, stop, before))
        return consumer
    monkeypatch.setattr(serve, "consumer_for", consumer_for)
    for name, value in {"KAFKA_BROKER_URL": "k:9093", "I8_NORMAL_MODEL": "n.json", "I8_CLASSIFIER": "c.json",
                        "I8_POLICY": "p.json", "I8_TAXONOMY": "t.json", "I8_TAXONOMY_DESCRIPTOR": "d.json",
                        "I8_ARTIFACT_VERSION": "composition-teste", "I8_VIDEO": "VER1.mp4",
                        "I8_DRY_RUN": "1"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("KAFKA_TOPIC", raising=False)
    serve.main([])
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    events = [line["event"] for line in lines]
    assert events[0] == "servico_iniciado" and events[-1] == "servico_encerrado"
    generated = next(line for line in lines if line["event"] == "evento_dry_run")["message"]
    assert not list(b1_validator("I8/pieceAnalysisEvent.schema.json").iter_errors(generated))
    assert generated["payload"]["frame_index"] == 3 and stop_holder["closed"]
    assert readers == [10.0]  # SHM do P4 ligado também com o vídeo de reserva


def test_source_filter_accepts_the_short_name_published_by_i1():
    from src.service import same_source
    assert same_source("VER1", "VER1-esteira") and same_source("VER1-esteira", "VER1")
    assert same_source("VER1-esteira", "VER1-esteira")
    assert not same_source("VER10", "VER1-esteira") and not same_source("VER3", "VER1")
    peca = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [0, 0, 10, 10]}]
    assert detections_from_message(i1_message(0, peca, source_id="VER1"),
                                   classes={"peca"}, source_id="VER1-esteira")[0].source_id == "VER1"


def test_p4_frame_wins_over_video_and_p4_source_name_is_accepted():
    captures = []
    service, transport, crops = make_service(source_id="VER1-esteira")
    video = VideoFrames("VER1.mp4", service.correlator,
                        capture_factory=lambda path: captures.append(FakeCapture(path)) or captures[-1])
    image = synthetic_frame(77)
    service.add_frame(frame_from_p4r1(p4r1_packet(3, image, source_id="file_VER1-i8")))
    peca = [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": [0, 0, 10, 10]}]
    service.handle_message(i1_message(3, peca, source_id="file_VER1-i8"), video.before_detection)
    assert crops[0].getpixel((0, 0))[0] == 77 and captures == []      # quadro do P4, vídeo intocado
    assert transport.events[0]["source_id"] == "file_VER1-i8"
    assert service.handle_message(i1_message(4, peca, source_id="outra"), video.before_detection) == []
