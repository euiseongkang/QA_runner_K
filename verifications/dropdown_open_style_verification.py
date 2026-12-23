"""검사명 드롭다운을 열고 클릭 영역과 연결된 옵션 목록의 CSS를 측정한다."""
import re
import time
from urllib.parse import urlsplit


def applies(tc):
    title = str(tc.get('title') or '')
    body = str(tc.get('steps') or '')
    return bool('드롭다운' in title and re.search(r'열림|열린', title)
                and '전체 검사' in body and '검사 접수' in body)


def requirements(tc):
    text = str(tc.get('expected') or '')
    def one(pattern, label, convert=float):
        values = {convert(v) for v in re.findall(pattern, text, re.I)}
        if len(values) != 1:
            raise ValueError(label+' 기준을 하나만 명시해야 함')
        return values.pop()
    width = one(r'테두리[^\n#]{0,25}?(\d+(?:\.\d+)?)px', '열린 클릭 영역 테두리 두께')
    color = one(r'테두리[^\n#]{0,40}(#[\da-f]{6})', '열린 클릭 영역 테두리 색상', str.upper)
    background = one(r'배경색?[^\n#]{0,25}(#[\da-f]{6})', '옵션 목록 배경색', str.upper)
    radius = one(r'모서리[^\n\d]{0,25}(\d+(?:\.\d+)?)px', '옵션 목록 모서리 반경')
    parts = []
    for label in ('가로 이동', '세로 이동', '흐림 반경', '확산 반경'):
        parts.append(one(label+r'\s*(-?\d+(?:\.\d+)?)px', '그림자 '+label))
    colors = re.findall(r'rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)', text, re.I)
    if len(colors) != 1:
        raise ValueError('옵션 목록 그림자 rgba 색상을 하나만 명시해야 함')
    shadow_color = [float(v) for v in colors[0]]
    if (width <= 0 or radius < 0 or parts[2] < 0
            or any(v < 0 or v > 255 for v in shadow_color[:3]) or not 0 <= shadow_color[3] <= 1):
        raise ValueError('스타일 기준 수치가 유효 범위를 벗어남')
    return dict(width=width, color=color, background=background, radius=radius,
                shadow=parts, shadow_color=shadow_color)


def actions(tc, parsed):
    nav = [dict(a, sidebar_menu='검사 접수') for a in parsed
           if a.get('type') == 'click' and a.get('description') == '검사 접수'][:1]
    return nav + [dict(type='verify_dropdown_open_style', description='검사명 드롭다운 열림·테두리·목록 스타일 수집')]


FIND = r'''() => {
 const visible=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
 const matches=[...document.querySelectorAll('button,[role="combobox"]')].filter(visible)
  .filter(e=>!e.closest('aside,header,[role="dialog"],table')&&
    (e.innerText||'').replace(/\s+/g,' ').trim()==='전체 검사');
 return matches.length===1?matches[0]:null;
}'''

