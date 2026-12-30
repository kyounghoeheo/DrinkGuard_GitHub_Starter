"""기존 RAG 진입점 호환용. 입력과 출력 규격은 contracts.rag 한 곳에서 수정한다."""

from contracts.rag import Action, Answer, HelpRequest, Source, Topic

__all__ = ["Action", "Answer", "HelpRequest", "Source", "Topic"]
