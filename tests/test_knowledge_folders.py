import json
import unittest
from unittest.mock import Mock

from knowledge_folders import PREFIX, folder_choices, selection_id
from openwebui_client import OpenWebUIClient


def knowledge(sources, identity='release'):
    return {'id': identity, 'name': 'Labconnect_model-v41-20261223-01', 'description': PREFIX+json.dumps({
        'layout': 1, 'tag': 'model-v41-20261223-01', 'sources': sources})}


QA = {'commit': 'a'*40, 'status': 'complete'}
WEB = {'commit': 'b'*40, 'status': 'complete'}


class FolderTests(unittest.TestCase):
    def client(self, selections):
        client = OpenWebUIClient('http://localhost:8080', 'test', selections)
        self.addCleanup(client.close)
        return client

    def test_single_source_folders_are_selectable_and_processing_source_hidden(self):
        for role, info, folder in (('qa', QA, 'QA_runner_K'), ('web', WEB, 'web-labconnect21')):
            rows = folder_choices([knowledge({role: info})])
            self.assertEqual(len(rows), 2)
            self.assertEqual(selection_id(rows[0]), 'release')
            self.assertEqual(selection_id(rows[1]), 'release::'+folder)
            self.assertIn(info['commit'][:12], rows[0])
        rows = folder_choices([knowledge({'qa': QA, 'web': dict(WEB, status='processing')})])
        self.assertEqual(len(rows), 2)
        self.assertIn('추가 중', rows[0])
        self.assertEqual(folder_choices([knowledge({'qa': dict(QA, status='processing')})]), [])

    def test_parent_works_with_one_source_and_complete_pair_uses_collection(self):
        for sources in ({'qa': QA}, {'web': WEB}, {'qa': QA, 'web': WEB}):
            client = self.client(['release'])
            client._request = Mock(return_value=knowledge(sources))
            client._folder_files = Mock(return_value=[{'type': 'file', 'id': 'ready-file'}])
            files, context = client._knowledge_attachments()
            self.assertEqual(files, [{'type': 'collection', 'id': 'release'}] if len(sources) == 2
                             else [{'type': 'file', 'id': 'ready-file'}])
            if len(sources) == 1:
                self.assertEqual(client._folder_files.call_args.args[1],
                                 {'QA_runner_K'} if 'qa' in sources else {'web-labconnect21'})
            self.assertIn('model-v41-20261223-01', context)

    def test_subfolder_excludes_siblings_and_paginates(self):
        client = self.client(['release::web-labconnect21'])
        client._request = Mock(side_effect=[knowledge({'qa': QA, 'web': WEB}),
            {'items': [{'id': 'qa-file', 'directory_path': 'QA_runner_K'},
                       {'id': 'web-file', 'directory_path': 'web-labconnect21/src/components'}], 'total': 3},
            {'items': [{'id': 'other', 'directory_path': 'web-labconnect21-other'}], 'total': 3}])
        files, context = client._knowledge_attachments()
        self.assertEqual(files, [{'type': 'file', 'id': 'web-file'}])
        self.assertNotIn('QA_runner_K commit', context)
        self.assertEqual(client._request.call_args.kwargs['params'], {'page': 2})

    def test_nested_folder_selection_and_tree_paths_respect_boundaries(self):
        client = self.client(['release::web-labconnect21/src/components'])
        inventory = {'items': [
            {'id': 'component', 'directory_path': 'web-labconnect21/src/components/atom'},
            {'id': 'component-other', 'directory_path': 'web-labconnect21/src/components-other'},
            {'id': 'route', 'directory_path': 'web-labconnect21/src/routes'}], 'total': 3}
        client._request = Mock(side_effect=[knowledge({'web': WEB}), inventory])
        files, _ = client._knowledge_attachments()
        self.assertEqual(files, [{'type': 'file', 'id': 'component'}])
        client._request = Mock(return_value=inventory)
        paths = client.folder_paths('release')
        self.assertIn('web-labconnect21/src', paths)
        self.assertIn('web-labconnect21/src/components/atom', paths)
        self.assertLess(paths.index('web-labconnect21/src'), paths.index('web-labconnect21/src/components/atom'))

    def test_processing_second_source_does_not_block_first_or_include_partial_files(self):
        client = self.client(['release'])
        client._request = Mock(side_effect=[knowledge({'qa': QA, 'web': dict(WEB, status='processing')}),
            {'items': [{'id': 'qa-file', 'directory_path': 'QA_runner_K/verifications'},
                       {'id': 'web-partial', 'directory_path': 'web-labconnect21/src'}], 'total': 2}])
        files, _ = client._knowledge_attachments()
        self.assertEqual(files, [{'type': 'file', 'id': 'qa-file'}])

    def test_unfinished_or_absent_source_and_malformed_release_fail_clearly(self):
        for selection, item in (
            ('release', knowledge({'qa': dict(QA, status='processing')})),
            ('release::web-labconnect21', knowledge({'qa': QA})),
            ('release', {'description': PREFIX+'invalid'})):
            client = self.client([selection])
            client._request = Mock(return_value=item)
            with self.assertRaises(ValueError):
                client._knowledge_attachments()

    def test_chat_payload_uses_selected_folder_and_legacy_ids_still_work(self):
        client = self.client(['release::QA_runner_K'])
        client._request = Mock(side_effect=[knowledge({'qa': QA}),
            {'items': [{'id': 'qa-file', 'directory_path': 'QA_runner_K'}], 'total': 1},
            {'sources': [{'source': {'id': 'qa-file'}}],
             'choices': [{'message': {'content': 'answer'}, 'finish_reason': 'stop'}]}])
        self.assertEqual(client.chat('model', 'original TC'), 'answer')
        payload = client._request.call_args.kwargs['json']
        self.assertEqual(payload['files'], [{'type': 'file', 'id': 'qa-file'}])
        self.assertIn('original TC', payload['messages'][-1]['content'])
        self.assertIn(QA['commit'], payload['messages'][-1]['content'])
        rows = folder_choices([{'id': 'old', 'name': 'Old QA'}])
        self.assertEqual(rows, ['Old QA [old]'])
        old = self.client(['old'])
        old._request = Mock(return_value={'id': 'old'})
        self.assertEqual(old._knowledge_attachments()[0], [{'type': 'collection', 'id': 'old'}])


if __name__ == '__main__':
    unittest.main()