SAMPLE = r'''e => {
 const norm=s=>(s||'').replace(/\s+/g,' ').trim();
 const visible=n=>!!n.getClientRects().length&&getComputedStyle(n).visibility!=='hidden';
 const rect=n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
 const full=n=>{const r=rect(n);if(!visible(n)||r.width<=0||r.height<=0||r.x<0||r.y<0||r.right>innerWidth||r.bottom>innerHeight)return false;
  for(let p=n;p;p=p.parentElement){const s=getComputedStyle(p),q=rect(p);
   if(s.display==='none'||s.visibility==='hidden'||Number(s.opacity)!==1||s.filter!=='none'||s.mixBlendMode!=='normal')return false;
   if(/hidden|clip|auto|scroll/.test(s.overflowX)&&(r.x<q.x-.5||r.right>q.right+.5))return false;
   if(/hidden|clip|auto|scroll/.test(s.overflowY)&&(r.y<q.y-.5||r.bottom>q.bottom+.5))return false;}
  const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return !!hit&&(n.contains(hit)||hit.contains(n));};
 const controls=e.getAttribute('aria-controls');
 const ids=controls?controls.split(/\s+/):[e.id?e.id+'-options':null].filter(Boolean);
 let lists=[...document.querySelectorAll('ul.select-dropdown,[role="listbox"]')].filter(visible);
 const linked=lists.filter(l=>ids.includes(l.id));
 if(linked.length)lists=linked;
 else if(e.getAttribute('aria-controls'))return {error:'연결된 옵션 목록이 표시되지 않음'};
 else lists=lists.filter(l=>[...l.querySelectorAll('li,[role="option"]')].some(n=>norm(n.innerText)==='전체 검사'));
 if(lists.length!==1)return {error:'연결된 검사명 옵션 목록을 하나로 식별하지 못함'};
 const list=lists[0],s=getComputedStyle(e),p=getComputedStyle(list);
 const hex=c=>{const m=c.match(/^rgb\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)$/);return m?'#'+m.slice(1).map(v=>Number(v).toString(16).padStart(2,'0')).join('').toUpperCase():c;};
 const sides=['Top','Right','Bottom','Left'];
 const border=sides.map(k=>({width:parseFloat(s['border'+k+'Width']),style:s['border'+k+'Style'],color:hex(s['border'+k+'Color'])}));
 const outline={width:parseFloat(s.outlineWidth),style:s.outlineStyle,color:hex(s.outlineColor),offset:s.outlineOffset};
 const useOutline=outline.width>0&&outline.style!=='none'&&outline.style!=='hidden';
 const shadow=p.boxShadow,cm=shadow.match(/^rgba?\(([^)]+)\)\s+(.+)$/);
 let shadowParts=null,shadowColor=null;
 if(cm){const cs=cm[1].split(',').map(Number),nums=cm[2].trim().split(/\s+/);
  if(cs.length===3)cs.push(1);
  if(nums.length===4&&nums.every(x=>/^-?[\d.]+px$/.test(x))){shadowParts=nums.map(parseFloat);shadowColor=cs;}}
 const extra=n=>['::before','::after'].some(k=>{const c=getComputedStyle(n,k);return c.content!=='none'&&c.content!=='normal'&&c.display!=='none';});
 return {selected:norm(e.innerText),expanded:e.getAttribute('aria-expanded'),trigger_visible:full(e),list_visible:full(list),
  trigger_rect:rect(e),list_rect:rect(list),list_id:list.id,source:useOutline?'outline':'border',
  edges:useOutline?sides.map(()=>outline):border,border,outline,
  background:hex(p.backgroundColor),background_image:p.backgroundImage,
  radii:['TopLeft','TopRight','BottomRight','BottomLeft'].map(k=>p['border'+k+'Radius']),
  shadow,shadow_parts:shadowParts,shadow_color:shadowColor,
  extra_effect:extra(e)||extra(list)||s.boxShadow!=='none'};
}'''


def collect(page, tc):
    state = {}
    handle = None
    try:
        state['expected'] = requirements(tc)
        state['path'] = urlsplit(page.url).path
        if state['path'].rstrip('/') != '/receptions':
            raise ValueError('검사 접수 화면 경로를 확인하지 못함')
        handle = page.evaluate_handle(FIND).as_element()
        if handle is None:
            raise ValueError('[전체 검사] 검사명 드롭다운을 하나로 식별하지 못함')
        if not handle.is_enabled():
            raise ValueError('검사명 드롭다운이 비활성 상태임')
        state['before_selected'] = handle.inner_text().strip()
        # 사전조건의 닫힘 상태를 확인하며, 열린 상태를 다시 클릭해 닫지 않는다.
        before = handle.evaluate(SAMPLE)
        if handle.get_attribute('aria-expanded') == 'true' or not before.get('error'):
            raise ValueError('실행 전 드롭다운 목록이 닫혀 있어야 함')
        handle.click(timeout=3000)
        state['clicked'] = True
        deadline = time.monotonic()+5
        previous, stable_since = None, None
        while True:
            sample = handle.evaluate(SAMPLE)
            now = time.monotonic()
            if not sample.get('error') and sample == previous:
                if stable_since is not None and now-stable_since >= .3:
                    break
            else:
                stable_since = now
            previous = sample
            if now >= deadline:
                raise ValueError('옵션 목록 열림 및 스타일 안정화 확인 실패: '+str(sample))
            page.wait_for_timeout(100)
        state['sample'] = sample
        state['after_path'] = urlsplit(page.url).path
    except Exception as exc:
        state['error'] = '드롭다운 열림 스타일 근거 수집 실패: '+str(exc)
    finally:
        if handle is not None:
            handle.dispose()
    return state


