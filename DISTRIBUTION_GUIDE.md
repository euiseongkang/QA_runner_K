# QA_runner_K 커밋별 지식 기반 Drive 배포

일반 main 푸시는 태그와 관계없이 GitHub 미러·EXE 빌드만 실행한다. 지식 업로드·모델 빌드는 검토·승인 및 내보내기 후 `model-v42-20261223-03` 형식의 태그를 별도로 푸시한 경우에만 실행한다. 같은 태그 이름으로 QA·웹 자료를 매핑하며, 웹 자료는 웹 저장소 파이프라인이 업로드한다.

## 게시 폴더

- KNOWLEDGE/QA_runner_K: `1X9vbsAVd14Jr8m1mAOVLQO5KQGcNCTvR`
- MODEL: `11U7VeTxdThwpBTOvfDbAmR9z4O9L92tH`

MODEL 아래 `<레지스트리 모델명>_<커밋12자리>/runtime.zip`과 `training.zip`을 게시한다. training.zip에는 병합 가중치·설정·토크나이저·학습 스크립트·상세 README.md가 포함된다.

사용자가 지정한 공유 드라이브 폴더에서 확인한 ID이다. 기존 공유 설정은 스크립트가 변경하지 않는다. 다운로드 사용자는 뷰어 권한을, 게시 서비스 계정은 업로드 가능한 권한을 별도로 부여한다.

## Runner 최초 준비

1. Google Cloud 프로젝트에서 Google Drive API를 활성화한다.
2. IAM 및 관리자 → 서비스 계정 → 서비스 계정 만들기. 이름 예: `qa-artifact-publisher`. Drive 폴더 접근을 위해 프로젝트 Owner/Editor 역할을 부여할 필요는 없다.
3. 서비스 계정 → 키 → 키 추가 → 새 키 만들기 → JSON. 조직 정책으로 키 생성이 막히면 관리자에게 허용 가능한 인증 방식(예: OAuth 또는 연합 인증)을 확인한다.
4. 서비스 계정 이메일에 지정한 공유 드라이브 배포 폴더의 업로드 가능한 권한을 부여한다. 공유 드라이브 정책이 외부 서비스 계정을 제한하면 관리자 확인이 필요하다.
5. JSON 키는 Git 저장소 밖, Runner Mac의 전용 경로에 보관한다. 예: `~/atlassian-runners/credentials/qa-drive-publisher.json`. 소유자만 읽도록 설정하고 키 내용을 Git·로그·패키지·채팅에 넣지 않는다.
6. Runner에 전용 Python 가상환경을 만들고 `pip install -r distribution_requirements.txt`로 업로드 의존성을 설치한다.

Bitbucket 저장소 변수:

- `GOOGLE_APPLICATION_CREDENTIALS`: Runner Mac의 JSON 키 **절대 경로**. 파일 내용이 아니다.
- `QA_DISTRIBUTION_PYTHON`: 의존성이 설치된 전용 Python 실행 파일의 절대 경로.
- `OPENWEBUI_URL`: Runner에서 접근할 Open WebUI 주소.
- `OPENWEBUI_API_KEY`: Open WebUI 보안 변수. 지식·파일 조회/생성 및 추출 원문 API 접근이 필요하다.
- `QA_DRIVE_PUBLISH_ENABLED`: 기본값 `1`로 전체 자동화를 실행한다. 일시 중단하려면 `0`으로 설정한다. 기존 저장소 변수에 `0`이 남아 있으면 `1`로 변경한다.
- `QA_MODEL_ARTIFACT_ROOT`: 모델 레지스트리의 상대 경로를 찾을 Runner Mac의 프로젝트 절대 경로. 게시 스크립트 기본값은 `$HOME/Projects/QA_runner_K`이다. Pipeline의 임시 체크아웃 경로와 구분한다.
- `QA_TRAINING_PYTHON`: MLX-LM과 llama.cpp 변환 의존성이 설치된 Python 경로. 기본값은 `<QA_MODEL_ARTIFACT_ROOT>/finetuning/.venv/bin/python`이다.
- `QA_LLAMA_CPP`: llama.cpp 경로. 기본값은 `$HOME/Projects/llama.cpp`이다.
- `QA_TRAIN_ITERS`: 추가 학습 반복 횟수. 기본값은 시험 학습용 `20`이다. 학습 효과는 독립 TC로 비교하고 필요하면 조정한다.
- `QA_MODEL_BUILD_ALLOWED_ACTOR_UUID`: 선택 설정. 허용할 Bitbucket 계정 UUID. 설정하면 모델 태그 실행자의 `BITBUCKET_STEP_TRIGGERER_UUID`와 일치할 때만 학습한다. 미설정이면 태그 형식만 검사하므로 다른 사용자도 해당 태그로 실행할 수 있다. 이 변수는 보안 값이 아니므로 Secured 체크 없이 등록한다.

