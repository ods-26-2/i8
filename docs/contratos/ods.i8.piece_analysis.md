# `ods.i8.piece_analysis` — análise de peça publicada pelo I8

Contrato do tópico da Especificação de interfaces 1.0 (schema B1 `I8/pieceAnalysisEvent.schema.json`), com o envelope 6c que o I8 sempre preenche. Escrito em 03/12/2026 para a MOD-2 implementar `metric: "PIECE"` no S5.

## Quando é publicado

Uma mensagem por caixa física. O I1 detecta a mesma caixa (classe `peca`) em vários quadros enquanto ela passa pela câmera; o I8 segue a caixa entre quadros e, enquanto ela está inteira na faixa central do quadro (`I8_CENTER_BAND`, padrão ±10% da largura, sem encostar na borda: `I8_EDGE_MARGIN`), analisa só a detecção mais próxima do centro, liberada quando a caixa passa do centro, sai da faixa ou some. Uma caixa que não passa do centro antes de a sessão do I1 acabar não é analisada. Com `I8_CENTER_BAND=0`, volta a publicar uma mensagem por detecção em cada quadro processado (`I8_FRAME_STRIDE` reduz a frequência). Não há reanálise por comando: o I8 não volta a analisar uma detecção já publicada.

## Envelope

| Campo | Tipo | Sempre presente | Observação |
|---|---|---|---|
| `message_type` | `"event"` | sim | |
| `message_id` | UUID v4 | sim | Identifica a mensagem; use para deduplicar |
| `schema` | `"ods.i8.piece_analysis"` | sim | |
| `schema_version` | `"1.0"` | sim | O schema B1 não exige; o I8 envia mesmo assim |
| `producer` | `"I8"` | sim | |
| `published_at` | data-hora UTC com milissegundos (`2026-12-02T14:18:31.858Z`) | sim | Quando o I8 publicou |
| `captured_at` | data-hora UTC com milissegundos | sim | Captura do quadro (vem da detecção do I1) |
| `source_id` | string | sim | Câmera/estação, ex.: `cam-linha1`, `file_VER1`. **É o filtro de linha/estação:** não existe campo de linha separado |
| `session_id` | UUID | sim | Sessão de captura (repassada do I1/P4) |
| `sequence` | inteiro ≥ 0 | sim | Crescente por `session_id` no processo do I8; reinicia se o I8 reiniciar |
| `artifact_version` | string | sim | Versão do modelo do I8, ex.: `i8-sprint4-001` |

## Payload

| Campo | Tipo | Sempre presente | Observação |
|---|---|---|---|
| `frame_index` | inteiro ≥ 0 | sim | Quadro do I1/P4 |
| `detection_id` | inteiro ≥ 0 | sim | Repassado do I1; único dentro do quadro |
| `bbox` | 4 inteiros `[x_min, y_min, x_max, y_max]` | sim | Pixels do quadro |
| `result` | `CONFORMING`, `NON_CONFORMING`, `ANOMALY` ou `UNCERTAIN` | sim | |
| `defect_class` | `AMASSADO`, `FURADO` ou `FURADO_AMASSADO` | **só em `NON_CONFORMING`** | Nos outros resultados o campo **não aparece** (não é `null`) |
| `taxonomy_version` | string | sim | Hoje `defects-a1-1.0.0` (publicada pelo A1 em `ods.artifact.published`) |
| `confidence` | número 0–1 | sim | Confiança do resultado |
| `similarity` | número 0–1 | sim | Semelhança com uma caixa conforme (1 = igual às boas) |

## Identidade da peça

Não existe `piece_id`. A identidade de uma análise é `(source_id, session_id, frame_index, detection_id)`. Para contar **peças** (e não detecções), o S5 precisaria agrupar detecções da mesma caixa ao longo dos quadros; hoje não há id de rastreio no evento. Contar mensagens por `result` e `defect_class` dá a série por **detecção**.

## Exemplo real (serviço `i8-serve`)

```json
{
  "message_type": "event",
  "message_id": "599588d6-70b6-47b4-835e-8d2b4ae3e103",
  "schema": "ods.i8.piece_analysis",
  "schema_version": "1.0",
  "producer": "I8",
  "published_at": "2026-12-02T14:18:31.858Z",
  "captured_at": "2026-12-02T14:18:31.796Z",
  "source_id": "file_VER1",
  "session_id": "13c55349-f516-4b4e-9351-5ceab48940ae",
  "sequence": 0,
  "artifact_version": "i8-smoke-local",
  "payload": {
    "frame_index": 42,
    "detection_id": 3,
    "bbox": [400, 200, 800, 500],
    "result": "NON_CONFORMING",
    "taxonomy_version": "defects-a1-1.0.0",
    "confidence": 0.947,
    "similarity": 0.170,
    "defect_class": "AMASSADO"
  }
}
```

Um evento `CONFORMING` tem o mesmo formato, sem a chave `defect_class`.
