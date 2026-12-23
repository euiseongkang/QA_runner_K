"""검색 입력 요소의 캐럿과 외곽 컨테이너의 기본/포커스 스타일 검증."""
import re
import time
from urllib.parse import urlsplit


def applies(tc):
    title = str(tc.get('title') or '')
    return bool(re.search(r'입력창|검색창', title) and re.search(r'포커스|focus', title, re.I)
                and re.search(r'테두리|외곽선', title))


def requirements(tc):
    text = str(tc.get('expected') or '')
    def one(pattern, label, convert=str):
        values = {convert(v) for v in re.findall(pattern, text, re.I)}
        if len(values) != 1: raise ValueError(label+' 기준을 하나만 명시해야 함')
        return values.pop()
    normal = '\n'.join(line for line in text.splitlines() if re.search(r'포커스가 없는|기본 상태', line))
    focused = '\n'.join(line for line in text.splitlines() if '포커스 상태' in line)
    def edge(source):
        widths = re.findall(r'두께[^\n\d]*(\d+(?:\.\d+)?)px', source)
        colors = re.findall(r'색상[^#\n]*(#[\da-f]{6})', source, re.I)
        if len(set(widths)) != 1 or len(set(c.upper() for c in colors)) != 1:
            raise ValueError('기본·포커스 상태별 테두리 두께와 #RRGGBB 색상이 필요함')
        if float(widths[0]) <= 0: raise ValueError('테두리 두께는 양수여야 함')
        return dict(width=float(widths[0]), color=colors[0].upper())
    caret = one(r'(?:캐럿|커서)[^#\n]*(#[\da-f]{6})', '캐럿 색상', str.upper)
    values = []
    for line in str(tc.get('steps') or '').splitlines():
        if '검색창' in line and '입력한다' in line:
            values += re.findall(r'''[‘“'"]([^’”'"\n]+)[’”'"]''', line)
    if len(values) != 1 or not values[0].strip(): raise ValueError('검색창에 입력할 검색어를 따옴표로 하나만 명시해야 함')
    return dict(normal=edge(normal), focused=edge(focused), caret=caret, value=values[0])


def actions(tc, parsed):
    nav = [dict(a, sidebar_menu='검사 접수') for a in parsed
           if a.get('type') == 'click' and a.get('description') == '검사 접수'][:1]
    return nav+[dict(type='verify_input_focus_style', description='검색창 기본·포커스 외곽선 및 캐럿 CSS 수집')]


SAMPLE = r'''input => {
 const rgba=c=>{const m=c.match(/^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/);return m?'#'+m.slice(1).map(x=>Number(x).toString(16).padStart(2,'0')).join('').toUpperCase():c;};
 const sides=['Top','Right','Bottom','Left'];
 // 실제 input 또는 input을 감싸는 가장 가까운 시각적 프레임만 선택한다.
 let frame=null;
 for(let e=input;e&&e!==document.body;e=e.parentElement){
  const s=getComputedStyle(e);
  if((parseFloat(s.outlineWidth)>0&&!['none','hidden'].includes(s.outlineStyle))||sides.some(k=>parseFloat(s['border'+k+'Width'])>0)){frame=e;break;}
  if(e!==input&&(e.querySelectorAll('input').length!==1||e.closest('header,aside')))break;
 }
 if(!frame)return {error:'검색창의 외곽선 요소를 식별하지 못함'};
 const s=getComputedStyle(frame),i=getComputedStyle(input),r=frame.getBoundingClientRect();
 for(let p=frame;p;p=p.parentElement){const c=getComputedStyle(p),q=p.getBoundingClientRect();
  if(c.display==='none'||c.visibility==='hidden'||Number(c.opacity)!==1||c.filter!=='none'||c.transform!=='none')return {error:'숨김·투명도·필터·변형 효과로 스타일 판정 불가'};
  if(/hidden|clip|auto|scroll/.test(c.overflowX)&&(r.x<q.x-.5||r.right>q.right+.5))return {error:'검색창 외곽선 잘림'};
  if(/hidden|clip|auto|scroll/.test(c.overflowY)&&(r.y<q.y-.5||r.bottom>q.bottom+.5))return {error:'검색창 외곽선 잘림'};
 }
 const ir=input.getBoundingClientRect(),hit=document.elementFromPoint(ir.x+ir.width/2,ir.y+ir.height/2);
 if(r.width<=0||r.height<=0||r.x<0||r.y<0||r.right>innerWidth||r.bottom>innerHeight||hit!==input)return {error:'검색창 가림·화면 밖 위치'};
 if(s.boxShadow!=='none'||['::before','::after'].some(k=>{const c=getComputedStyle(frame,k);return c.content!=='none'&&c.content!=='normal'&&c.display!=='none';}))return {error:'추가 그림자·가상 요소 외곽선은 판정 지원하지 않음'};
 const outline=parseFloat(s.outlineWidth)>0&&!['none','hidden'].includes(s.outlineStyle);
 return {value:input.value,focused:document.activeElement===input,caret:rgba(i.caretColor),
  frame_tag:frame.tagName,frame_class:frame.className,source:outline?'outline':'border',
  edges:sides.map(k=>outline?{width:parseFloat(s.outlineWidth),color:rgba(s.outlineColor),style:s.outlineStyle}:
   {width:parseFloat(s['border'+k+'Width']),color:rgba(s['border'+k+'Color']),style:s['border'+k+'Style']})};
}'''