해당 경로에 레지스트리가 지정한 병합 모델·GGUF·Modelfile이 있어야 한다. Runner 사용자의 PATH에 Ollama가 있고 서버가 실행 중이어야 한다. Drive 권한은 KNOWLEDGE와 MODEL 모두에 필요하다.

Cloud IAM 역할과 Drive 폴더 권한은 별개다. 키를 만든 것만으로 Drive 업로드 권한이 생기지 않는다.

## Pipeline 순서

main 푸시는 GitHub 미러만 수행하여 GitHub Actions EXE 빌드·릴리스를 시작한다. 이 파이프라인에서는 지식 업로드·Drive 게시·모델 빌드를 실행하지 않는다. 태그 없는 게시용 custom 파이프라인도 제공하지 않는다.

`model-v*` 태그 파이프라인에서는 해당 커밋의 QA 자료를 태그 폴더에 업로드하고, 호환용 단독 QA 지식 동기화 후 추가 학습·평가·병합·GGUF 생성 → 지식·runtime.zip·training.zip Drive 게시 → Runner Mac Ollama 등록 순으로 진행한다. 태그 이름은 웹 저장소 자료와의 폴더 매핑 키이며 모델 빌드를 허용하는 표시다. 기존과 같은 학습 자료이면 모델을 재사용한다. main 파이프라인과 태그 파이프라인 사이의 임시 artifact 공유에 의존하지 않는다.

학습 요청 예시(먼저 변경 내용을 main에 커밋·푸시하고 학습 데이터를 내보낸 뒤 실행):

```bash
git tag -a model-v35-20261014-01 -m "v35 모델 추가 학습 요청"
git push origin model-v35-20261014-01
```

태그 형식은 `model-v<버전>-<날짜8자리>-<순번2자리>`다. 일반 프로그램 버전 태그와 구분하고 요청마다 새로운 태그를 사용한다. 태그 자체는 사용자 권한 제한이 아니므로 본인만 학습하도록 운영하려면 허용 계정 UUID도 설정한다. 이전 커밋의 파이프라인을 재실행하면 이전 설정으로 실행되므로 이 분리 변경이 포함된 커밋부터 사용한다.

배포 모델 이름은 실행 태그의 버전을 따른다. 예를 들어 `model-v42-20261223-03`은 `qa-tc-optimizer-v42`로 Drive 폴더·패키지와 Ollama에 등록한다. 학습 자료가 같아 v40 가중치를 재사용하더라도 배포 이름은 v42이며 재학습하지 않는다. 원래 가중치 모델명(`weights_name`)과 실제 학습 커밋은 레지스트리·패키지에 보존한다. 기존 후보를 재시도할 때도 같은 규칙을 적용한다.

게시 스크립트는 동일 커밋의 QA 동기화 완료 기록에서 지식 ID를 읽고 Open WebUI의 색인 완료 상태·원문을 확인한다. 다른 커밋의 기록이거나 원문 해시가 다르면 게시를 중단한다.

지식 자료의 실행 장소는 현재 macOS 자체 호스팅 Runner다. 자료의 원본은 Bitbucket이 임시 작업 폴더에 체크아웃한 `$BITBUCKET_COMMIT`이며 `git show <커밋>:<파일>`로 읽는다. 개발용 `$HOME/Projects/QA_runner_K`의 커밋하지 않은 작업 파일은 지식에 포함하지 않는다. `QA_MODEL_ARTIFACT_ROOT`는 모델 산출물·학습 JSONL 경로에만 사용하고 QA 지식 원본을 지정하지 않는다.

파일명은 `QA_runner_K_<커밋12자리>_v<앱버전>_KNOWLEDGE_QA_runner_K.zip`이다. ZIP에 추출 원문, manifest, 파일별 SHA-256, 설치 스크립트를 넣는다. API Key와 서비스 계정 JSON은 포함하지 않는다.

게시 스크립트는 기본값으로 지식 전용 `distribution_package.py --upload`를 실행한다. 태그 단계는 `--model`을 명시하여 `runner_model_pipeline.py`를 실행한다. 모든 태그 단계는 실행 조건의 `BITBUCKET_TAG`를 확인하고, 실행 프로그램은 실제 원격 태그와 요청 커밋이 같은지도 검사한다. CI에서 `BITBUCKET_TAG`가 누락된 실행은 커밋의 태그를 복원하지 않고 중단한다. 따라서 태그가 없는 커밋 실행이 모델 빌드로 전환되지 않는다. 허용 계정 검사는 별도로 유지한다. 생성한 후보 레지스트리를 배포 스크립트에 전달하고 `--include-model --upload --register-local-model`을 지정한다. 모든 업로드의 크기·체크섬 검사가 성공한 뒤 후보 이름으로 `ollama create`와 `ollama show`를 실행한다. 동일 이름이 이미 있으면 해당 모델을 갱신한다.

