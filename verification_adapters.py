"""검색·날짜·필터의 기존 검증기를 공통 계획 인터페이스로 연결한다."""
from dataclasses import dataclass
import rule_action_parser
from verifications import (
    reception_url_filter_verification as url_filters,
    reception_combined_filter_verification as combined,
    reception_my_patient_verification as mine,
    prescription_future_date_verification as future,
    prescription_date_limit_verification as limit,
    prescription_period_verification as period,
    reception_all_status_verification as all_status,
    reception_cancel_status_verification as cancel,
    exam_filter_verification as exam,
    reception_filter_panel_verification as panel,
    empty_search_verification as empty,
    search_no_enter_verification as no_enter,
    search_clear_verification as clear,
    patient_filter_verification as patient_filter,
    patient_type_verification as patient_type,
    visibility_verification as visibility,
)


@dataclass(frozen=True)
class Adapter:
    name: str
    module: object
    evidence_key: str
    action_type: str = ''
    description: str = ''
    incremental: bool = False
    prefix: bool = False

    def applies(self, tc):
        if self.name == 'search_clear_input': return clear.input_only(tc)
        if self.name == 'phone_search': return visibility.is_phone_search(tc)
        return self.module.applies(tc)

    def command(self, tc):
        if hasattr(self.module, 'action'): return self.module.action(tc)
        return dict(type=self.action_type, description=self.description)

    def actions(self, tc, unused=None):
        parsed = rule_action_parser.parse(tc)
        if self.incremental or self.name == 'filter_panel': return parsed
        if self.prefix:
            nav = []
            for action in parsed:
                if action['type'] in ('fill', 'press'): break
                nav.append(action)
        else:
            nav = [a for a in parsed if a['type'] == 'click' and a.get('description') == '검사 접수']
        return nav + [self.command(tc)]

    def requirements(self, tc):
        if self.name == 'patient_filter':
            return dict(label=patient_filter.LABEL, checked=False, all_patients=True)
        if self.name == 'phone_search':
            return dict(clauses=visibility.clauses(tc), steps=self.semantic_actions(tc))
        if self.incremental:
            return dict(steps=self.semantic_actions(tc), policy=self.name)
        if self.name == 'filter_panel':
            return dict(labels=list(panel.LABELS), controls=['검사명','환자 구분','검사 상태','시작일','종료일'])
        parameters = {k:v for k,v in self.command(tc).items() if k not in ('type', 'description')}
        if self.name == 'prescription_future_date':
            parameters.update(relative_date='tomorrow', timezone=future.SERVICE_TIMEZONE)
        if self.name == 'all_status': parameters.update(sequence=[True, False], labels=list(all_status.LABELS))
        if self.name == 'cancel_status': parameters.update(include='취소', preserve_other_filters=True)
        if self.name == 'reception_my_patient': parameters.update(label=mine.LABEL, sequence=[True, False])
        return parameters

    def semantic_actions(self, tc):
        return [{k:v for k,v in a.items() if k in ('type','value','key','label','checked','patient_row') or (k=='description' and a['type']=='click')}
                for a in self.actions(tc)]

    def handles(self, action):
        return not self.incremental and action.get('type') == (self.action_type or self.command({})['type'])

    def collect(self, page, tc, action=None):
        if self.incremental: raise ValueError('단계별 수집형 계획은 실행 엔진의 동작별 근거를 사용해야 함')
        if self.name == 'filter_panel': return panel.click_and_collect(page)
        if self.name in ('reception_my_patient', 'all_status', 'cancel_status'): return self.module.collect(page)
        return self.module.collect(page, action if action is not None else self.command(tc))

    def verify(self, tc, evidence):
        if self.name == 'search_clear_input': return clear.verify_input_only(evidence)
        if self.name == 'phone_search': return visibility.judge_phone(tc, evidence)
        return self.module.verify(evidence)


# 기존 판정기의 순서를 유지한다. 판정 우선순위 경계는 verification_plan에서 처리한다.
ADAPTERS = (
    Adapter('reception_url_filters', url_filters, 'reception_url_filter_evidence'),
    Adapter('reception_combined_filters', combined, 'reception_combined_filter_evidence'),
    Adapter('reception_my_patient', mine, 'reception_my_patient_evidence', 'verify_reception_my_patient', '추가 필터 패널 내 환자 선택·해제 조회 검증'),
    Adapter('prescription_future_date', future, 'prescription_future_date_evidence'),
    Adapter('prescription_date_limit', limit, 'prescription_date_limit_evidence'),
    Adapter('prescription_period', period, 'prescription_period_evidence'),
    Adapter('all_status', all_status, 'all_status_evidence', 'verify_all_statuses', '검사 상태 전체 선택·해제 단계별 체크 상태 수집'),
    Adapter('cancel_status', cancel, 'cancel_status_evidence', 'include_cancel_status', '기존 상태 유지 및 취소 포함 조회 근거 수집'),
    Adapter('exam_filter', exam, 'exam_filter_evidence', prefix=True),
    Adapter('filter_panel', panel, 'reception_filter_panel_evidence', 'open_reception_filters'),
    Adapter('empty_search', empty, 'empty_search_evidence', prefix=True),
    Adapter('search_no_enter', no_enter, 'search_no_enter_evidence', prefix=True),
    Adapter('patient_filter', patient_filter, 'patient_filter_evidence', incremental=True),
    Adapter('patient_type', patient_type, 'patient_type_evidence', incremental=True),
    Adapter('search_clear', clear, 'search_clear_evidence', incremental=True),
    Adapter('search_clear_input', clear, 'search_clear_evidence', incremental=True),
    Adapter('phone_search', visibility, 'search_evidence', incremental=True),
)


def legacy_precedes(tc, late=False):
    # 미이관 유형과 겹치는 경우에도 기존 판정기와 같은 우선순위를 보장한다.
    from verifications import (topbar_user_verification, login_extension_interaction_verification,
        login_extension_style_verification, logout_countdown_verification, topbar_style_verification,
        sidebar_transition_verification, sidebar_selected_verification, sidebar_cgm_verification,
        sidebar_hover_verification, sidebar_menu_verification, sidebar_brand_verification,
        page_background_verification, font_verification, collection_plans)
    higher = (topbar_user_verification, login_extension_interaction_verification,
        login_extension_style_verification, logout_countdown_verification, topbar_style_verification,
        sidebar_transition_verification, sidebar_selected_verification, sidebar_cgm_verification,
        sidebar_hover_verification, sidebar_menu_verification, sidebar_brand_verification,
        page_background_verification, font_verification, collection_plans)
    if any(m.applies(tc) for m in higher): return True
    if late:
        from verifications import (unsupported_verification, table_columns_verification,
            reception_defaults_verification, pagination_verification, login_extension_verification,
            patient_name_layout_verification, empty_value_verification)
        return bool(unsupported_verification.failure(tc) or pagination_verification.target(tc)
            or any(m.applies(tc) for m in (table_columns_verification, reception_defaults_verification,
                login_extension_verification, patient_name_layout_verification, empty_value_verification)))
    return False
