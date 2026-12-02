# Sprint 4 — modelo real do I8, vídeo VER1 e gabarito

Data: 02/12/2026. Branch `feat/sprint4-modelo-real`.

## Dados

| Fonte | Conteúdo | Uso |
|---|---|---|
| `dataset/real/fotos/` | 20 fotos de caixas de papelão (17 caixas físicas `P01`–`P17`) | treino, calibração e teste, separados por caixa |
| `dataset/real/VER1/VER1.mp4` | vídeo de esteira, 10 s, 24 fps, 1280x720, 7 caixas | recortes por caixa (`dataset/real/video/`) e vídeo de teste da aplicação A1 |
| `dataset/real/manifest.csv` | 162 amostras; `piece_id` = caixa física; uma sessão por caixa | validado por `scripts.prepare_dataset` |
| `dataset/real/proveniencia.json` | origem, responsável pelos rótulos, licença (**a confirmar**) | — |

**Rótulos:** propostos por inspeção visual e **pendentes de revisão humana da VER-1**. Classes da taxonomia `defects-a1-1.0.0`: `AMASSADO`, `FURADO`, `FURADO_AMASSADO`; demais caixas `CONFORMING`. Não há exemplo de `ANOMALY` (defeito desconhecido).

Split por caixa física (nenhuma caixa em dois splits): treino `P01 P02 P04 P05 P06 P08 P10 P12 P13` + vídeo `T0 T1`; calibração `P03 P07 P11 P14 P15 P16` + vídeo `T2 T3`; teste `P09 P17` + vídeo `T4 T5 T6`.

## Gabarito do vídeo VER1

Caixas na ordem em que passam (quadros a 24 fps; `t = quadro / 24`):

| Caixa | Quadros | Tempo (s) | Descrição | Resultado esperado |
|---|---|---|---|---|
| T0 | 0–53 | 0,0–2,2 | caixa parda com etiqueta, íntegra | CONFORMING |
| T1 | 32–102 | 1,3–4,3 | rasgo grande na tampa, deformada | NON_CONFORMING / FURADO_AMASSADO |
| T2 | 64–133 | 2,7–5,5 | caixa "DURU" com furo e canto amassado | NON_CONFORMING / FURADO_AMASSADO |
| T3 | 100–205 | 4,2–8,5 | caixa branca "VIKO", íntegra | CONFORMING |
| T4 | 132–207 | 5,5–8,6 | amassada, com rasgo lateral | NON_CONFORMING / FURADO_AMASSADO |
| T5 | 169–239 | 7,0–10,0 | caixa parda com símbolos, íntegra | CONFORMING |
| T6 | 214–239 | 8,9–10,0 | vários furos e rasgos | NON_CONFORMING / FURADO_AMASSADO |

Arquivos: `reports/sprint4-001/video/gabarito_caixas.json` (quadros por caixa) e `trilhas.json` (bbox por quadro).

## Modelo

- Extrator: ResNet18 `IMAGENET1K_V1` (o mesmo do P2; pacote ONNX gerado por `scripts.export_p2_extractor`, versão `i8-resnet18-sprint4-001`, SHA-256 `7fed8809…66b1`, 42,6 MB — vai para o registro B5, não para o Git).
- **Similaridade com o normal: novo método `logistic_conformity`** — probabilidade de "conforme" por regressão logística sobre os embeddings normalizados, treinada com conformes e defeitos do split de treino. Motivo, medido no próprio conjunto:
  - `std_euclidean` (histórico) e `knn_cosine` medem aparência (cor, estampa, ambiente): caixas defeituosas do vídeo ficaram mais "parecidas com o normal" do que caixas conformes das fotos; a calibração falhava ou aprovava defeitos;
  - PatchCore (patches layer2+layer3) marca estampa nova (logo, símbolos) como anomalia: AUC 0,03 no teste;
  - `logistic_conformity` com o extrator do I8: AUC 0,963 na calibração e 1,0 no teste (vídeo).
- Classificador de defeitos conhecidos e política: os existentes (`train_classifier`, `calibrate_policy`), sem mudança.
- Artefatos: `models/normal_caixa_papelao_normal-sprint4-001.json`, `models/classifier-caixa_papelao-sprint4-001.json`, `models/policy-caixa_papelao-sprint4-001.json` (`policy-1.0.0`: `conforming_similarity` 0,497, `anomaly_similarity` 0,074, `known_confidence` 0,8, margem 0,05; **provisória**, sem ANOMALY rotulada).

Reprodução (raiz do repo, com Torch): `bash scripts/sprint4/treinar.sh <caminho>/defects-a1-1.0.0`.

## Resultados

**Teste (caixas nunca vistas, 59 amostras)** — `reports/sprint4-001/evaluation.json`:

| Esperado \ previsto | CONFORMING | NON_CONFORMING | UNCERTAIN |
|---|---|---|---|
| CONFORMING (24) | 24 | 0 | 0 |
| NON_CONFORMING (35) | 0 | 34 | 1 |

`FURADO_AMASSADO` 34/34; a única foto `AMASSADO` do teste foi classificada como `FURADO_AMASSADO`. Nenhum defeito aprovado como conforme.

**Vídeo VER1 inteiro pelo replay do I8** (236 detecções, 1 a cada 2 quadros; detecções do detector local no lugar do I1) — `reports/sprint4-001/video/avaliacao_video.json`: **7 de 7 caixas corretas** por maioria; 91,1% das detecções corretas; 9 com dúvida. Os erros se concentram em caixas cortadas na borda do quadro. As caixas T0 e T1 estão no treino; T4, T5 e T6 são do teste e acertaram.

**Latência por peça (CPU do notebook, 20 repetições)** — `reports/sprint4-001/benchmark-cpu.json`: média 33,8 ms, p95 37,4 ms (extração 29,9 ms). Falta a medida na Jetson.

## Limitações

- Conjunto pequeno (17 caixas nas fotos, 7 no vídeo); rótulos ainda não revisados; licença das imagens a confirmar.
- Sem `ANOMALY` rotulada: a fronteira de anomalia é heurística.
- `AMASSADO` e `FURADO` têm poucos exemplos; a classe do defeito é confiável só para `FURADO_AMASSADO`.
- O detector local (`scripts/sprint4/detectar.py`, cor + rastreio) substitui o I1 só no preparo de dados e no replay; na homologação as caixas vêm do I1 (modelo `peca` da MOD-1), que ainda não foi testado neste vídeo.

## Ferramentas (`scripts/sprint4/`)

`detectar.py` e `rastrear.py` (caixas por quadro e trilhas), `montar_dataset.py` (manifesto e recortes), `treinar.sh`, `entrada_replay.py` e `avaliar_video.py` (replay e comparação com o gabarito), `calibrar_triagem.py` (limiares da triagem do A1), `experimento.py` e `experimento2.py` (comparação dos métodos de similaridade). Os scripts de vídeo recebem uma pasta de trabalho com os quadros extraídos por `ffmpeg -i dataset/real/VER1/VER1.mp4 <pasta>/quadros/f%03d.png`.
