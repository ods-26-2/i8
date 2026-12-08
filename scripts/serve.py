"""Serviço contínuo do I8: ods.i1.detections + quadros do P4 -> ods.i8.piece_analysis.

Cada opção tem variável de ambiente equivalente (entre parênteses na ajuda).
"""
import argparse
from contextlib import ExitStack, nullcontext
import os
from pathlib import Path
import signal
import threading
import uuid

from src.i1_request import I1Requester
from src.kafka_transport import KafkaSettings, KafkaTransport
from src.publisher import EventPublisher
from src.center_gate import CenterGate
from src.runtime import FrameCorrelator
from src.service import PieceAnalysisService, VideoFrames, gst_packets, log, read_shm, run
from src.taxonomy import load_taxonomy

ARTIFACTS = {"normal-model": "I8_NORMAL_MODEL", "classifier": "I8_CLASSIFIER", "policy": "I8_POLICY",
             "taxonomy": "I8_TAXONOMY", "taxonomy-descriptor": "I8_TAXONOMY_DESCRIPTOR"}


def env(name, default=None):
    return os.environ.get(name) or default


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name, variable in ARTIFACTS.items():
        parser.add_argument(f"--{name}", type=Path, default=env(variable),
                            required=env(variable) is None, help=f"({variable})")
    parser.add_argument("--taxonomy-version", default=env("I8_TAXONOMY_VERSION", "defects-a1-1.0.0"),
                        help="(I8_TAXONOMY_VERSION)")
    parser.add_argument("--artifact-version", default=env("I8_ARTIFACT_VERSION"),
                        required=env("I8_ARTIFACT_VERSION") is None,
                        help="versão do modelo efetivo publicada no evento (I8_ARTIFACT_VERSION)")
    parser.add_argument("--p2-engine", default=env("I8_P2_ENGINE"),
                        help="engine ResNet18 P2; exige P2_BACKEND (I8_P2_ENGINE)")
    parser.add_argument("--video", type=Path, default=env("I8_VIDEO"),
                        help="vídeo de reserva para quadros que não vieram do SHM do P4 (I8_VIDEO)")
    parser.add_argument("--shm-socket", default=env("I8_P4_SHM", "/tmp/p4_file_shm"),
                        help="socket do P4 (I8_P4_SHM)")
    parser.add_argument("--input-topic", default=env("I8_INPUT_TOPIC", "ods.i1.detections"),
                        help="(I8_INPUT_TOPIC)")
    parser.add_argument("--group-id", default=env("I8_GROUP_ID", "VER-1-I8-Servico"), help="(I8_GROUP_ID)")
    parser.add_argument("--classes", default=env("I8_I1_CLASSES", "peca"),
                        help="classes do I1 analisadas, separadas por vírgula (I8_I1_CLASSES)")
    parser.add_argument("--source-id", default=env("I8_SOURCE_ID"),
                        help="só detecções deste source_id; vazio = todas (I8_SOURCE_ID)")
    parser.add_argument("--frame-stride", type=int, default=int(env("I8_FRAME_STRIDE", "1")),
                        help="analisa só frame_index múltiplo deste valor (I8_FRAME_STRIDE)")
    parser.add_argument("--center-band", type=float, default=float(env("I8_CENTER_BAND", "0.10")),
                        help="analisa cada caixa uma vez, quando o centro dela fica a até esta fração da "
                             "largura do centro do quadro; 0 analisa todas as detecções (I8_CENTER_BAND)")
    parser.add_argument("--edge-margin", type=float, default=float(env("I8_EDGE_MARGIN", "0.02")),
                        help="ignora caixas a menos desta fração da largura da borda (I8_EDGE_MARGIN)")
    parser.add_argument("--frame-buffer", type=int, default=int(env("I8_FRAME_BUFFER", "32")),
                        help="quadros guardados em memória (I8_FRAME_BUFFER)")
    parser.add_argument("--frame-ttl", type=float, default=float(env("I8_FRAME_TTL_S", "5")),
                        help="segundos que um quadro fica no buffer (I8_FRAME_TTL_S)")
    parser.add_argument("--request-i1", action="store_true", default=env("I8_I1_REQUEST") == "1",
                        help="pede ao I1 o modelo da VER-1 (START/HEARTBEAT/STOP); só no teste da A1 (I8_I1_REQUEST=1)")
    parser.add_argument("--i1-squad", default=env("I8_I1_SQUAD", "VER1"), help="(I8_I1_SQUAD)")
    parser.add_argument("--i1-source", default=env("I8_I1_SOURCE"),
                        help="fonte pedida ao I1, ex.: shm ou /videos-p3/VER1.mp4 (I8_I1_SOURCE)")
    parser.add_argument("--i1-ttl", type=float, default=float(env("I8_I1_TTL_S", "60")), help="(I8_I1_TTL_S)")
    parser.add_argument("--i1-heartbeat", type=float, default=float(env("I8_I1_HEARTBEAT_S", "20")),
                        help="(I8_I1_HEARTBEAT_S)")
    parser.add_argument("--dry-run", action="store_true", default=env("I8_DRY_RUN") == "1",
                        help="gera e registra os eventos sem publicar no Kafka (I8_DRY_RUN=1)")
    return parser.parse_args(argv)


