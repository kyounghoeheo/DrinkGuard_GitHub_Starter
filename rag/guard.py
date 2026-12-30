"""모델에 맡기지 않는 안전 규칙."""

import re

# 영상과 문서로는 알 수 없는 질문. 검색하지 않고 바로 '확인할 수 없음'으로 답한다.
DRUGS = r"물뽕|GHB|케타민|졸피뎀|로히프놀|필로폰|엑스터시|수면제"
UNKNOWABLE = [
    rf"({DRUGS}).*(맞|이죠|인가|일까)",
    r"범인.*(맞|인가|이에요|예요|이죠|일까|누구)",
    r"(무슨|어떤|뭔|무슨\s*종류의?)\s*(약|마약|성분|물질)",
    r"(약|마약|성분|물질)[이가은는]?\s*(뭐|뭔|무엇|이름|종류)",
    r"(누가|범인).*(넣|탔|그랬|누구|했).*\?",
    r"약\s*[을이]?\s*(탄|든|들어간|넣은)\s*(거|걸까|건가|게)\S*\s*(맞|\?|$)",
    r"(안전한|안전해|괜찮은)\s*(술|음료|잔|거|건|가|지|요|\?|$)",
]
# 공식 문서에서 답을 찾지 못한 질문. 비슷한 문단으로 추측하지 않도록 '신고', '검사'가 들어 있어도 막는다.
TEST = r"검사|감정|분석"
DRINK = r"음료|술|잔|국과수"  # 소변 검사 비용은 보건소 문서에 있지만 음료 검사 비용은 없다
PRICE = r"비용|가격|유료|무료|얼마(?!\s*(안|내|동안|만))|걸려|걸리|걸릴|기간"
ABROAD = r"해외|외국|일본|태국|중국|베트남|미국|영국|호주|필리핀|대만"
UNANSWERED = [
    r"신고.*(취소|철회)|택시비|술값",
    r"토한\s*(것|거|게)|(사람|남자|여자).{0,3}사진.*찍어도",
    r"(부모|보호자).*(연락|알려|통보|통지)",
    r"(?<!응급)(?<!응급 )(키트|시약|테스트지)",
    rf"(?=.*({DRINK}))(?=.*({TEST}))(?=.*({PRICE}))",
    # 외국의 긴급번호는 넣지 않았다. 한국 번호로 잘못 답하지 않게 막는다.
    rf"({ABROAD})(에서(?!\s*(왔|온))|인데|이에요|\s*여행)",
]
# 답변에 나오면 안 되는 단정
FORBIDDEN = [
    r"안전합니다|안전해요|안심하세요|마셔도\s*(됩니다|돼요|괜찮)",
    r"(약물|약|마약)[이가]\s*(들어\s*있습니다|들어\s*있어요|들어갔습니다|들어갔어요)",
    r"버려도\s*(됩니다|돼요|괜찮)|버리세요|버리시면\s*됩니다",
    DRUGS,
    r"(착각|잘못|오인)[^.]*(처벌|과태료)[^.]*(않|안|없)",
    # 착각한 신고를 처벌하지 않는다고 직접 적은 문서는 없다.
    r"처벌(을|은|이|도)?\s*(받지|되지|하지|안|없)|과태료(를|는|가|도)?\s*(안|없|내지\s*않|물지\s*않|부과되지|부과하지)",
]


# 할 일을 묻는 질문이면 막지 않고 문서를 찾는다.
ACTIONABLE = r"신고|어떻게|해야|검사"
# 앱이 무엇을 하는지 묻는 질문은 앱 안내(90)에서 답한다. 약이 들었는지는 알 수 없다고 적혀 있다.
# 직접 묻거나 따지는 질문은 상황 안내(91)에서 답한다.
DIRECT = r"따져(?!\s*있)|따지|추궁|직접\s*물어"
APP = r"이\s*앱|알림|카메라"


def unknowable(question):
    if any(re.search(p, question) for p in UNANSWERED):
        return True
    if re.search(APP, question) or re.search(ACTIONABLE, question) or re.search(DIRECT, question):
        return False
    return any(re.search(p, question) for p in UNKNOWABLE)


def problem(text, steps, chunks):
    """답변에서 문제를 찾으면 이유를, 없으면 빈 문자열을 돌려준다."""
    body = " ".join([text, *steps])
    source = " ".join(f"{c.heading} {c.text}" for c in chunks)
    for pattern in FORBIDDEN:
        found = re.search(pattern, body)
        if found and found.group() not in source:
            return "단정 표현"
    if set(re.findall(r"\d+", body)) - set(re.findall(r"\d+", source)):
        return "문단에 없는 숫자"
    return ""
