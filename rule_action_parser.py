"""기존 TC 절차 파서. 공통 계획과 미이관 실행기가 같은 파서를 사용한다."""
import re
from verifications import reception_filter_panel_verification, search_no_enter_verification

_CLICK_TAGS = ["button", "a", '[role="button"]', "label", "li", "td", "span"]

def _strip_step_number(line):
    return re.sub(r"^\s*(?:\d+\s*[.)]|[-*•])\s*", "", line).strip()

def _click_selector(text):
    safe = text.replace('"', '\\"')
    return ", ".join(f'{tag}:has-text("{safe}")' for tag in _CLICK_TAGS)

INFER_WAIT = object()

def infer_verify_type(tc: dict) -> str:
    """TC 문장에서 검증유형을 추론. 액션 실행 후 '무엇을 기다릴지'를 결정하는 데 쓴다."""
    steps = str(tc.get("steps") or "")
    expected = str(tc.get("expected") or "")
    both = steps + " " + expected

    if re.search(r"팝업|모달|dialog|레이어", both, re.IGNORECASE):
        return '팝업확인'
    if re.search(r"이동|전환|진입|페이지로|화면으로", expected):
        return '화면이동'
    if re.search(r"입력|검색|엔터|enter", both, re.IGNORECASE):
        return '입력검증'
    if re.search(r"\[[^\]]+\].*(클릭|선택|누르)", steps, re.DOTALL):
        return '클릭동작'
    if re.search(r"노출|표시|확인", expected):
        return '화면노출'
    return '기타'



def parse(tc, wait_hint=INFER_WAIT):
    if wait_hint is INFER_WAIT:
        wait_hint = {'팝업확인': 'dialog', '화면이동': 'url'}.get(infer_verify_type(tc))
    steps = str(tc.get('steps') or '')
    actions = []
    for raw_line in re.split(r"[\n\r]+", steps):
        line = _strip_step_number(raw_line)
        if not line:
            continue

        brackets = re.findall(r"\[([^\]]+)\]", line)
        quoted = re.findall(r"[\"'“”‘’]([^\"'“”‘’]{1,60})[\"'“”‘’]", line)
        if (reception_filter_panel_verification.applies(tc)
                and re.search(r'필터\s*아이콘', line) and re.search(r'클릭한다|클릭하세요|클릭$', line)):
            actions.append({'type':'open_reception_filters','description':'검사 접수 추가 필터 아이콘 클릭·구성 수집'})
            continue
        # 체크박스의 목표 상태는 클릭(토글)과 구분한다. 확인 문장은 실행하지 않는다.
        checkbox_state = None
        if brackets and '체크박스' in line:
            if re.search(r'해제\s*상태로\s*설정|해제(?:한다|하세요|하기)|클릭하여\s*해제', line):
                checkbox_state = False
            elif re.search(r'(?:선택|체크)\s*상태로\s*설정|(?:선택|체크)(?:한다|하세요|하기)', line):
                checkbox_state = True
        if checkbox_state is not None:
            actions.append({'type': 'set_checked', 'label': brackets[0],
                            'checked': checkbox_state, 'description': brackets[0]})
            continue
        has_click = bool(re.search(r"클릭|선택|누르|눌러|탭", line))
        if re.search(r'클릭\s*가능.*확인|클릭할\s*수\s*있.*확인', line):
            has_click = False
        # 선택 상태를 확인하는 문장은 선택/클릭 동작이 아니다.
        if (re.search(r'확인', line)
                and not re.search(r'클릭|누르|눌러|선택한다|선택하세요', line)):
            has_click = False
        has_input = bool(re.search(r"입력|기입|검색어", line))
        has_enter = (bool(re.search(r"엔터|enter", line, re.IGNORECASE))
                     and not re.search(search_no_enter_verification.NEGATIVE_ENTER, line, re.I))
        explicit_clear_button = bool(re.search(r'\[X\]|\(X\)|지우기.*버튼', line, re.I))
        manual_clear = bool(re.search(r'검색어.*(?:모두\s*)?지(?:우|워)|검색창.*빈\s*값으로', line))
        is_clear = ((has_click and explicit_clear_button) or manual_clear)
        if is_clear:
            actions.append({'type': 'clear_search' if explicit_clear_button else 'empty_search',
                            'description': '검색 입력창 지우기(X)' if explicit_clear_button else '검색 입력값 모두 비우기'})
            if has_enter:
                actions.append({'type': 'press', 'key': 'Enter', 'description': 'Enter 키 입력'})
            continue

        # 환자 행은 목록 내부에서만 찾는다. 계정 메뉴의 같은 이름을 클릭하지 않는다.
        if has_click and re.search(r'환자\s*행', line) and (brackets or quoted):
            target = (brackets or quoted)[0]
            actions.append({'type': 'click', 'patient_row': target,
                            'description': target})
            continue

        # 1) 입력: "따옴표" 안의 값을 입력. 따옴표 값이 있어도 '입력' 문맥이 아니면 건드리지 않는다
        #    (예: "'랩커넥트' 진입"의 따옴표는 서비스 이름이라 입력값이 아님)
        if has_input and quoted:
            value = quoted[0]
            if brackets:
                field = brackets[0].replace('"', '\\"')
                selector = (f'input[placeholder*="{field}"], textarea[placeholder*="{field}"], '
                            f'input[name*="{field}"], input[aria-label*="{field}"]')
            else:
                selector = ('input[placeholder*="검색"], input[type="search"], '
                            'input[type="text"]:not([readonly])')
            # description은 대상 이름만 담는다 (엔진이 "입력: {desc} = {value}" 형태로 로그를 찍으므로)
            # [v0.21.0] label을 따로 실어 보낸다. 위 CSS는 글자가 완전히 같아야 맞기 때문에
            # ("환자명,환자등록번호,휴대전화번호" vs 화면의 "환자명, 환자등록번호, 휴대전화번호")
            # 엔진이 공백 무시 비교/조각 비교로 다시 찾을 수 있게 원본 이름을 남긴다.
            actions.append({"type": "fill", "selector": selector, "value": value,
                            "label": brackets[0] if brackets else "",
                            "description": brackets[0] if brackets else "검색 입력창"})

        # 2) 클릭: [대괄호]로 명시된 대상만 클릭한다. 대괄호가 없으면 클릭 액션을 만들지 않음
        #    (원본 사고: 대상이 불명확할 때 AI가 '환자 등록' 같은 엉뚱한 버튼을 눌렀음)
        if has_click and brackets:
            for match in re.finditer(r"\[([^\]]+)\]", line):
                target = match.group(1)
                # '[환자 등록] 클릭 시 [환자 등록] 팝업이 열린다'의 두 번째
                # 대괄호는 클릭 대상이 아니라 결과 설명이다.
                tail = line[match.end():].split("[", 1)[0]
                if re.match(r"\s*(?:팝업|모달|dialog|레이어)", tail, re.IGNORECASE):
                    continue
                action = {"type": "click", "selector": _click_selector(target),
                          "description": target}  # 엔진이 "클릭: {desc}"로 찍으므로 대상만 담는다
                if wait_hint:
                    action["wait"] = ("dialog_hidden" if wait_hint == "dialog"
                                      and target.strip() in ("취소", "닫기", "닫음") else wait_hint)
                actions.append(action)

        # 3) 엔터
        if has_enter:
            actions.append({"type": "press", "key": "Enter", "description": "Enter 키 입력"})

    return actions
