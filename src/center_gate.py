"""Uma análise por caixa, quando ela passa pelo centro do quadro.

O I1 detecta a mesma caixa em dezenas de quadros seguidos, inclusive entrando e saindo
pela borda. Analisar todas gera inspeções repetidas no A1, com caixas cortadas, e uma
fila que o I8 não vence na CPU. O portão segue cada caixa entre quadros (sobreposição
com a posição anterior) e libera só a primeira detecção dela com o centro na faixa
central e sem encostar na borda.
"""


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


class CenterGate:
    """band: meia largura da faixa central, em fração da largura do quadro (0,10 = centro ±10%).
    edge: margem da borda, em fração da largura, que a caixa não pode tocar.
    max_gap: quadros sem ver a caixa até esquecê-la; min_iou: sobreposição para ser a mesma caixa."""

    def __init__(self, band=0.10, edge=0.02, max_gap=8, min_iou=0.3):
        if not 0 < band <= 0.5 or not 0 <= edge < 0.5:
            raise ValueError("band deve estar em (0; 0,5] e edge em [0; 0,5)")
        self.band, self.edge, self.max_gap, self.min_iou = band, edge, max_gap, min_iou
        self.tracks = {}  # (source_id, session_id) -> [{"frame", "bbox", "done"}]

    def accept(self, key, frame_index, bbox, width):
        """True só na primeira vez que esta caixa aparece centralizada e inteira."""
        tracks = [t for t in self.tracks.get(key, []) if 0 <= frame_index - t["frame"] <= self.max_gap]
        best = max(tracks, key=lambda t: iou(t["bbox"], bbox), default=None)
        if best is None or best["frame"] == frame_index or iou(best["bbox"], bbox) < self.min_iou:
            best = {"frame": frame_index, "bbox": bbox, "done": False}
            tracks.append(best)
        best["frame"], best["bbox"] = frame_index, bbox
        self.tracks[key] = tracks
        x1, _, x2, _ = bbox
        margin = self.edge * width
        centered = abs((x1 + x2) / 2 - width / 2) <= self.band * width
        if best["done"] or not centered or x1 <= margin or x2 >= width - margin:
            return False
        best["done"] = True
        return True