class DryRunTransport:
    """--dry-run: registra o evento completo no log em vez de publicar."""
    last_delivery = {"topic": "(dry-run)"}

    def publish(self, event):
        log("evento_dry_run", message_id=event["message_id"], message=event)


def consumer_for(args, broker_url):
    from confluent_kafka import Consumer

    # Tempo real: detecções antigas não têm mais quadro no buffer, então começa do fim.
    consumer = Consumer({"bootstrap.servers": broker_url, "group.id": args.group_id,
                         "client.id": "VER-1-I8-Servico", "auto.offset.reset": "latest",
                         "enable.auto.commit": True, "allow.auto.create.topics": False})
    consumer.subscribe([args.input_topic])
    return consumer


def main(argv=None):
    args = parse_args(argv)
    # KAFKA_BROKER_URL serve à leitura do I1 e à publicação; KAFKA_TOPIC escolhe o contrato.
    settings = KafkaSettings.from_env()
    taxonomy = load_taxonomy(args.taxonomy, args.taxonomy_descriptor, expected_version=args.taxonomy_version)
    from scripts.replay import load_pipeline  # importa Torch só aqui

    pipeline = load_pipeline(args, taxonomy)
    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stop.set())
    with ExitStack() as stack:
        close = getattr(getattr(pipeline, "extractor", None), "close", None)
        if close:
            stack.callback(close)
        transport = stack.enter_context(nullcontext(DryRunTransport()) if args.dry_run else KafkaTransport(settings))
        correlator = FrameCorrelator(args.frame_buffer, args.frame_ttl, match_captured_at=False)
        service = PieceAnalysisService(
            infer=pipeline.infer, publisher=EventPublisher(taxonomy, transport),
            artifact_version=args.artifact_version, schema_version=settings.schema_version,
            classes=[item.strip() for item in args.classes.split(",") if item.strip()],
            source_id=args.source_id, frame_stride=args.frame_stride, correlator=correlator,
            gate=CenterGate(args.center_band, args.edge_margin) if args.center_band > 0 else None)
        before_detection = None
        if args.video:
            video = VideoFrames(args.video, correlator)
            stack.callback(video.close)
            before_detection = video.before_detection
        # Como o I1: quadros do P4 pelo SHM, casados pelo cabeçalho P4R1. Com vídeo de reserva,
        # tenta reconectar a cada 10 s para não encher o log quando o socket não existe.
        reader = threading.Thread(target=read_shm, name="p4-shm", daemon=True,
                                  args=(service, stop, lambda: gst_packets(args.shm_socket),
                                        10.0 if args.video else 1.0))
        reader.start()
        consumer = consumer_for(args, settings.broker_url)
        stack.callback(consumer.close)
        if args.request_i1:
            from confluent_kafka import Producer

            requester = I1Requester(
                Producer({"bootstrap.servers": settings.broker_url, "client.id": "VER-1-I8-PedidoI1", "acks": "all"}),
                squad=args.i1_squad, ttl_seconds=args.i1_ttl, heartbeat_s=args.i1_heartbeat,
                source=args.i1_source, source_id=args.source_id, log=log)
            asking = requester.start(stop)
            stack.callback(lambda: asking.join(10))  # espera o STOP sair antes de fechar
        stack.callback(stop.set)
        log("servico_iniciado", message_id=str(uuid.uuid4()), input_topic=args.input_topic,
            output_topic="(dry-run)" if args.dry_run else settings.topic, schema_version=settings.schema_version,
            frames=args.shm_socket, video_reserva=str(args.video) if args.video else None, classes=args.classes,
            source_id=args.source_id, artifact_version=args.artifact_version, center_band=args.center_band,
            request_i1=args.request_i1)
        try:
            run(service, consumer, stop, before_detection)
        finally:
            log("servico_encerrado", **service.stats, evictions=correlator.evictions)


if __name__ == "__main__":
    main()