def stable(page, field):
    previous, since = None, time.monotonic()
    deadline = since+4
    while True:
        sample = field.evaluate(SAMPLE)
        now = time.monotonic()
        if sample == previous and not sample.get('error') and now-since >= .3: return sample
        if sample != previous: since = now
        if now >= deadline: raise ValueError('검색창 스타일 안정화 실패: '+str(sample))
        previous = sample
        page.wait_for_timeout(100)


def collect(page, tc):
    from verifications.search_no_enter_verification import find_field
    state = {}
    listener = None
    try:
        wanted = requirements(tc)
        state['path'] = urlsplit(page.url).path
        if state['path'].rstrip('/') != '/receptions': raise ValueError('검사 접수 화면 경로 확인 실패')
        field = find_field(page)
        if field.input_value() != '': raise ValueError('실행 전 검색창이 비어 있어야 함')
        field.scroll_into_view_if_needed()
        field.evaluate('e=>e.blur()')
        state['normal'] = stable(page, field)
        # 실제 입력으로 포커스를 만들며 Enter는 전송하지 않는다.
        field.evaluate("e=>{window.__qaInputEnterCount=0;window.__qaInputEnterListener=v=>{if(v.key==='Enter')window.__qaInputEnterCount++};e.addEventListener('keydown',window.__qaInputEnterListener)}")
        listener = field
        field.fill(wanted['value'])
        state['focused'] = stable(page, field)
        state['enter_count'] = field.evaluate('()=>window.__qaInputEnterCount')
        state['after_path'] = urlsplit(page.url).path
    except Exception as exc: state['error'] = '입력창 스타일 근거 수집 실패: '+str(exc)
    finally:
        if listener is not None:
            listener.evaluate("e=>{e.removeEventListener('keydown',window.__qaInputEnterListener);delete window.__qaInputEnterListener;delete window.__qaInputEnterCount}")
    return state


def verify(tc, state):
    try: wanted = requirements(tc)
    except ValueError as exc: return 'FAIL', '검증 불가: '+str(exc)
    if not state or state.get('error'): return 'FAIL', '검증 불가: '+((state or {}).get('error') or '입력창 기본·포커스 CSS 근거 없음')
    if state.get('enter_count') != 0 or state.get('path', '').rstrip('/') != '/receptions' or state.get('after_path') != state.get('path'):
        return 'FAIL', '입력창 검사 중 Enter 입력 또는 화면 이동 발생'
    for phase in ('normal','focused'):
        sample = state.get(phase, {})
        if sample.get('focused') != (phase=='focused') or sample.get('value') != (wanted['value'] if phase=='focused' else ''):
            return 'FAIL', phase+' 검색창 입력값 또는 포커스 상태 불일치'
        edges = sample.get('edges', [])
        if len(edges) != 4 or any(e['style']!='solid' or abs(e['width']-wanted[phase]['width'])>.1 or e['color']!=wanted[phase]['color'] for e in edges):
            return 'FAIL', f"{phase} 검색창 외곽선 불일치: 기대 {wanted[phase]}, 실제 {sample.get('source')} {edges}"
    if state['focused'].get('caret') != wanted['caret']:
        return 'FAIL', f"캐럿 색상 불일치: 기대 {wanted['caret']}, 실제 {state['focused'].get('caret')}"
    return 'PASS', 'Enter 입력 없이 검색창 기본·포커스 외곽선 두께/색상, 캐럿 색상 및 검색어·포커스 유지 확인'
