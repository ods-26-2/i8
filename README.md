# I8 — Inferência e modelagem do normal (Sprint 3)

Para acompanhar a entrega do publisher, comece pelo
[resumo da atividade 06 e sua relação com a arquitetura](docs/sprints/atividade-06-resumo.md).
Para extração e similaridade, consulte o [resumo da atividade 10](docs/sprints/atividade-10-resumo.md).

Fluxo local reproduzível: manifesto → modelo normal e classificador → calibração
→ inferência → evento 6c validado. A execução real usa ResNet18 com pesos oficiais
`IMAGENET1K_V1`; testes podem injetar doubles explicitamente.

## Instalação

```powershell
uv sync --extra dev
uv build --wheel
```

O wheel inclui `preprocessing`, `feature_extractor`, `normal_model`, `src` e os
comandos instaláveis. Contratos e taxonomia podem ser importados sem importar
Torch: `import src.contracts, src.taxonomy`.

## Dataset e comandos

**Etapas 11–15 ainda bloqueadas para reprodução neste checkout:** não foram encontradas as 369 imagens, manifesto real ou previsões de calibração/teste. Os modelos e relatórios publicados são históricos. Consulte o [inventário, correções e roteiro exato](docs/evidencias/etapas-11-15/README.md); nenhum mock substitui os dados ausentes.

[`dataset/manifest.example.csv`](dataset/manifest.example.csv) documenta os
campos `product_id,image,label,piece_id,session_id,split`; `source_image` é
opcional para aumentos. Caminhos relativos são resolvidos a partir do manifesto.
O validador rejeita campos vazios, splits/rótulos inválidos, imagens ilegíveis,
peças ou sessões em splits diferentes e imagens duplicadas por SHA-256.

```powershell
uv run i8-prepare-dataset dataset/manifest.csv
uv run i8-build-normal --product produto_001 --images data/produto_001/train/normal --output models
uv run i8-train-classifier --manifest dataset/manifest.csv --taxonomy ..\a1\shared\artifacts\defect-taxonomy\defects-a1-1.0.0\content.json --taxonomy-descriptor ..\a1\shared\artifacts\defect-taxonomy\defects-a1-1.0.0\descriptor.json --taxonomy-version defects-a1-1.0.0 --product produto_001 --output models/classifier.json
uv run i8-calibrate --input calibration.jsonl --manifest dataset/manifest.csv --output models/policy.json --product produto_001 --normal-version normal-1.0.0 --classifier-version classifier-1.0.0 --taxonomy-version defects-a1-1.0.0
uv run i8-infer --image data/produto_001/test.jpg --normal-model models/normal_produto_001_normal-1.0.0.json --classifier models/classifier.json --policy models/policy.json --taxonomy ..\a1\shared\artifacts\defect-taxonomy\defects-a1-1.0.0\content.json --taxonomy-descriptor ..\a1\shared\artifacts\defect-taxonomy\defects-a1-1.0.0\descriptor.json --taxonomy-version defects-a1-1.0.0
uv run i8-replay --input replay.jsonl --output events.jsonl --normal-model models/normal.json --classifier models/classifier.json --policy models/policy.json --taxonomy taxonomy.json --taxonomy-descriptor descriptor.json --taxonomy-version defects-a1-1.0.0 --artifact-version composition-1.0.0
uv run i8-evaluate test-predictions.jsonl --output reports/evaluation.json
uv run i8-benchmark --image data/produto_001/test.jpg --repeat 10 --output reports/benchmark.json --normal-model models/normal.json --classifier models/classifier.json --policy models/policy.json --taxonomy taxonomy.json --taxonomy-descriptor descriptor.json --taxonomy-version defects-a1-1.0.0
uv run python -m pytest -q
```

O modo normal-only de `i8-infer` exige a opção explícita `--normal-only` e não
classifica defeitos conhecidos. O modo completo exige classificador e política.
Artefatos ausentes ou incompatíveis são erros, nunca defaults silenciosos.

## Modelo, política e contrato

O modelo normal usa exclusivamente amostras `CONFORMING` do split `train`. O
classificador é uma regressão softmax linear determinística sobre embeddings
ResNet18, treinada por gradiente descendente com semente e persistida com produto,
classes, ordem, dimensão, pesos e versão do pré-processamento. O softmax é apenas
confiança operacional do classificador conhecido; não prova ausência de anomalia
desconhecida.

