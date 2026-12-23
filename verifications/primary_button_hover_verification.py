"""검사 접수 목록 상단 Primary 버튼의 기본/hover/복귀 스타일을 클릭 없이 검증한다."""
import re
import time
from urllib.parse import urlsplit
from verifications.sidebar_cgm_verification import SAMPLE as COLOR_SAMPLE, screens
from verifications.login_extension_interaction_verification import SAMPLE as OVERLAY_SAMPLE, ALPHA_TOLERANCE


def applies(tc):
    title=str(tc.get('title') or '')
    return bool(re.search(r'기본\s*버튼|Primary',title,re.I) and re.search(r'접수\s*등록',str(tc.get('steps') or '')))


def requirements(tc):
    text=str(tc.get('expected') or '')
    if re.search(r'비활성|disabled|투명도|팝업',str(tc.get('steps') or '')+'\n'+text,re.I):
        raise ValueError('Primary 버튼 기본/hover와 팝업·비활성 상태 검증을 별도 TC로 구분해야 함')
    def one(pattern,label):
        values=set(re.findall(pattern,text,re.I))
        if len(values)!=1:raise ValueError('Primary 버튼 '+label+' 기준을 하나만 명시해야 함')
        return next(iter(values))
    background=one(r'배경(?:색)?[^#\n.]{0,20}(#[0-9a-fA-F]{6})(?![0-9a-fA-F])','기본 배경색').upper()
    color=one(r'(?:글자(?:색)?|문구)[^#\n.]{0,20}(#[0-9a-fA-F]{6})(?![0-9a-fA-F])','글자색').upper()
    radius=float(one(r'(?:모서리|둥글기)[^\d\n.]{0,20}(\d+(?:\.\d+)?)\s*px','모서리 반경(px)'))
    sizes={float(v) for v in re.findall(r'(\d+(?:\.\d+)?)\s*px',re.sub(r'(?:모서리|둥글기)[^\d\n.]{0,20}\d+(?:\.\d+)?\s*px','',text))}
    if len(sizes)!=1 or min(sizes)<=0 or radius<0:raise ValueError('Primary 버튼 글자 크기(px)와 모서리 반경을 구분해 명시해야 함')
    alpha=float(one(r'(?:hover|마우스\s*오버|마우스[^\n.]{0,10}올리)[^,\d%\n.]{0,45}(\d+(?:\.\d+)?)\s*%','hover 검정 덧칠 비율(%)'))/100
    if not 0<alpha<1:raise ValueError('hover 덧칠 비율은 0% 초과 100% 미만이어야 함')
    sequence=screens(tc)
    if sequence!=['검사 접수']:raise ValueError('검사 접수 목록에서 기본/hover를 확인하는 절차가 필요함')
    return dict(screens=sequence,background=background,text=color,font_size=next(iter(sizes)),radius=radius,hover=alpha)


def detail_draft(tc):
    if not applies(tc):return None
    try:wanted=requirements(tc)
    except ValueError:return None
    conditions=[re.sub(r'^\s*\d+[.)]\s*','',line).strip() for line in re.split(r'\n|,(?=\s*(?:시작\s*URL|브라우저))',str(tc.get('precondition') or '')) if line.strip()]
    if not any('활성 상태' in line for line in conditions):conditions.append('검사 접수 목록 상단 오른쪽에 [접수 등록] 버튼이 활성 상태로 표시된다.')
    steps=['왼쪽 사이드바의 [검사 접수] 메뉴를 클릭하고 목록 조회 완료를 기다린다.',
           '목록 상단 오른쪽의 [접수 등록] 버튼 밖으로 마우스를 이동하고 버튼 포커스를 해제한다.',
           '버튼의 기본 배경색·글자색·글자 크기·네 모서리 반경을 확인한다.',
           '[접수 등록] 버튼 위에 마우스를 올리고 스타일 반영 완료를 기다린다. 버튼은 클릭하지 않는다.',
           '기본 상태 대비 hover 상태의 검정 덧칠 비율을 확인한다.',
           '마우스를 버튼 밖으로 이동하고 기본 상태로 복귀하는지 확인한다.']
    expected=[f"기본 상태의 버튼 배경색은 {wanted['background']}이다.",f"버튼 글자색은 {wanted['text']}이다.",
              f"버튼 글자 크기는 {wanted['font_size']:g}px이다.",f"네 모서리 반경은 각각 {wanted['radius']:g}px이다.",
              f"마우스 오버(hover) 상태에서 기본 배경 위에 검정이 약 {wanted['hover']*100:g}% 덧칠된다.",
              '마우스가 버튼을 벗어나면 hover 덧칠이 사라지고 기본 배경색으로 복귀한다.']
    numbered=lambda rows:'\n'.join(f'{i}. {line}' for i,line in enumerate(rows,1))
    return dict(precondition=numbered(conditions),steps=numbered(steps),expected=numbered(expected))


