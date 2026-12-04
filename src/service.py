"""Sprint 4: serviço contínuo I1 + P4 -> ods.i8.piece_analysis.

Lê ods.i1.detections (Kafka), guarda os quadros recentes do P4 (memória
compartilhada P4R1 ou arquivo de vídeo) no FrameCorrelator, recorta cada bbox,
roda a inferência existente e publica um evento por detecção, repassando
detection_id, frame_index, bbox, captured_at e session_id da detecção.
Sem import de Torch, OpenCV, GStreamer ou Kafka no topo: os testes usam dublês.
"""
from datetime import datetime, timezone
import json
import struct

import numpy as np
from PIL import Image

from src.runtime import Detection, Frame, FrameCorrelator, ReplayRuntime

I1_SCHEMA = "ods.i1.detections"
P4R1_REQUIRED = ("source_id", "session_id", "frame_id", "width", "height", "format", "data_size")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log(event, **fields):
    """Uma linha JSON por ocorrência na saída padrão: horário UTC, message_id e erro quando houver."""
    line = {"ts": utc_now(), "component": "I8", "event": event}
    line.update((key, value) for key, value in fields.items() if value is not None)
    print(json.dumps(line, ensure_ascii=False, default=str), flush=True)


class BGRImage:
    """Quadro BGR8 mantido sem conversão; só o recorte vira imagem PIL RGB."""

    def __init__(self, array):
        if array.ndim != 3 or array.shape[2] != 3:
            raise ValueError("quadro BGR deve ter forma (altura, largura, 3)")
        self.array = array
        self.size = (array.shape[1], array.shape[0])

    def crop(self, box):
        x_min, y_min, x_max, y_max = box
        return Image.fromarray(np.ascontiguousarray(self.array[y_min:y_max, x_min:x_max, ::-1]))


def parse_p4r1(packet):
    """Cabeçalho P4R1 do P4 (src/shm_protocol.py): b"P4R1" + tamanho !I + JSON + bytes."""
    if len(packet) < 8 or packet[:4] != b"P4R1":
        raise ValueError("P4R1: identificador inválido ou cabeçalho incompleto")
    size = struct.unpack("!I", packet[4:8])[0]
    start = 8 + size
    if size == 0 or start > len(packet):
        raise ValueError("P4R1: cabeçalho JSON incompleto")
    header = json.loads(packet[8:start].decode("utf-8"))
    if not isinstance(header, dict) or any(key not in header for key in P4R1_REQUIRED):
        raise ValueError("P4R1: campos obrigatórios ausentes no cabeçalho")
    for key in ("width", "height", "data_size"):
        if type(header[key]) is not int or header[key] <= 0:
            raise ValueError(f"P4R1: {key} deve ser inteiro positivo")
    if len(packet) - start != header["data_size"]:
        raise ValueError("P4R1: tamanho dos dados difere do declarado")
    return header, packet[start:]


def frame_from_p4r1(packet, clock=utc_now):
    header, data = parse_p4r1(packet)
    # shortcut: só BGR8/BGR (modo vídeo do P4); RG10 das câmeras exige demosaico como o I1 faz.
    if header["format"] not in ("BGR8", "BGR"):
        raise ValueError(f"P4R1: formato {header['format']!r} não suportado pelo I8")
    width, height = header["width"], header["height"]
    if len(data) != width * height * 3:
        raise ValueError("P4R1: bytes incompatíveis com largura x altura x 3")
    image = BGRImage(np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3))
    # captured_at do quadro não é usado na correlação (match_captured_at=False).
    return Frame(header["source_id"], header["session_id"], header["frame_id"], clock(), image)


def same_source(a, b):
    """O I1 publica o source_id que recebe do P4 ("VER1"), e a inf_a1 configura "VER1-esteira":
    os dois nomes são a mesma câmera quando um é o outro seguido de "-"."""
    return a == b or a.startswith(b + "-") or b.startswith(a + "-")


def detections_from_message(message, *, classes, source_id=None):
    """Detecções de peça/caixa de uma mensagem ods.i1.detections; outras classes ficam de fora."""
    if not isinstance(message, dict) or message.get("schema") != I1_SCHEMA:
        raise ValueError("mensagem não é ods.i1.detections")
    if source_id and not same_source(str(message.get("source_id")), source_id):
        return []
    payload = message["payload"]
    return [Detection(message["source_id"], message["session_id"], payload["frame_index"],
                      item["detection_id"], message["captured_at"], list(item["bbox"]))
            for item in payload["detections"] if item.get("class") in classes]


