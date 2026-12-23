"""태그 루트와 실제 소스 하위 폴더를 고르는 비동기 폴더 선택 창."""
import threading
import tkinter as tk
from tkinter import ttk

from knowledge_folders import FOLDERS, completed_folders, folder_choices, release_metadata, selection_id
from openwebui_client import OpenWebUIClient


def choose_folder(parent, settings, current, on_select):
    dialog = tk.Toplevel(parent)
    dialog.title('지식 폴더 선택')
    dialog.geometry('920x560')
    dialog.transient(parent)
    frame = ttk.Frame(dialog, padding=12)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='태그 폴더 또는 하위 폴더를 선택하세요. 선택한 폴더 아래의 자료만 참조합니다.').pack(anchor='w')
    container = ttk.Frame(frame)
    container.pack(fill='both', expand=True, pady=8)
    tree = ttk.Treeview(container, columns=('commit',), selectmode='browse', show='tree headings')
    tree.heading('#0', text='지식 폴더')
    tree.heading('commit', text='포함 소스 / 커밋')
    tree.column('#0', width=560)
    tree.column('commit', width=300)
    scroll = ttk.Scrollbar(container, orient='vertical', command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')
    status = tk.StringVar(value='지식 폴더 목록 조회 중...')
    ttk.Label(frame, textvariable=status, wraplength=880).pack(anchor='w')
    actions = ttk.Frame(frame)
    actions.pack(fill='x', pady=(8, 0))
    nodes, selections, bases, loading, loaded = {}, {}, {}, set(), set()

    def alive():
        try:
            return bool(dialog.winfo_exists())
        except tk.TclError:
            return False

    def background(operation, finish):
        def work():
            client = None
            try:
                client = OpenWebUIClient(**settings)
                result, error = operation(client), ''
            except Exception as exc:
                result, error = None, str(exc)
            finally:
                if client:
                    client.close()
            if alive():
                try:
                    dialog.after(0, lambda: finish(result, error) if alive() else None)
                except (tk.TclError, RuntimeError):
                    pass
        threading.Thread(target=work, daemon=True).start()

    def add_node(identity, path, text, detail, label):
        parent_path = path.rsplit('/', 1)[0] if '/' in path else ''
        parent_id = nodes[(identity, parent_path)] if path else ''
        node = tree.insert(parent_id, 'end', text=text, values=(detail,))
        nodes[(identity, path)] = node
        selections[node] = label
        if selection_id(label) == selection_id(current):
            tree.selection_set(node)
            tree.focus(node)
            tree.see(node)
        return node

    def fill(items, error):
        if error:
            status.set('폴더 조회 실패: '+error)
            return
        for item in sorted(items, key=lambda x: x.get('name', ''), reverse=True):
            try:
                meta = release_metadata(item)
            except ValueError:
                continue
            rows = folder_choices([item])
            if not rows:
                continue
            identity = item['id']
            bases[identity] = (item, meta)
            detail = ' · '.join(
                ('QA' if role == 'qa' else 'WEB')+' '+source['commit'][:12]
                for role, source in (meta['sources'].items() if meta else []) if source.get('status') == 'complete')
            root = add_node(identity, '', meta['tag'] if meta else item.get('name', identity), detail, rows[0])
            if meta:
                for role, folder in FOLDERS.items():
                    source = meta['sources'].get(role, {})
                    if source.get('status') == 'complete':
                        label = f"{meta['tag']} / {folder} @{source['commit'][:12]} [{identity}::{folder}]"
                        add_node(identity, folder, folder, source['commit'][:12], label)
            else:
                tree.insert(root, 'end', text='폴더 불러오기...')
        status.set('폴더를 펼치면 원본 소스의 하위 경로를 불러옵니다. 한쪽 소스만 있어도 선택할 수 있습니다.')

    def expanded(event=None):
        focus = tree.focus()
        selected = next(((identity, path) for (identity, path), node in nodes.items() if node == focus), None)
        if selected is None:
            return
        identity, _ = selected
        if identity in loading or identity in loaded:
            return
        loading.add(identity)
        status.set('하위 폴더 조회 중... 태그 폴더는 지금도 선택할 수 있습니다.')
        item, meta = bases[identity]

        def finish(paths, error):
            loading.discard(identity)
            if error:
                status.set('하위 폴더 조회 실패: '+error)
                return
            loaded.add(identity)
            root = nodes[(identity, '')]
            for node in tree.get_children(root):
                if node not in selections:
                    tree.delete(node)
            ready = completed_folders(meta) if meta else None
            for path in paths:
                if (identity, path) in nodes or (ready is not None and path.split('/')[0] not in ready):
                    continue
                role = next((role for role, folder in FOLDERS.items() if path.split('/')[0] == folder), None)
                commit = meta['sources'].get(role, {}).get('commit', '')[:12] if meta else ''
                tag = meta['tag'] if meta else item.get('name', identity)
                label = f'{tag} / {path}'+(f' @{commit}' if commit else '')+f' [{identity}::{path}]'
                add_node(identity, path, path.rsplit('/', 1)[-1], commit, label)
            status.set('폴더를 선택한 뒤 선택 버튼을 누르세요.')
        background(lambda client: client.folder_paths(identity), finish)

    def accept(event=None):
        selected = tree.selection()
        if selected and selected[0] in selections:
            on_select(selections[selected[0]])
            dialog.destroy()

    tree.bind('<<TreeviewOpen>>', expanded)
    ttk.Button(actions, text='선택', command=accept).pack(side='right')
    ttk.Button(actions, text='취소', command=dialog.destroy).pack(side='right', padx=6)
    dialog.bind('<Return>', accept)
    dialog.bind('<Escape>', lambda event: dialog.destroy())
    background(lambda client: client.knowledge(), fill)
    return dialog
