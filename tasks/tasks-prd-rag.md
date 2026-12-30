# RAG 작업 목록

[요구사항 R1~R6](prd-rag.md) · [자료 목록](../docs/rag_added_docs.md)

- [x] R1 · 문서와 질문의 참조 관계를 검사한다. `rag/corpus.py`, `rag/docs/`, `rag/data/` → `rag/tests/test_document_contract.py`
- [x] R2 · 버튼, 직접 질문, 후속 질문을 변환한다. `server/guest.py`, `contracts/rag.py`, `rag/prompts.py` → `tests/test_guest.py`, `tests/test_contracts.py`
- [x] R3 · 검색과 재정렬, 재검색 상한을 확인한다. `rag/search.py`, `rag/graph.py` → `rag/tests/test_rag.py`
- [x] R4 · 근거 부족 및 검증 실패 처리를 시험한다. `rag/guard.py`, `rag/graph.py` → `rag/tests/test_rag_added.py`, `tests/test_answers.py`
- [x] R5 · 오프라인 검색과 모델 장애 대체 경로를 시험한다. `rag/service.py`, `server/answers.py` → `tests/test_answers.py`
- [x] R6 · 평가 질문별 출처 비교와 채점표 생성을 구현한다. `rag/evaluate.py` → `rag/tests/test_rag.py`
- [ ] R7 · [실제 NPU 답변 기록](../docs/실제NPU_기록_12월29일/답변_채점.csv)을 사람이 검토하고 내용 점수를 기록한다.
- [ ] R8 · [추가 자료 목록](../docs/rag_added_docs.md)에서 확인 중인 원문의 이용 조건을 검토한다.

## 4차 자료 검증

- [x] 90·91의 팀 안내를 공식 자료와 구분하고 출처 링크가 열리는지 확인한다. `rag/tests/test_document_contract.py`, `tests/test_web.py`
- [x] 34번 문서의 기대 출처를 확인할 질문을 추가한다. `rag/data/questions_added.json`
- [ ] 변경 전후의 인용과 답변 내용을 실환경에서 비교하고 팀 안내 문구와 출처를 검토한다.

## 다음 문서 추가 PR

1. 최신 main에서 `feat/rag-docs`처럼 별도 브랜치를 만들고, `rag/docs/`에 기존 형식의 새 문서를 넣는다. 기존 ID는 재사용하지 않는다.
2. `rag/data/questions_added.json`에 새 질문과 기대 출처 문서 ID를 추가한다. 실제로 근거가 없는 질문은 빈 배열을 쓴다.
3. `uv run --locked pytest -q rag/tests tests/test_answers.py tests/test_contracts.py`를 실행한다. 새 문서를 의도한 질문에서 실제로 인용하는지 확인한다.
4. 문서 변경 전후의 같은 질문에서 기대 출처, 실제 출처, 확인 불가 여부를 PR에 적는다. 운영 서버는 자료를 다시 읽도록 재시작한다. 로컬 색인과 키는 커밋에서 제외한다.
