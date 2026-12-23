"""Open WebUI의 태그/소스 폴더 선택값. 기존 지식 기반 ID도 허용한다."""
import json

PREFIX = 'LABCONNECT_RELEASE_V1\n'
FOLDERS = {'qa': 'QA_runner_K', 'web': 'web-labconnect21'}


def selection_id(value):
    value = value.strip()
    return value.rsplit(' [', 1)[-1].rstrip(']') if ' [' in value else value


def release_metadata(item):
    description = item.get('description') or ''
    if not description.startswith(PREFIX):
        return None
    try:
        data = json.loads(description[len(PREFIX):])
        if data.get('layout') != 1 or not isinstance(data.get('sources'), dict):
            raise ValueError()
        for role, source in data['sources'].items():
            if role not in FOLDERS or not isinstance(source, dict) or not isinstance(source.get('commit'), str):
                raise ValueError()
        return data
    except (ValueError, TypeError):
        raise ValueError('태그 지식 폴더의 버전 정보를 확인할 수 없습니다. 동기화 상태를 확인하세요.') from None


def completed_folders(meta):
    return {FOLDERS[role] for role, source in meta['sources'].items() if source.get('status') == 'complete'}


def folder_choices(items):
    releases, legacy = [], []
    for item in items:
        try:
            meta = release_metadata(item)
        except ValueError:
            continue
        identity = item['id']
        if meta is None:
            legacy.append(f"{item.get('name', identity)} [{identity}]")
            continue
        if not completed_folders(meta):
            continue
        details = ' · '.join(label+' '+(
            meta['sources'][role]['commit'][:12] if meta['sources'].get(role, {}).get('status') == 'complete'
            else '추가 중' if role in meta['sources'] else '없음')
            for role, label in (('qa', 'QA'), ('web', 'WEB')))
        rows = [f"{meta['tag']} ({details}) [{identity}]"]
        for role, folder in FOLDERS.items():
            source = meta['sources'].get(role, {})
            if source.get('status') == 'complete':
                rows.append(f"{meta['tag']} / {folder} @{source['commit'][:12]} [{identity}::{folder}]")
        releases.append((meta['tag'], rows))
    return [row for _, rows in sorted(releases, reverse=True) for row in rows]+sorted(legacy)