A política é versionada e calibrada exclusivamente no split `calibration`. A
precedência é:

1. classe conhecida acima de `known_confidence` e fora da região normal:
   `NON_CONFORMING`;
2. similaridade acima de `conforming_similarity` com margem inclusiva:
   `CONFORMING`;
3. similaridade abaixo de `anomaly_similarity` com margem inclusiva:
   `ANOMALY`;
4. demais casos: `UNCERTAIN`.

`uncertain_margin` cria uma faixa de segurança junto aos limites; as fronteiras
sem margem são inclusivas nos limites configurados. `ANOMALY` é desvio detectado,
enquanto `UNCERTAIN` é abstenção por evidência ambígua.

**Sprint 4:** o tópico padrão de publicação passou a ser `ods.i8.piece_analysis`
(Especificação de interfaces 1.0), com mensagem válida no schema da B1
(`shared/schemas/b1/I8`, cópia de `ods-26-2/b1`). `KAFKA_TOPIC` escolhe o tópico e,
com ele, o contrato: `ods.i8.piece_analysis` → `schema_version` 1.0 (envelope com
`captured_at`, `session_id`, `sequence`, `published_at`, `artifact_version`,
`producer`=`I8`, `source_id`); `ods.industria.defeito_classificado` → 2.0 durante a
transição. Veja o [serviço contínuo](#serviço-contínuo-i1--p4-sprint-4) e o
[resumo da sprint 4](docs/sprints/sprint-4-servico-i1-p4.md). Histórico abaixo.

O contrato final Kafka é `ods.industria.defeito_classificado`, versão `2.0`, com
`occurred_at` obrigatório indicando a conclusão da análise. A candidata `1.1` foi
substituída antes da ativação. Durante a estratégia expand, o builder mantém por
padrão o legado `ods.i8.piece_analysis`/`1.0`; a versão `2.0` deve ser solicitada
explicitamente. Pares cruzados e a candidata substituída são recusados. Consulte
[contrato e migração](docs/contratos/kafka-i8-2.0.md). O transporte Kafka 2.0 está
implementado no [publisher e replay opcional](docs/kafka-publisher.md); a ativação
no barramento compartilhado permanece pendente. A construção
e validação reutilizam `build_piece_analysis` e `validate_piece_analysis`.
`taxonomy_version` e `artifact_version` identificam os artefatos efetivos;
`defect_class` só é publicado em `NON_CONFORMING`. Mídia, evidência S4 e decisões
de negócio A1 não entram no evento.

## Serviço contínuo I1 + P4 (Sprint 4)

`i8-serve` (`python -m scripts.serve`) roda sem parar: lê `ods.i1.detections`, fica
só com as detecções da classe configurada (padrão `peca`, a classe do pacote
`app-industry` do I1) e, se definido, de um `source_id`; guarda os últimos quadros do
P4 por `(source_id, session_id, frame_index)`; recorta cada bbox; roda o modelo normal,
o classificador e a política; e publica um evento por detecção, repassando
`detection_id`, `frame_index`, `bbox`, `captured_at` e `session_id` da detecção.
`sequence` cresce por sessão dentro do processo. Cada ocorrência gera uma linha JSON na
saída padrão com `ts` (UTC), `event`, `message_id` e, quando há, `i1_message_id` e `error`.

Fontes de quadros:

- **SHM do P4 (sempre ligado):** socket `/tmp/p4_file_shm` (modo vídeo do P4, BGR8,
  protocolo `P4R1`), lido por GStreamer (`shmsrc`) numa thread, como no I1; o quadro casa
  com a detecção por `source_id`, `session_id` e `frame_id` do cabeçalho. A câmera vista no
  P4 é aceita com o nome que o P4 dá a ela, mesmo diferente de `I8_SOURCE_ID`. Se o P4
  cair, o I8 tenta de novo (a cada segundo; a cada 10 s com vídeo de reserva). O container
  precisa do `/tmp` da placa e de `ipc: host`, como o I1. Câmeras RG10 ainda não são
  aceitas (o quadro é recusado no log).
- **Vídeo de reserva (`--video`/`I8_VIDEO`):** só para a detecção cujo quadro não veio do
  P4 (I1 lendo o arquivo, por exemplo `/videos-p3/VER1.mp4`); o quadro `frame_index` é o
  N-ésimo lido, como no I1, e passado o fim usa `frame_index % duração`.

Detecção sem quadro (expirado, fora do buffer, outra fonte), bbox inválida ou
evento recusado pelo contrato é registrada (`deteccao_descartada`) e o serviço segue.
Falha de entrega no Kafka encerra o processo com código ≠ 0 para o Docker reiniciar.

| Variável | Padrão | Uso |
|---|---|---|
| `KAFKA_BROKER_URL` | obrigatória | broker de leitura do I1 e de publicação |
| `KAFKA_TOPIC` | `ods.i8.piece_analysis` | tópico de saída; `ods.industria.defeito_classificado` publica 2.0 |
| `I8_INPUT_TOPIC` | `ods.i1.detections` | tópico das detecções |
| `I8_GROUP_ID` | `VER-1-I8-Servico` | grupo do consumidor (começa do fim, `latest`) |
| `I8_I1_CLASSES` | `peca` | classes do I1 analisadas, separadas por vírgula |
| `I8_SOURCE_ID` | vazio (todas) | filtra o `source_id` das detecções; `VER1` (como o I1 publica a fonte do P4) e `VER1-esteira` contam como a mesma câmera |
| `I8_P4_SHM` | `/tmp/p4_file_shm` | socket do P4 |
| `I8_VIDEO` | vazio | vídeo de reserva para quadros que não vieram do P4 |
| `I8_FRAME_BUFFER` / `I8_FRAME_TTL_S` | `32` / `5` | quadros guardados e tempo máximo no buffer |
| `I8_FRAME_STRIDE` | `1` | analisa só `frame_index` múltiplo do valor (alivia CPU) |
| `I8_CENTER_BAND` | `0.10` | analisa cada caixa uma vez, no quadro mais centralizado dentro desta faixa (fração da largura em torno do centro); `0` analisa todas as detecções |
| `I8_EDGE_MARGIN` | `0.02` | ignora caixas a menos desta fração da largura da borda |
| `I8_NORMAL_MODEL`, `I8_CLASSIFIER`, `I8_POLICY` | obrigatórias | artefatos do modelo |
| `I8_TAXONOMY`, `I8_TAXONOMY_DESCRIPTOR`, `I8_TAXONOMY_VERSION` | versão `defects-a1-1.0.0` | taxonomia do A1 |
| `I8_ARTIFACT_VERSION` | obrigatória | versão do modelo efetivo publicada no evento |
| `I8_P2_ENGINE` | vazio | engine P2 opcional (exige `P2_BACKEND`) |
| `I8_DRY_RUN` | vazio | `1` registra os eventos no log sem publicar |
| `I8_I1_REQUEST` | vazio | `1` pede ao I1 o modelo da VER-1: `START` em `ods.i1.command`, `HEARTBEAT` periódico e `STOP` ao encerrar. **Só no horário do teste da A1**: o I1 roda um modelo por vez, e o pedido ligado sempre deixaria as outras aplicações sem detecções |
| `I8_I1_SQUAD` | `VER1` | equipe pedida ao I1 (modelo `app-industry`, classe `peca`) |
| `I8_I1_SOURCE` | vazio | fonte pedida ao I1. Use `shm`: o I1 lê o P4, como pede a arquitetura 6e. Vazio, o I1 abre o vídeo da pasta dele. Um arquivo, ex.: `/videos-p3/VER1.mp4`, só para teste |
| `I8_I1_TTL_S` / `I8_I1_HEARTBEAT_S` | `60` / `20` | duração do lease no I1 e intervalo de renovação |

Cada variável também existe como opção (`python -m scripts.serve --help`).

### Como a SIS-1 sobe o serviço na Jetson

Imagem: `docker build -f Dockerfile.servico -t ods-i8-servico:<commit> .` (Debian
bookworm, Python 3.11, Torch CPU, GStreamer `shmsrc`, pesos ResNet18 baixados no build).
O P4 nativo cria o socket em `/tmp` e a memória em `/dev/shm`: o container precisa de
`ipc: host` e de `/tmp` montado. Exemplo de serviço Compose:

```yaml
  i8:
    build: { context: ${SRC_DIR}/i8, dockerfile: Dockerfile.servico }
    image: ods-i8-servico:${I8_REF}
    restart: unless-stopped
    ipc: host
    user: "${UID_GID:-1000:1000}"   # precisa ler o socket/memória do P4
    volumes:
      - /tmp:/tmp
      - ${SRC_DIR}/a1/shared/artifacts/defect-taxonomy/defects-a1-1.0.0:/taxonomia:ro
      # opcional, para o modo arquivo: - /var/lib/ods/videos:/videos-p3:ro
    environment:
      KAFKA_BROKER_URL: 34.66.235.91:9093
      KAFKA_TOPIC: ods.i8.piece_analysis
      I8_I1_CLASSES: peca
      I8_NORMAL_MODEL: /repo/models/normal_caixa_papelao_normal-csv-001.json
      I8_CLASSIFIER: /repo/models/classifier-caixa_papelao-classifier-csv-001.json
      I8_POLICY: /repo/models/policy-caixa_papelao-policy-csv-001.json
      I8_TAXONOMY: /taxonomia/content.json
      I8_TAXONOMY_DESCRIPTOR: /taxonomia/descriptor.json
      I8_ARTIFACT_VERSION: composition-csv-001
      # modo arquivo: I8_VIDEO: /videos-p3/VER1.mp4
```

O tópico `ods.i8.piece_analysis` precisa existir no broker (o produtor não cria
tópicos): `kafka-topics --create --if-not-exists --topic ods.i8.piece_analysis
--partitions 1 --replication-factor 1`, como a build `inf_a1` já faz para o tópico 2.0.
O I1 precisa estar rodando para a VER1 (`START` com `squad` `VER1` em `ods.i1.command`):
com `"source": "shm"` ele lê o mesmo P4 que o I8; com `"source": "/videos-p3/VER1.mp4"`
o I8 usa o `I8_VIDEO` com o mesmo arquivo. Teste sem publicar: `I8_DRY_RUN=1`.

Fora do Docker: `uv sync --extra dev --extra kafka --extra video` e
`uv run i8-serve --video VER1.mp4 --dry-run ...` (o modo SHM exige PyGObject/GStreamer do sistema).

## Runtime, replay e benchmark

[`src/runtime.py`](src/runtime.py) correlaciona por `source_id`, `session_id` e
`frame_index`. A bbox é `[x_min,y_min,x_max,y_max]`. Há limite de quantidade,
TTL configurável usando relógio local de chegada e distinção de expiração nas
estatísticas. O limite de quantidade não é limite fixo em bytes. O replay executa
inferência real, fecha os recortes temporários e escreve eventos 6c validados.

O benchmark separa aquecimento, pré-processamento, extração, decisão e montagem/
validação do evento; exporta média, p50, p95, hardware, dispositivo, artefatos e
memória medida por `tracemalloc`. A medição é local e não comprova SLA ponta a
ponta.

## Estado Sprint 3

- S3-01/S3-02: implementado — contrato 6c e taxonomia A1 versionada com hash.
- S3-04: extrator e transformação compartilhados na inferência e similaridade;
  validação de vetores, regressão Docker e medição CPU disponíveis para revisão
  na branch `feat/s3-04-extrator-unico`. Referências antigas devem ser regeneradas;
  o score já usado pelo modelo normal foi preservado.
- S3-05: implementado no fluxo local; avaliação industrial permanece pendente
  até haver dataset real separado por peça/sessão.
- S3-06: implementado no replay local; integração externa P2/P4/P6/B1 permanece
  pendente por ausência de contratos/bibliotecas operacionais.
- S3-12: ferramentas e testes implementados; hardware-alvo e dados reais ainda
  são necessários para evidência de desempenho e qualidade.

Validação histórica do fluxo de inferência: `84 passed`, wheel construído e imports verificados em ambiente
temporário fora do repositório. A validação do novo publisher está nas
[evidências da atividade 06](docs/evidencias/publicacao-kafka-i8/README.md); ela não reexecuta a suíte completa com Torch.
Não são escopo backend A1, banco, revisão humana,
relatórios de negócio, S4, S5 ou P7.

A integração explícita com a biblioteca P2 em CPU está descrita no [roteiro da atividade 17](docs/sprints/atividade-17-runtime-p2.md). A [atualização das dependências](docs/sprints/dependencias-fechamento-atualizacao.md) distingue código disponível, dados ausentes e provas ainda pendentes.