class PieceAnalysisService:
    """Correlaciona detecções e quadros e publica um evento validado por detecção."""

    def __init__(self, *, infer, publisher, artifact_version, schema_version, classes,
                 source_id=None, frame_stride=1, correlator=None, gate=None, clock=utc_now):
        if type(frame_stride) is not int or frame_stride < 1:
            raise ValueError("frame_stride deve ser inteiro >= 1")
        self.runtime = ReplayRuntime(infer)
        self.publisher, self.artifact_version = publisher, artifact_version
        self.schema_version, self.classes = schema_version, frozenset(classes)
        self.source_id, self.frame_stride, self.clock = source_id, frame_stride, clock
        self.correlator = correlator or FrameCorrelator(match_captured_at=False)
        self.gate = gate  # CenterGate: uma análise por caixa, centralizada; None analisa todas
        self.sequences = {}
        self.stats = {"published": 0, "skipped": 0, "gated": 0}
        self.p4_sources = set()  # source_id vistos no SHM do P4

    def add_frame(self, frame):
        self.p4_sources.add(frame.source_id)
        self.correlator.add(frame)

    def handle_message(self, message, before_detection=None):
        """Processa uma mensagem I1. Erros por detecção são registrados e descartados;
        falha de entrega Kafka (DeliveryError) sobe e encerra o serviço."""
        i1_id = message.get("message_id") if isinstance(message, dict) else None
        try:
            # Câmera vista no P4 é aceita com o nome que o P4 dá a ela, como o I1 publica
            source = None if message.get("source_id") in self.p4_sources else self.source_id
            detections = detections_from_message(message, classes=self.classes, source_id=source)
        except (KeyError, TypeError, ValueError) as exc:
            log("i1_mensagem_ignorada", i1_message_id=i1_id, error=f"{type(exc).__name__}: {exc}")
            return []
        events = []
        width = message["payload"].get("image_width")
        for seen in detections:
            if seen.frame_index % self.frame_stride:
                continue
            chosen = [seen]
            if self.gate and width:
                # O portão pode liberar uma detecção de quadros atrás (a mais centralizada da caixa)
                chosen = self.gate.accept((seen.source_id, seen.session_id), seen, width)
                self.stats["gated"] += 1 - len(chosen)  # no total: detecções vistas - analisadas
            for detection in chosen:
                try:
                    if before_detection:
                        before_detection(detection)
                    result = self.runtime.execute(detection, self.correlator)
                    events.append(self._publish(detection, result, i1_id))
                except (LookupError, ValueError) as exc:
                    self.stats["skipped"] += 1
                    log("deteccao_descartada", i1_message_id=i1_id, source_id=detection.source_id,
                        frame_index=detection.frame_index, detection_id=detection.detection_id,
                        error=f"{type(exc).__name__}: {exc}")
        return events

    def _publish(self, detection, result, i1_id):
        session = detection.session_id
        sequence = self.sequences.get(session, 0)
        times = {"schema_version": self.schema_version}
        if self.schema_version == "2.0":
            times["occurred_at"] = self.clock()
        event = self.publisher.build(
            source_id=detection.source_id, session_id=session, sequence=sequence,
            captured_at=detection.captured_at, artifact_version=self.artifact_version,
            frame_index=detection.frame_index, detection_id=detection.detection_id,
            bbox=detection.bbox, result=result.result, confidence=result.confidence,
            similarity=result.similarity, defect_class=result.defect_class, **times)
        self.publisher.publish_event(event)
        self.sequences[session] = sequence + 1
        self.stats["published"] += 1
        delivery = getattr(self.publisher.transport, "last_delivery", None) or {}
        log("evento_publicado", message_id=event["message_id"], i1_message_id=i1_id,
            topic=delivery.get("topic", event["schema"]), offset=delivery.get("offset"),
            source_id=detection.source_id, frame_index=detection.frame_index,
            detection_id=detection.detection_id, result=result.result)
        return event