def verify(tc, state):
    try:
        wanted = requirements(tc)
    except ValueError as exc:
        return 'FAIL', '검증 불가: '+str(exc)
    if not state or state.get('error'):
        return 'FAIL', '검증 불가: '+((state or {}).get('error') or '드롭다운 열림 CSS 실행 근거 없음')
    s = state.get('sample', {})
    if not state.get('clicked') or state.get('path', '').rstrip('/') != '/receptions' or state.get('after_path') != state.get('path'):
        return 'FAIL', '검증 불가: 검사 접수 화면에서 드롭다운을 연 실행 근거 부족'
    if (not s.get('trigger_visible') or not s.get('list_visible') or s.get('expanded') == 'false'
            or state.get('before_selected') != '전체 검사' or s.get('selected') != '전체 검사'):
        return 'FAIL', '드롭다운 열림·목록 표시 또는 전체 검사 선택값 유지 불일치'
    a, b = s['trigger_rect'], s['list_rect']
    if b['y'] < a['bottom']-.5 or b['right'] <= a['x'] or b['x'] >= a['right']:
        return 'FAIL', '옵션 목록이 드롭다운 클릭 영역 아래에 표시되지 않음'
    if s.get('extra_effect') or s.get('background_image') != 'none':
        return 'FAIL', '검증 불가: 추가 그림자·가상 요소·배경 이미지 효과로 단순 스타일 비교 불가'
    for edge in s.get('edges', []):
        if edge['style'] != 'solid' or abs(edge['width']-wanted['width']) > .1 or edge['color'] != wanted['color']:
            return 'FAIL', f"열린 클릭 영역 {s['source']} 불일치: 기대 {wanted['width']:g}px {wanted['color']}, 실제 {s['edges']}"
    if len(s.get('edges', [])) != 4:
        return 'FAIL', '검증 불가: 클릭 영역 네 방향 테두리 근거 부족'
    if s.get('background') != wanted['background']:
        return 'FAIL', f"옵션 목록 배경색 불일치: 기대 {wanted['background']}, 실제 {s.get('background')}"
    if len(s.get('radii', [])) != 4 or any(not re.fullmatch(r'\d+(?:\.\d+)?px', v) or abs(float(v[:-2])-wanted['radius']) > .1 for v in s['radii']):
        return 'FAIL', f"옵션 목록 모서리 불일치: 기대 각 {wanted['radius']:g}px, 실제 {s.get('radii')}"
    if (s.get('shadow_parts') is None or s.get('shadow_color') is None
            or any(abs(a-b) > .1 for a, b in zip(s['shadow_parts'], wanted['shadow']))
            or any(abs(a-b) > (.005 if i == 3 else .1) for i, (a, b) in enumerate(zip(s['shadow_color'], wanted['shadow_color'])))):
        return 'FAIL', f"옵션 목록 그림자 불일치: 기대 {wanted['shadow']} rgba{wanted['shadow_color']}, 실제 {s.get('shadow')}"
    return 'PASS', '드롭다운 열림·아래쪽 목록·선택값 유지 및 클릭 영역 테두리/옵션 목록 배경·네 모서리·그림자 CSS 일치 확인'
