"""버전이 있는 공통 검증 계획. 미이관 유형은 명시적으로 기존 실행기에 위임한다."""
from dataclasses import dataclass
import hashlib
import json
import re
from verifications import input_focus_style_verification as focus
from verifications import dropdown_open_style_verification as dropdown
from verifications import primary_button_hover_verification as primary
from verifications import secondary_button_hover_verification as secondary

from verification_adapters import ADAPTERS, legacy_precedes

SCHEMA_VERSION = 2
FIELDS = ('title', 'sheet_name', 'precondition', 'steps', 'expected', 'note')
# 순서는 이전 GUI의 분류 우선순위와 같다. 실행/판정/최적화가 이 목록을 공유한다.
PROFILES = (
    ('input_focus_style', focus, 'input_focus_style_evidence'),
    ('dropdown_open_style', dropdown, 'dropdown_open_style_evidence'),
    ('secondary_button_hover', secondary, 'secondary_button_hover_evidence'),
    ('primary_button_hover', primary, 'primary_button_hover_evidence'),
) + tuple((a.name, a, a.evidence_key) for a in ADAPTERS)


def snapshot(tc):
    return {key: str(tc.get(key) or '') for key in FIELDS}


def digest(tc):
    return hashlib.sha256(json.dumps(snapshot(tc), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class VerificationPlan:
    # JSON으로 보관해 외부 코드의 딕셔너리 수정이 실행 중인 계획을 바꾸지 못하게 한다.
    payload: str

    def as_dict(self):
        return json.loads(self.payload)

    @property
    def profile(self):
        return self.as_dict()['profile']

    @property
    def supported(self):
        return self.profile != 'legacy'

    @property
    def actions(self):
        return self.as_dict()['actions']

    @property
    def errors(self):
        return self.as_dict()['errors']

    @property
    def tc(self):
        return self.as_dict()['tc']

    def matches(self, tc):
        return self.as_dict()['source_sha256'] == digest(tc)


def compile_plan(tc):
    source = snapshot(tc)
    data = dict(schema_version=SCHEMA_VERSION, profile='legacy',
                source_sha256=digest(source), tc=source, requirements={}, actions=[],
                evidence_key=None, errors=[], mode='legacy')
    for name, module, evidence_key in PROFILES:
        if name == 'reception_url_filters' and legacy_precedes(source):
            break
        if name == 'patient_filter' and legacy_precedes(source, late=True):
            break
        if not module.applies(source):
            continue
        data.update(profile=name, evidence_key=evidence_key, mode='planned')
        try:
            data['requirements'] = module.requirements(source)
            if module in ADAPTERS:
                data['actions'] = module.actions(source)
                data['collection_mode'] = 'incremental' if module.incremental else 'atomic'
                if not data['actions']:
                    raise ValueError('지원 검증 유형이지만 실행할 절차를 해석하지 못함. 대상과 동작을 명시해야 함')
            else:
                # 임의의 클릭을 추측하지 않는다. 기존 지원 범위인 검사 접수 진입만 계획한다.
                if not re.search(r'\[검사\s*접수\][^\n]*?클릭(?:한다|하고|합니다)', source['steps']):
                    raise ValueError('[검사 접수] 메뉴 클릭 절차가 필요함')
                navigation = [dict(type='click', description='검사 접수', sidebar_menu='검사 접수')]
                # 기존 액션 생성기의 selector 형식을 유지한다.
                tags = ('button', 'a', '[role="button"]', 'label', 'li', 'td', 'span')
                navigation[0]['selector'] = ', '.join(f'{tag}:has-text("검사 접수")' for tag in tags)
                data['actions'] = module.actions(source, navigation)
        except ValueError as exc:
            data['errors'].append(str(exc))
            data['actions'] = [dict(type='verification_plan_error', description=str(exc))]
        break
    return VerificationPlan(json.dumps(data, ensure_ascii=False, sort_keys=True))


def handles(plan, action):
    module = next(module for name, module, _ in PROFILES if name == plan.profile)
    return module.handles(action) if module in ADAPTERS else action.get("type") == "verify_"+plan.profile


def collect(plan, page, action=None):
    if plan.errors:
        return dict(error='; '.join(plan.errors))
    module = next(module for name, module, _ in PROFILES if name == plan.profile)
    return module.collect(page, plan.tc, action) if module in ADAPTERS else module.collect(page, plan.tc)


def judge(plan, tc, evidence):
    if not plan.matches(tc):
        return 'FAIL', '검증 불가: 실행 계획 생성 후 TC가 변경됨. 계획을 다시 생성해 실행해야 함'
    if plan.errors:
        return 'FAIL', '검증 불가: '+ '; '.join(plan.errors)
    module = next(module for name, module, _ in PROFILES if name == plan.profile)
    return module.verify(plan.tc, evidence)


def proposal_errors(original, proposed):
    before = compile_plan(original)
    if not before.supported:
        return []
    after = compile_plan(proposed)
    if after.profile != before.profile:
        return ['공통 검증 계획의 유형을 유지해야 함']
    if after.errors:
        return ['공통 검증 계획: '+error for error in after.errors]
    if not before.errors and before.as_dict()['requirements'] != after.as_dict()['requirements']:
        return ['공통 검증 계획의 기대값·대상·입력값을 유지해야 함']
    return []
