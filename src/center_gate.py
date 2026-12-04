"""Uma análise por caixa, no quadro em que ela passa mais perto do centro.

O I1 detecta a mesma caixa em dezenas de quadros seguidos, inclusive entrando e saindo
pela borda. Analisar todas gera inspeções repetidas no A1, com caixas cortadas, e uma
fila que o I8 não vence na CPU. O portão segue cada caixa entre quadros (sobreposição
com a posição anterior) e, enquanto ela está inteira na faixa central, guarda a detecção
mais próxima do centro. Libera essa detecção quando a caixa passa do centro (começa a se
afastar), sai da faixa ou some por mais de max_gap quadros. O quadro dela ainda está no
buffer do I8, poucos quadros atrás.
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
    max_gap: quadros sem ver a caixa até liberá-la e esquecê-la.
    min_iou: sobreposição com a posição anterior para ser a mesma caixa; 0,5 separa a última
    caixa do vídeo da primeira quando o P4 recomeça o laço."""

    def __init__(self, band=0.10, edge=0.02, max_gap=8, min_iou=0.5):
        if not 0 < band <= 0.5 or not 0 <= edge < 0.5:
            raise ValueError("band deve estar em (0; 0,5] e edge em [0; 0,5)")
        self.band, self.edge, self.max_gap, self.min_iou = band, edge, max_gap, min_iou
        self.tracks = {}  # chave -> [{"frame", "bbox", "best": (distância, detecção) | None, "done"}]

    def accept(self, key, detection, width):
        """Recebe a detecção (com frame_index e bbox) e devolve a lista das que devem ser
        analisadas agora: no máximo uma por caixa, a mais centralizada dela."""
        frame, bbox = detection.frame_index, detection.bbox
        ready, tracks = [], []
        for t in self.tracks.get(key, []):
            if 0 <= frame - t["frame"] <= self.max_gap:
                tracks.append(t)
            elif t["best"] and not t["done"]:
                ready.append(t["best"][1])  # caixa sumiu: libera a melhor que teve
        best = max(tracks, key=lambda t: iou(t["bbox"], bbox), default=None)
        if best is None or best["frame"] == frame or iou(best["bbox"], bbox) < self.min_iou:
            best = {"frame": frame, "bbox": bbox, "best": None, "done": False}
            tracks.append(best)
        best["frame"], best["bbox"] = frame, bbox
        self.tracks[key] = tracks
        if best["done"]:
            return ready
        x1, _, x2, _ = bbox
        margin = self.edge * width
        distance = abs((x1 + x2) / 2 - width / 2)
        if distance <= self.band * width and x1 > margin and x2 < width - margin:
            if best["best"] is None or distance <= best["best"][0]:
                best["best"] = (distance, detection)  # ainda se aproximando do centro
                return ready
        if best["best"] is not None:  # passou do centro ou saiu da faixa
            best["done"] = True
            ready.append(best["best"][1])
        return ready
