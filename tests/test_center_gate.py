from types import SimpleNamespace

import pytest

from src.center_gate import CenterGate
from test_service import frame_from_p4r1, i1_message, make_service, p4r1_packet, synthetic_frame

W = 1280


def det(frame, bbox):
    return SimpleNamespace(frame_index=frame, bbox=bbox)


def box_at(f, start=0):
    """Caixa de 400 px andando 25 px por quadro da direita para a esquerda."""
    x = 1000 - 25 * (f - start)
    return [x, 200, x + 400, 500]


def run(gate, frames, key=("cam", "s1"), start=0):
    return [d.frame_index for f in frames for d in gate.accept(key, det(f, box_at(f, start)), W)]


def center(f, start=0):
    x1, _, x2, _ = box_at(f, start)
    return (x1 + x2) / 2


def test_one_shot_per_box_at_the_most_centered_frame():
    fired = run(CenterGate(), range(60))
    assert len(fired) == 1
    best = min(range(60), key=lambda f: abs(center(f) - W / 2))
    assert fired == [best]


def test_box_touching_edge_never_fires():
    gate = CenterGate(band=0.5)
    assert run(gate, range(3), start=-40) == []                    # encostada na direita
    assert gate.accept("k", det(0, [0, 100, 500, 400]), W) == []   # encostada na esquerda
    assert gate.accept("k", det(1, [0, 100, 500, 400]), W) == []


def test_next_box_and_other_session_fire_again():
    gate = CenterGate()
    assert len(run(gate, range(60))) == 1
    assert len(run(gate, range(80, 140), start=80)) == 1          # outra caixa, depois do gap
    assert len(run(gate, range(60), key=("cam", "s2"))) == 1      # outra sessão


def test_box_that_stops_being_seen_is_released_with_its_best_frame():
    gate = CenterGate(max_gap=3)
    assert run(gate, range(18, 22)) == []                         # ainda se aproximando do centro
    assert run(gate, range(40, 41), start=40) == [21]             # sumiu: libera a melhor (quadro 21)


def test_loop_seam_does_not_merge_last_and_first_box():
    gate = CenterGate()
    last = [480, 215, 970, 551]                                   # última caixa do vídeo (quadro 239)
    first = [691, 206, 1186, 581]                                 # primeira caixa da volta seguinte
    assert gate.accept("k", det(239, last), W) == []
    assert gate.accept("k", det(240, first), W) == []
    assert len(gate.tracks["k"]) == 2


def test_invalid_parameters():
    with pytest.raises(ValueError):
        CenterGate(band=0)


def test_service_publishes_one_event_per_box_at_the_center():
    service, transport, _ = make_service(gate=CenterGate())
    for f in range(10):
        service.add_frame(frame_from_p4r1(p4r1_packet(f, synthetic_frame(f))))
    # quadro de 64 px: caixa de 20 px andando 4 px por quadro a partir da borda direita
    for f in range(10):
        box = [42 - 4 * f, 10, 62 - 4 * f, 30]
        service.handle_message(i1_message(f, [{"detection_id": 0, "class": "peca", "confidence": .9, "bbox": box}]))
    assert len(transport.events) == 1 and service.stats["gated"] == 9
    x1, _, x2, _ = transport.events[0]["payload"]["bbox"]
    assert abs((x1 + x2) / 2 - 32) <= 2
