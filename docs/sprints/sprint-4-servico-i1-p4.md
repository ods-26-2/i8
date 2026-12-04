# Sprint 4 — Tópico oficial e serviço contínuo I1 + P4

Branch `feat/sprint4-servico-i1-p4`, a partir da `main` `051851f`.

## Etapa 3 — tópico e formato oficiais

- O publisher usa por padrão `ods.i8.piece_analysis`, o nome da Especificação de
  interfaces 1.0. A mensagem é o contrato 1.0 que o builder já tinha
  (`build_piece_analysis`, `schema_version` 1.0): ela é válida no schema da B1
  (`schemas/I8/pieceAnalysisEvent.schema.json`, cópia em `shared/schemas/b1`) e no
  validador `jsonValidatorPy` da TRA-1, e mantém no envelope `captured_at`,
  `session_id`, `sequence`, `published_at`, `artifact_version`, `producer`=`I8` e
  `source_id`.
- `KAFKA_TOPIC` escolhe tópico e contrato: `ods.i8.piece_analysis` → 1.0;
  `ods.industria.defeito_classificado` → 2.0 (transição; a build `inf_a1` do P3 já fixa
  esse valor e continua funcionando). O transporte recusa evento de outro contrato.
- `i8-replay --kafka` passou a montar o evento na versão do tópico configurado.

## Etapa 2 — I8 consome I1 + P4

- `src/service.py` + `scripts/serve.py` (`i8-serve`) + `Dockerfile.servico`.
- Reaproveita `FrameCorrelator`/`ReplayRuntime` (`src/runtime.py`), `load_pipeline`
  do replay e `EventPublisher`. O correlator ganhou trava (thread do SHM × laço Kafka)
  e a opção `match_captured_at=False`: o I1 converte o horário do P4 com o próprio
  relógio, então o `captured_at` do quadro não é comparado; vale o da detecção.
- Testes com dublês (`tests/test_service.py`): consumidor Kafka falso, leitor SHM falso
  gerando pacotes `P4R1` no layout de `criar_cabecalho` do P4, captura de vídeo falsa e
  um vídeo real gravado com OpenCV quando ele está instalado.

## Depende de outras equipes

- **SIS-1/TRA-1:** criar o tópico `ods.i8.piece_analysis` no broker `34.66.235.91:9093`
  (em 02/12/2026 ele não existia); subir o serviço com `ipc: host` e `/tmp` montado.
- **MOD-1 (I1):** sessão contínua da VER1 (`app-industry`, classe `peca`) no
  orquestrador; hoje só o A4 pede detecções continuamente.
- **SIS-2 (P4):** P4 em modo vídeo no socket `/tmp/p4_file_shm`, com permissão de
  leitura para o usuário do container.

## Limites conhecidos

- `sequence` reinicia quando o processo reinicia (o A1 deduplica por `message_id` e pela
  identidade da observação).
- Inferência em CPU: com muitas detecções por segundo, as que perdem o quadro no buffer
  são descartadas e registradas. O portão de centro (`I8_CENTER_BAND`) analisa cada caixa
  uma vez, quando ela passa centralizada; `I8_FRAME_STRIDE` também reduz a carga.
- Formato RG10 (câmeras) não é aceito; só BGR8/BGR.
- Sem Jetson, P4 ou Docker neste ambiente: imagem e leitura GStreamer não foram executadas.
