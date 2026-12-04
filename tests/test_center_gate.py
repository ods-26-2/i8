import pytest

from src.center_gate import CenterGate
from test_service import frame_from_p4r1, i1_message, make_service, p4r1_packet, synthetic_frame

W = 1280


def passes(gate, frames, key=("cam", "s1")):
    """Caixa de 400 px andando 25 px por quadro da direita para a esquerda."""
    return [f for f in frames if gate.accept(key, f, [1000 - 25 * f, 200, 1400 - 25 * f, 500], W)]


def test_one_shot_per_box_only_when_centered():
    gate = CenterGate()
    fired = passes(gate, range(60))
    assert len(fired) == 1
    f = fired[0]
    assert abs((2400 - 50 * f) / 2 - W / 2) <= 0.10 * W   # centro dentro da faixa


def test_box_touching_edge_never_fires():
    gate = CenterGate(band=0.5)
    assert not gate.accept(("cam", "s1"), 0, [0, 100, 500, 400], W)       # encostada na esquerda
    assert not gate.accept(("cam", "s1"), 0, [800, 100, W, 400], W)       # encostada na direita


def test_next_box_and_other_session_fire_again():
    gate = CenterGate()
    assert len(passes(gate, range(60))) == 1
    later = [gate.accept(("cam", "s1"), f, [1000 - 25 * (f - 80), 200, 1400 - 25 * (f - 80), 500], W)
             for f in range(80, 140)]
    assert sum(later) == 1                                                  # outra caixa, depois do gap
    assert len(passes(gate, range(60), key=("cam", "s2"))) == 1            # outra sessão


def test_two_boxes_in_the_same_frame_are_tracked_apart():
    gate = CenterGate(band=0.4)
    left, right = [300, 200, 600, 500], [700, 200, 1000, 500]
    assert gate.accept("k", 0, left, W) and gate.accept("k", 0, right, W)
    assert not gate.accept("k", 1, [280, 200, 580, 500], W)


def test_invalid_parameters():
    with pytest.raises(ValueError):
        CenterGate(band=0)


def test_service_publishes_one_event_per_box():
    service, transport, _ = make_service(gate=CenterGate())
    for f in range(8):
        service.add_frame(frame_from_p4r1(p4r1_packet(f, synthetic_frame(f))))
    # quadro de 64 px: caixa de 20 px andando 4 px por quadro a partir da borda direita
    for f in range(8):
        box = [44 - 4 * f, 10, 64 - 4 * f, 30]
        service.handle_message(i1_message(f, [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": box}]))
    assert len(transport.events) == 1 and service.stats["gated"] == 7
    x1, _, x2, _ = transport.events[0]["payload"]["bbox"]
    assert abs((x1 + x2) / 2 - 32) <= 6.4