def actions(tc,parsed):
    navigation=[a for a in parsed if a.get('type')=='click' and a.get('description')=='검사 접수']
    return [dict(a,sidebar_menu='검사 접수') for a in navigation[:1]]+[dict(type='verify_primary_button_hover',description='목록 상단 접수 등록 버튼 기본·hover·복귀 스타일 수집')]


FIND=r'''() => {
 const visible=e=>{const r=e.getBoundingClientRect();if(r.width<=0||r.height<=0)return false;for(let p=e;p;p=p.parentElement){const s=getComputedStyle(p);if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)===0)return false;}return true;};
 const excluded='aside,.sidebar,.wco-sidebar,header,.dashboard-app-bar,.wco-app-bar,dialog,[role="dialog"],table,[role="table"],[role="grid"]';
 const tables=[...document.querySelectorAll('table,[role="table"],[role="grid"]')].filter(e=>visible(e)&&!e.closest('dialog,[role="dialog"]'));
 if(!tables.length)throw Error('검사 접수 목록 영역을 식별하지 못함');
 const tableTop=Math.min(...tables.map(e=>e.getBoundingClientRect().top));
 const buttons=[...document.querySelectorAll('button,[role="button"]')].filter(e=>visible(e)&&!e.closest(excluded)&&e.innerText.replace(/\s/g,'')==='접수등록')
 .filter(e=>{const r=e.getBoundingClientRect();return r.bottom<=tableTop+1&&r.x+r.width/2>innerWidth/2});
 if(buttons.length!==1)throw Error('목록 상단 오른쪽 접수 등록 버튼을 하나로 식별하지 못함');
 if(buttons[0].disabled||buttons[0].getAttribute('aria-disabled')==='true')throw Error('목록 상단 접수 등록 버튼이 비활성 상태임');
 return buttons[0];
}'''
MEASURE='''e=>{
 const base=('''+COLOR_SAMPLE+''')(e,'접수 등록');if(base.error)return {error:base.error.replace('CGM View','접수 등록 버튼')};
 const effect=('''+OVERLAY_SAMPLE+''')(e);if(effect.error)return {error:effect.error};
 const norm=s=>(s||'').replace(/\\s/g,'');
 const labels=[e,...e.querySelectorAll('span,p,div')].filter(n=>norm(n.innerText)==='접수등록');
 const label=labels.find(n=>!labels.some(other=>other!==n&&n.contains(other)))||e;
 const s=getComputedStyle(label),b=getComputedStyle(e);
 return {base:{...base,font_size:parseFloat(s.fontSize),radii:[b.borderTopLeftRadius,b.borderTopRightRadius,b.borderBottomRightRadius,b.borderBottomLeftRadius]},effect};
}'''


def _stable(page,button,hover,measure_js):
    previous,since=None,time.monotonic();deadline=since+5
    while True:
        value=button.evaluate(measure_js);now=time.monotonic()
        if value.get('error'):raise ValueError(value['error'])
        if value!=previous:previous,since=value,now
        effect=value['effect']
        if value['base']['visible'] and effect['visible'] and effect['hover']==hover and not effect['active'] and not effect['focus'] and now-since>=.35:return value
        if now>=deadline:raise ValueError('버튼 기본/hover 상태가 안정화되지 않음')
        page.wait_for_timeout(100)


