"""상단바 로그인 연장 Secondary 버튼의 기본/hover/복귀를 클릭 없이 검증한다."""
import re
from verifications import login_extension_style_verification as style
from verifications.login_extension_interaction_verification import FIND, SAMPLE as OVERLAY_SAMPLE
from verifications.primary_button_hover_verification import collect_hover_probe, verify_hover_states


def applies(tc):
    title=str(tc.get('title') or '')
    body=str(tc.get('steps') or '')+'\n'+str(tc.get('expected') or '')
    return bool(re.search(r'보조\s*버튼|Secondary',title,re.I) and '로그인 연장' in body and re.search(r'hover|마우스\s*오버|마우스[^\n.]{0,10}올',body,re.I))


def requirements(tc):
    body=str(tc.get('steps') or '')+'\n'+str(tc.get('expected') or '')
    if re.search(r'비활성|disabled|투명도|팝업',body,re.I):raise ValueError('Secondary 버튼 기본/hover와 팝업·비활성 상태 검증을 별도 TC로 구분해야 함')
    if re.search(r'눌림|누름\s*유지|누르는\s*동안|:active',body,re.I):raise ValueError('Secondary 기본/hover와 누름 유지 검증을 별도 TC로 구분해야 함')
    wanted=style.requirements(tc)
    missing=set(('background','text','border_color','border_width','font_size','radius'))-set(wanted)
    if missing:raise ValueError('Secondary 버튼 기본 배경·글자·테두리·크기·모서리 기준 부족: '+', '.join(sorted(missing)))
    if wanted['screens']!=['검사 접수']:raise ValueError('검사 접수 화면의 상단바 로그인 연장 버튼을 확인하는 절차가 필요함')
    values={float(v)/100 for v in re.findall(r'(?:hover|마우스\s*오버|마우스[^\n.]{0,10}올리)[^,\d%\n.]{0,45}(\d+(?:\.\d+)?)\s*%',str(tc.get('expected') or ''),re.I)}
    if len(values)!=1 or not 0<next(iter(values))<1:raise ValueError('Secondary hover 검정 덧칠 비율(%)을 하나만 명시해야 함')
    return dict(wanted,hover=next(iter(values)))


def detail_draft(tc):
    if not applies(tc):return None
    try:wanted=requirements(tc)
    except ValueError:return None
    conditions=[re.sub(r'^\s*\d+[.)]\s*','',line).strip() for line in re.split(r'\n|,(?=\s*(?:시작\s*URL|브라우저))',str(tc.get('precondition') or '')) if line.strip()]
    if not any('활성 상태' in line for line in conditions):conditions.append('상단바의 [로그인 연장] 버튼이 활성 상태이다.')
    steps=['왼쪽 사이드바의 [검사 접수] 메뉴를 클릭하고 목록 조회 완료를 기다린다.',
           '마우스를 상단바 오른쪽 [로그인 연장] 버튼 밖으로 이동하고 버튼 포커스를 해제한다.',
           '버튼의 기본 배경색·테두리·글자색·글자 크기·모서리 반경을 확인한다.',
           '버튼 위에 마우스를 올리고 스타일 반영 완료를 기다린다. 버튼은 클릭하지 않는다.',
           '기본 상태 대비 hover 상태의 검정 덧칠 비율을 확인한다.',
           '마우스를 버튼 밖으로 이동하고 기본 상태로 복귀하는지 확인한다.']
    expected=[f"기본 상태의 버튼 배경색은 {wanted['background']}이다.",
              f"네 방향 테두리 두께는 각각 {wanted['border_width']:g}px이고 색상은 {wanted['border_color']}이다.",
              f"버튼 글자색은 {wanted['text']}이다.",f"버튼 글자 크기는 {wanted['font_size']:g}px이다.",
              f"네 모서리 반경은 각각 {wanted['radius']:g}px이다.",
              f"마우스 오버(hover) 상태에서 기본 배경 위에 검정이 약 {wanted['hover']*100:g}% 덧칠된다.",
              '마우스가 버튼을 벗어나면 hover 덧칠이 사라지고 기본 배경색으로 복귀한다.']
    if 'font_weight' in wanted:
        expected.insert(4,f"버튼 문구의 글자 굵기는 {wanted['font_weight']}이다.")
    numbered=lambda rows:'\n'.join(f'{i}. {line}' for i,line in enumerate(rows,1))
    return dict(precondition=numbered(conditions),steps=numbered(steps),expected=numbered(expected))


def actions(tc,parsed):
    navigation=[a for a in parsed if a.get('type')=='click' and a.get('description')=='검사 접수']
    return [dict(a,sidebar_menu='검사 접수') for a in navigation[:1]]+[dict(type='verify_secondary_button_hover',description='상단바 로그인 연장 보조 버튼 기본·hover·복귀 스타일 수집')]


MEASURE='''e=>{
 const base=('''+style.SNAPSHOT+''')({colors:true});if(base.error)return {error:base.error};
 const effect=('''+OVERLAY_SAMPLE+''')(e);if(effect.error)return {error:effect.error};
 return {base,effect};
}'''


def collect(page,tc):
    try:wanted=requirements(tc)
    except ValueError as exc:return dict(error=str(exc))
    return collect_hover_probe(page,FIND,MEASURE,expected=wanted)


def verify(tc,state):
    try:wanted=requirements(tc)
    except ValueError as exc:return 'FAIL','검증 불가: '+str(exc)
    result,reason=verify_hover_states(state,background=wanted['background'],hover=wanted['hover'])
    if result!='PASS':return result,reason
    # 기본 스타일과 복귀 후 스타일 모두를 검사한다. hover 상태를 비hover로 바꾸어 판정하지 않는다.
    for phase in ('normal','restored'):
        base=dict(state[phase]['base'],screen='검사 접수',path=state['path'])
        result,reason=style.verify(tc,[base])
        if result!='PASS':return result,phase+' '+reason
    return 'PASS',f"상단바 로그인 연장 Secondary 기본 {wanted['background']}/{wanted['text']}/{wanted['font_size']:g}px/모서리 {wanted['radius']:g}px/테두리 {wanted['border_width']:g}px {wanted['border_color']}, hover 검정 약 {wanted['hover']*100:g}% 및 기본 상태 복귀 확인"