def gst_packets(socket_path, timeout_s=1.0):
    """Pacotes P4R1 do shmsink do P4 (mesma pipeline do I1/P4: shmsrc -> appsink)."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    pipeline = Gst.parse_launch(
        f'shmsrc socket-path="{socket_path}" is-live=true do-timestamp=true ! '
        "application/x-ods-frame,version=1 ! appsink name=i8_sink sync=false max-buffers=1 drop=true")
    sink, bus = pipeline.get_by_name("i8_sink"), pipeline.get_bus()
    if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
        pipeline.set_state(Gst.State.NULL)
        raise RuntimeError(f"não foi possível abrir o SHM do P4 em {socket_path}")
    try:
        while True:
            sample = sink.emit("try-pull-sample", int(timeout_s * Gst.SECOND))
            if sample is None:
                message = bus.timed_pop_filtered(0, Gst.MessageType.ERROR | Gst.MessageType.EOS)
                if message is not None and message.type == Gst.MessageType.ERROR:
                    raise RuntimeError(f"GStreamer: {message.parse_error()[0]}")
                if message is not None:
                    return
                continue
            buffer = sample.get_buffer()
            ok, mapped = buffer.map(Gst.MapFlags.READ)
            if not ok:
                raise RuntimeError("não foi possível mapear o buffer do P4")
            try:
                yield bytes(mapped.data)
            finally:
                buffer.unmap(mapped)
    finally:
        pipeline.set_state(Gst.State.NULL)


def read_shm(service, stop, packets, retry_s=1.0):
    """Laço da thread leitora: P4 fechou ou ainda não subiu -> registra e tenta de novo."""
    while not stop.is_set():
        try:
            for packet in packets():
                if stop.is_set():
                    return
                try:
                    service.add_frame(frame_from_p4r1(packet))
                except ValueError as exc:
                    log("quadro_p4_invalido", error=str(exc))
            log("p4_shm_encerrado")
        except Exception as exc:  # GLib/GStreamer: reconectar em vez de derrubar o serviço
            log("p4_shm_indisponivel", error=f"{type(exc).__name__}: {exc}")
        stop.wait(retry_s)


class VideoFrames:
    """Reserva do P4: lê o mesmo vídeo do I1 e entrega o quadro pedido pela detecção
    quando o P4 não entregou esse quadro (I1 lendo o arquivo, ou SHM fora do container).

    O I1 em modo arquivo numera os quadros lidos a partir de 0; aqui a contagem é a
    mesma. Quadros anteriores ao pedido são só avançados (grab), sem decodificar.
    O P4 repete o vídeo sem zerar a contagem: passado o fim, o quadro N é o N % duração.
    """

    def __init__(self, path, correlator, capture_factory=None):
        if capture_factory is None:
            import cv2
            capture_factory = cv2.VideoCapture
        self.path, self.correlator, self.capture_factory = str(path), correlator, capture_factory
        self.capture, self.key, self.next_index, self.length = None, None, 0, None

    def _open(self, key):
        if self.capture is not None:
            self.capture.release()
        self.capture = self.capture_factory(self.path)
        if not self.capture.isOpened():
            raise RuntimeError(f"não foi possível abrir o vídeo {self.path}")
        self.key, self.next_index = key, 0

    def before_detection(self, detection):
        try:
            self.correlator.get(detection)
            return  # o quadro já veio do P4
        except LookupError:
            pass
        key = (detection.source_id, detection.session_id)
        target = detection.frame_index % self.length if self.length else detection.frame_index
        if self.capture is None or key != self.key or target < self.next_index:
            # shortcut: voltar no vídeo reabre o arquivo (o portão pede quadros poucos atrás); basta
            # para a reserva e para o replay do P3, com poucas análises por sessão.
            self._open(key)
        while self.next_index <= target:
            if self.next_index < target:
                ok, image = self.capture.grab(), None
            else:
                ok, image = self.capture.read()
            if not ok:
                if self.length is None and self.next_index:
                    self.length = self.next_index  # fim do vídeo: daqui em diante, N % duração
                    self._open(key)
                    return self.before_detection(detection)
                return  # vídeo vazio: o correlator responde FrameMissing
            if image is not None:
                self.correlator.add(Frame(detection.source_id, detection.session_id,
                                          detection.frame_index, detection.captured_at, BGRImage(image)))
            self.next_index += 1

    def close(self):
        if self.capture is not None:
            self.capture.release()


def run(service, consumer, stop, before_detection=None, poll_timeout=1.0):
    """Laço principal: uma mensagem I1 por vez, na ordem do Kafka."""
    while not stop.is_set():
        record = consumer.poll(poll_timeout)
        if record is None:
            continue
        if record.error():
            log("kafka_erro", error=str(record.error()))
            continue
        try:
            message = json.loads(record.value().decode("utf-8"))
        except (ValueError, AttributeError) as exc:
            log("i1_mensagem_ignorada", error=f"JSON inválido: {exc}", offset=record.offset())
            continue
        service.handle_message(message, before_detection)