def collect_hover_probe(page,find_js,measure_js,*,expected,path='/receptions'):
    """정상/hover/복귀를 같은 버튼에서 측정한다. 클릭은 수행하지 않는다."""
    state=dict(activation_count=None,expected=expected);handle=guard=None
    try:
        if urlsplit(page.url).path.rstrip('/')!=path:raise ValueError('버튼 확인 대상 화면 진입 근거 없음')
        handle=page.evaluate_handle(find_js);button=handle.as_element();button.scroll_into_view_if_needed(timeout=5000)
        guard=button.evaluate_handle("e=>{const s={button:e,clicks:0};s.listener=()=>s.clicks++;e.addEventListener('click',s.listener,true);return s}")
        outside=(page.evaluate('innerWidth-1'),page.evaluate('innerHeight-1'))
        page.mouse.move(*outside);button.evaluate('e=>e.blur()');state['normal']=_stable(page,button,False,measure_js)
        button.hover(timeout=5000);state['hover']=_stable(page,button,True,measure_js)
        page.mouse.move(*outside);state['restored']=_stable(page,button,False,measure_js)
    except Exception as exc:state['error']=str(exc)
    finally:
        try:page.mouse.move(page.evaluate('innerWidth-1'),page.evaluate('innerHeight-1'))
        except Exception:pass
        if guard is not None:
            try:state['activation_count']=guard.evaluate("s=>{s.button.removeEventListener('click',s.listener,true);return s.clicks}")
            except Exception as exc:state['error']=str(exc)
            finally:
                try:guard.dispose()
                except Exception:pass
        if handle is not None:
            try:handle.as_element().evaluate('e=>e.blur()')
            except Exception:pass
            try:handle.dispose()
            except Exception:pass
        try:state['path']=urlsplit(page.url).path.rstrip('/')
        except Exception:pass
    return state


def collect(page,tc):
    try:wanted=requirements(tc)
    except ValueError as exc:return dict(error=str(exc))
    return collect_hover_probe(page,FIND,MEASURE,expected=wanted)


def verify_hover_states(state,*,background,hover,path='/receptions'):
    """Primary/Secondary에 공통인 실제 입력 상태와 덧칠/복귀 근거를 검사한다."""
    if not state or state.get('error'):return 'FAIL','검증 불가: '+((state or {}).get('error') or '버튼 hover 근거 없음')
    if state.get('path')!=path or state.get('activation_count')!=0:return 'FAIL','대상 화면이 바뀌었거나 버튼 클릭이 발생함'
    for phase in ('normal','hover','restored'):
        sample=state.get(phase) or {};base=sample.get('base') or {};effect=sample.get('effect') or {}
        if not base.get('visible') or not effect.get('visible') or effect.get('hover')!=(phase=='hover') or effect.get('active') or effect.get('focus'):return 'FAIL',phase+' 실제 기본/hover 입력 상태 근거 부족'
        if base.get('background')!=background:return 'FAIL',f"{phase} 기본 배경색 불일치: 기대 {background}, 실제 {base.get('background')}"
        alpha=effect.get('alpha',-1)
        if phase=='hover':
            if alpha<=0 or abs(alpha-hover)>ALPHA_TOLERANCE+1e-9:return 'FAIL',f"hover 검정 덧칠 비율 불일치: 기대 약 {hover*100:g}%, 실제 {alpha*100:.2f}%"
        elif abs(alpha)>1/255:return 'FAIL',phase+' 상태에 hover 덧칠이 남아 있음'
    return 'PASS','실제 기본/hover/복귀 상태와 검정 덧칠 근거 일치'


def verify(tc,state):
    try:wanted=requirements(tc)
    except ValueError as exc:return 'FAIL','검증 불가: '+str(exc)
    result,reason=verify_hover_states(state,background=wanted['background'],hover=wanted['hover'])
    if result!='PASS':return result,reason
    normal=state['normal']['base']
    if normal.get('text')!=wanted['text']:return 'FAIL',f"기본 글자색 불일치: 기대 {wanted['text']}, 실제 {normal.get('text')}"
    if abs(normal.get('font_size',-1)-wanted['font_size'])>.5:return 'FAIL',f"기본 글자 크기 불일치: 기대 {wanted['font_size']:g}px, 실제 {normal.get('font_size')}px"
    radii=normal.get('radii') or []
    if len(radii)!=4 or any(not re.fullmatch(r'\d+(?:\.\d+)?px',r) or abs(float(r[:-2])-wanted['radius'])>.1 for r in radii):return 'FAIL',f"모서리 반경 불일치: 기대 각각 {wanted['radius']:g}px, 실제 {radii}"
    return 'PASS',f"목록 상단 접수 등록 버튼 기본 {wanted['background']}/{wanted['text']}/{wanted['font_size']:g}px/모서리 {wanted['radius']:g}px, hover 검정 약 {wanted['hover']*100:g}% 및 기본 상태 복귀 확인"
