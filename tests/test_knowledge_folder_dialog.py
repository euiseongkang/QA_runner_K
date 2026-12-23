"""Run with QA_RUN_TK_TESTS=1 on a desktop with Tk support."""
import json
import os
import unittest
from unittest.mock import patch

from knowledge_folders import PREFIX, selection_id


@unittest.skipUnless(os.environ.get('QA_RUN_TK_TESTS') == '1', 'requires desktop Tk display')
class FolderDialogTests(unittest.TestCase):
    def test_tree_selects_actual_nested_folder_from_single_source_release(self):
        import tkinter as tk
        from tkinter import ttk
        import knowledge_folder_dialog as dialog_module

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)

        class Client:
            def __init__(self, **kwargs):
                pass

            def knowledge(self):
                return [{'id': 'release', 'name': 'Labconnect_model-v41-20261223-01',
                         'description': PREFIX+json.dumps({'layout': 1, 'tag': 'model-v41-20261223-01',
                         'sources': {'web': {'commit': 'b'*40, 'status': 'complete'}}})}]

            def folder_paths(self, identity):
                return ['web-labconnect21', 'web-labconnect21/src',
                        'web-labconnect21/src/components', 'web-labconnect21/src/routes']

            def close(self):
                pass

        def widgets(widget):
            for child in widget.winfo_children():
                yield child
                yield from widgets(child)

        selected, failures = [], []
        with patch.object(dialog_module, 'OpenWebUIClient', Client):
            dialog = dialog_module.choose_folder(root, {}, '', selected.append)
            tree = next(widget for widget in widgets(dialog) if isinstance(widget, ttk.Treeview))
            expanded = False

            def poll():
                nonlocal expanded
                try:
                    roots = tree.get_children()
                    if roots and not expanded:
                        tree.focus(roots[0])
                        tree.event_generate('<<TreeviewOpen>>')
                        expanded = True
                    def descendants(node=''):
                        for child in tree.get_children(node):
                            yield child
                            yield from descendants(child)
                    target = next((node for node in descendants() if tree.item(node, 'text') == 'components'), None)
                    if target:
                        tree.selection_set(target)
                        button = next(widget for widget in widgets(dialog)
                                      if isinstance(widget, ttk.Button) and widget.cget('text') == '선택')
                        button.invoke()
                        root.quit()
                    else:
                        root.after(20, poll)
                except Exception as error:
                    failures.append(error)
                    root.quit()

            root.after(20, poll)
            timer = root.after(5000, root.quit)
            root.mainloop()
            root.after_cancel(timer)
            self.assertEqual(failures, [])
            self.assertEqual(len(selected), 1, 'folder tree did not load')
            self.assertEqual(selection_id(selected[0]), 'release::web-labconnect21/src/components')


if __name__ == '__main__':
    unittest.main()