실행 목록에서 같은 커밋의 성공한 태그 실행과 실패한 수동 실행을 구분해야 한다. 커밋의 빨간 빌드 표시는 다른 실행의 성공을 취소하지 않는다. 모델 완료 여부는 태그가 표시된 실행의 마지막 `Runner 학습·Drive 게시·Ollama 등록 완료` 로그와 지속 레지스트리의 `published` 상태로 확인한다. `QA_DRIVE_PUBLISH_ENABLED=0`이면 모델 모드는 성공으로 건너뛰지 않고 실패로 표시한다.

모델 태그 실행에서만 Runner는 `<QA_MODEL_ARTIFACT_ROOT>/finetuning/qa_tc_dataset_*` 중 가장 최근 완료된 내보내기를 읽는다. JSONL은 Git에서 제외되어 있으므로 **내보내기와 Runner가 같은 Mac의 같은 프로젝트 경로를 사용해야 한다**. 다른 Mac에서 내보낸 데이터는 이 경로로 전달해야 한다. main에 소스를 푸시하거나 내보내기만 수행해도 학습은 실행되지 않는다. 사용한 태그와 데이터 해시는 실행 기록에 보존한다.

초기 시작 모델은 해당 커밋의 `finetuning/model_registry.json`을 사용한다. 이후에는 지속 저장되는 `finetuning/.runner/model_registry.json`의 직전 성공한 병합 모델을 사용한다. v0.35.0 커밋의 새 후보 이름은 `qa-tc-optimizer-v35`이다. 같은 JSONL 내용은 다시 학습하지 않고 기존 성공 모델을 배포한다.

실행별 데이터 사본·어댑터·병합 모델·GGUF·상태는 `finetuning/.runner/runs/<전체커밋>/`에 보존한다. 학습 실패 시 후속 단계는 중단된다. 평가·변환이 완료된 뒤 게시 실패 시 같은 커밋으로 재실행하면 생성된 후보를 재사용한다. Drive 업로드 및 Ollama 등록이 모두 성공해야 지속 레지스트리를 갱신한다. 준비 상태에서 산출물 없이 실패한 학습은 동일 계획인지 확인 후 재시도한다. 어댑터 등 산출물이 남은 학습은 자동으로 덮어쓰지 않는다. 동시 실행은 잠금으로 차단한다.

학습 Python은 가상환경의 `bin/python` 경로 그대로 실행한다. 심볼릭 링크의 실제 시스템 Python 경로로 바꾸지 않는다. 학습 시작 전에 같은 실행 파일로 `mlx_lm`을 찾을 수 있는지 검사한다.

Drive 게시에는 resumable upload를 사용한다. 선택 기능인 모델 패키지도 스트리밍 처리한다. 같은 이름의 같은 파일은 재사용하고 다른 파일은 덮어쓰지 않는다. 완료 후 Drive 크기·MD5를 다시 조회한다. 프로세스 재시작 시 중단된 업로드 세션 자체는 복원하지 않지만 완료된 동일 파일은 재사용한다. 보고서만 Bitbucket artifact로 보관하며 큰 ZIP은 Drive에 저장한다.

로컬 계획 확인:

```bash
python3 runner_model_pipeline.py --commit HEAD --dry-run
```

스크립트와 소스가 커밋된 뒤 해당 커밋으로 실행한다. 실제 패키징은 동일 커밋의 RAG 동기화 완료 기록과 Open WebUI 인증이 필요하다.

## 다운로드 사용자

Ollama와 Open WebUI는 먼저 설치되어 있어야 한다. 플랫폼별 Ollama 설치와 서버 실행은 이 패키지가 대신하지 않는다.

MODEL ZIP을 풀고:

```bash
python3 install_package.py --model
```

지식 ZIP을 풀고 수신 Open WebUI의 임베딩 엔진·모델을 설정한 뒤, 자신의 `OPENWEBUI_URL`과 `OPENWEBUI_API_KEY`를 환경변수로 지정하고:

```bash
python3 install_package.py --knowledge
```

원문을 수신 서버에서 재색인하고 새 지식 기반 ID를 출력한다. QA 프로그램에서 해당 모델과 QA/웹 지식 기반 ID를 선택한다. 다른 PC의 서버 UUID나 벡터 DB를 그대로 가져오지 않는다. API Key는 패키지에 들어 있지 않으며 자신의 서버용 키를 사용한다.
