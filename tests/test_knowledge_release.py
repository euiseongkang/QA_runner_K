import copy
import os
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import knowledge_release as release

TAG = 'model-v41-20261223-01'


class FakeAPI:
    def __init__(self):
        self.knowledge = []
        self.files = []
        self.uploads = {}
        self.directories = {}
        self.fail_wait = False
        self.fail_add = False
        self.completed = set()
        self.fingerprint = 'e'*64
        self.embedding_calls = 0
        self.vector_copies = 0

    def items(self, path):
        return copy.deepcopy(self.knowledge if path == '/api/v1/knowledge/' else
                             [file for file in self.files if file['knowledge_id'] == path.split('/')[4]])

    def request(self, method, path, data=None):
        if path.endswith('/sync/capabilities'):
            return {'snapshot_reuse': 1, 'document_layout': 2, 'embedding_fingerprint': self.fingerprint, 'batch_size': 50}
        if path.endswith('/sync/lookup'):
            found = {}
            for document in data['documents']:
                for identity, uploaded in self.uploads.items():
                    meta = uploaded.get('metadata', {}).get('qa_snapshot', {})
                    if (identity in self.completed and uploaded['filename'] == document['filename']
                            and meta.get('source') == data['source'] and meta.get('path') == document['path']
                            and meta.get('sha256') == document['sha256']
                            and meta.get('embedding_fingerprint') == data['embedding_fingerprint']):
                        found[document['sha256']] = identity
                        break
            return {'files': found, 'embedding_fingerprint': self.fingerprint}
        if path.endswith('/knowledge/create'):
            item = dict(data, id='knowledge-'+str(len(self.knowledge)), access_grants=[{'permission': 'read'}])
            self.knowledge.append(item)
            self.directories[item['id']] = {}
            return copy.deepcopy(item)
        identity = path.split('/')[4]
        directories = self.directories[identity]
        if path.endswith('/sync/diff'):
            return {'directory_map': dict(directories)}
        if path.endswith('/dirs/create'):
            parent = next((p for p, value in directories.items() if value == data['parent_id']), '')
            target = parent+'/'+data['name'] if parent else data['name']
            if target in directories:
                raise AssertionError('duplicate directory')
            directory_id = identity+'-dir-'+str(len(directories))
            directories[target] = directory_id
            return {'id': directory_id}
        if path.endswith('/files/batch/reuse'):
            if self.fail_add:
                raise ValueError('add failed')
            for entry in data['files']:
                if any(f['id'] == entry['file_id'] and f['knowledge_id'] == identity for f in self.files):
                    continue
                self.assert_complete(entry['file_id'])
                doc = self.uploads[entry['file_id']]
                directory = next(p for p, value in directories.items() if value == entry['directory_id'])
                self.files.append({'id': entry['file_id'], 'filename': doc['filename'],
                                   'directory_path': directory, 'knowledge_id': identity})
                self.vector_copies += 1
            return {'status': True, 'reused_embeddings': True}
        if path.endswith('/update'):
            knowledge = next(k for k in self.knowledge if k['id'] == identity)
            knowledge.update(data)
            return copy.deepcopy(knowledge)
        raise AssertionError(path)

    def upload(self, doc):
        identity = 'file-'+str(len(self.uploads))
        self.uploads[identity] = doc
        return identity

    def wait(self, identity, deadline):
        if self.fail_wait:
            raise TimeoutError('temporary processing timeout')
        if identity not in self.completed:
            self.embedding_calls += 1
            self.completed.add(identity)

    def assert_complete(self, identity):
        if identity not in self.completed:
            raise AssertionError('cannot copy unfinished vectors')


class SourceFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root/'repo'
        self.repo.mkdir()
        self.command('init', '-b', 'develop')
        self.write('package.json', '{"version":"2.1.2"}')
        self.write('README.md', 'product source')
        self.write('src/routes/patients.tsx', 'import { Search } from "../components/search";\nexport const patients = Search;')
        self.write('src/components/search.tsx', 'export const Search = "검색";')
        self.write('src/locales/ko/search.json', '{"search":"검색"}')
        self.write('src/services/search.ts', 'export const search = () => [];')
        self.write('src/styles/search.css', '.search {color: red}')
        self.write('src/credentials.ts', 'DO_NOT_UPLOAD')
        self.write('.env.development', 'DO_NOT_UPLOAD_ENV')
        self.write('src/assets/large.json', 'DO_NOT_UPLOAD_ASSET')
        self.write('src/__fixtures__/patient.json', 'DO_NOT_UPLOAD_PATIENT')
        self.write('qa_runner_k_gui.py', 'APP_VERSION = "0.41.0"\ndef build_rule_actions(tc):\n    return []\ndef private_login():\n    return "DO_NOT_UPLOAD_LOGIN"\n')
        self.write('TC_EXECUTION_RULES.md', 'preserve original TC')
        self.write('tc_optimization.py', 'prompt = "rules"')
        self.commit()
        self.sha = self.command('rev-parse', 'HEAD')
        self.command('tag', '-a', TAG, '-m', 'release')
        self.command('update-ref', 'refs/remotes/origin/develop', self.sha)

    def command(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), '-c', 'user.name=Test',
            '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false',
            *args], text=True, stderr=subprocess.DEVNULL).strip()

    def write(self, path, text):
        target = self.repo/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self):
        self.command('add', '.')
        self.command('commit', '-m', 'fixture')

    def test_web_tag_checks_ancestry_annotated_tag_and_exact_commit(self):
        self.assertEqual(release.resolve_source(self.repo, 'web', TAG, self.sha, fetch=False), self.sha)
        self.command('switch', '-c', 'feature')
        self.write('src/components/new.tsx', 'export const newFeature = 1;')
        self.commit()
        tag = 'model-v41-20261223-02'
        self.command('tag', tag)
        with self.assertRaisesRegex(ValueError, 'develop'):
            release.resolve_source(self.repo, 'web', tag, 'HEAD', fetch=False)
        with self.assertRaisesRegex(ValueError, '태그 커밋'):
            release.resolve_source(self.repo, 'web', TAG, 'HEAD', fetch=False)

    def test_missing_tag_and_bad_tag_are_rejected(self):
        for tag in ('', 'model-v41-20260230-01', 'model-v41-20261223-1', 'model-v41-20261223-01-extra'):
            with self.assertRaises(ValueError):
                release.resolve_source(self.repo, 'web', tag, 'HEAD', fetch=False)
        with self.assertRaises(ValueError):
            release.resolve_source(self.repo, 'qa', 'model-v41-20261223-09', 'HEAD', fetch=False)

    def test_real_fetch_from_shallow_tag_clone_finds_remote_develop(self):
        self.write('src/components/later.tsx', 'export const later = 1;')
        self.commit()
        remote = self.root/'origin.git'
        subprocess.run(['git', 'clone', '--bare', str(self.repo), str(remote)],
                       check=True, capture_output=True)
        clone = self.root/'shallow'
        subprocess.run(['git', 'clone', '--depth', '1', '--branch', TAG,
                        remote.as_uri(), str(clone)], check=True, capture_output=True)
        self.assertEqual(release.git(clone, 'rev-parse', '--is-shallow-repository').strip(), 'true')
        self.assertEqual(release.resolve_source(clone, 'web', TAG, self.sha), self.sha)
        self.assertEqual(release.git(clone, 'rev-parse', '--is-shallow-repository').strip(), 'false')

    def test_web_bundle_uses_committed_files_and_preserves_origin_and_imports(self):
        before, docs, manifest = release.build_source(self.repo, self.sha, 'web', TAG)
        self.write('src/components/search.tsx', 'UNCOMMITTED')
        after, docs_after, _ = release.build_source(self.repo, self.sha, 'web', TAG)
        self.assertEqual(before, after)
        self.assertEqual(docs, docs_after)
        text = '\n'.join(d['payload'].decode() for d in docs)
        for value in ('검색', '../components/search', 'src/components/search.tsx', '제품 요구사항'):
            self.assertIn(value, text)
        self.assertEqual(before['commit'], self.sha)
        self.assertNotIn('태그: '+TAG, text)
        self.assertNotIn('원본 커밋: '+self.sha, text)
        for value in ('DO_NOT_UPLOAD', 'UNCOMMITTED'):
            self.assertNotIn(value, text)
        paths = {f['path'] for f in manifest}
        self.assertIn('src/styles/search.css', paths)
        self.assertIn('src/locales/ko/search.json', paths)
        self.assertTrue(all(d['path'].startswith('web-labconnect21') for d in docs))

    def test_qa_bundle_excludes_gui_login_and_configuration(self):
        info, docs, _ = release.build_source(self.repo, self.sha, 'qa', TAG)
        text = '\n'.join(d['payload'].decode() for d in docs)
        self.assertEqual(info['version'], '0.41.0')
        self.assertIn('build_rule_actions', text)
        self.assertNotIn('DO_NOT_UPLOAD_LOGIN', text)
        self.assertNotIn('DO_NOT_UPLOAD_ENV', text)

    def test_either_source_can_arrive_first_then_merge_idempotently(self):
        for order in (('qa', 'web'), ('web', 'qa')):
            with self.subTest(order=order):
                api = FakeAPI()
                for role in order:
                    out = self.root/(''.join(order))/role
                    out.mkdir(parents=True)
                    info, docs, _ = release.build_source(self.repo, self.sha, role, TAG)
                    result = release.sync_source(api, TAG, role, info, docs, out, 20)
                    self.assertEqual(result['sources'][role]['status'], 'complete')
                    self.assertEqual(len(result['sources']), 1 if role == order[0] else 2)
                    count = len(api.uploads)
                    release.sync_source(api, TAG, role, info, docs, out, 20)
                    self.assertEqual(len(api.uploads), count)
                self.assertEqual(len(api.knowledge), 1)
                self.assertIn('QA_runner_K', api.directories['knowledge-0'])
                self.assertIn('web-labconnect21/src/components', api.directories['knowledge-0'])
                self.assertEqual(api.knowledge[0]['access_grants'], [{'permission': 'read'}])

    def test_failed_second_source_preserves_first_and_retry_reuses_upload(self):
        api = FakeAPI()
        for role in ('qa', 'web'):
            out = self.root/role
            out.mkdir()
            info, docs, _ = release.build_source(self.repo, self.sha, role, TAG)
            if role == 'web':
                api.fail_wait = True
                with self.assertRaises(TimeoutError):
                    release.sync_source(api, TAG, role, info, docs, out, 20)
                meta = release.metadata(api.knowledge[0], TAG)
                self.assertEqual(meta['sources']['qa']['status'], 'complete')
                self.assertEqual(meta['sources']['web']['status'], 'processing')
                api.fail_wait = False
            release.sync_source(api, TAG, role, info, docs, out, 20)
        self.assertEqual(len(api.uploads), len(api.files))

    def test_same_tag_accepts_different_repository_commits(self):
        api = FakeAPI()
        qa_info, qa_docs, _ = release.build_source(self.repo, self.sha, 'qa', TAG)
        out = self.root/'qa'
        out.mkdir()
        release.sync_source(api, TAG, 'qa', qa_info, qa_docs, out, 20)
        self.write('src/components/new.tsx', 'export const newFeature = 2;')
        self.commit()
        web_sha = self.command('rev-parse', 'HEAD')
        web_info, web_docs, _ = release.build_source(self.repo, web_sha, 'web', TAG)
        out = self.root/'web'
        out.mkdir()
        result = release.sync_source(api, TAG, 'web', web_info, web_docs, out, 20)
        self.assertEqual(result['sources']['qa']['commit'], self.sha)
        self.assertEqual(result['sources']['web']['commit'], web_sha)
        self.assertNotEqual(self.sha, web_sha)

    def test_new_tags_reuse_unchanged_files_and_vectors_and_keep_full_snapshots(self):
        api = FakeAPI()
        def sync(tag, sha):
            info, docs, _ = release.build_source(self.repo, sha, 'web', tag)
            out = self.root/tag
            out.mkdir()
            return release.sync_source(api, tag, 'web', info, docs, out, 20), docs
        first, first_docs = sync(TAG, self.sha)
        first_ids = {file['id'] for file in api.files if file['knowledge_id'] == first['knowledge_id']}
        initial_embedding_calls = api.embedding_calls
        self.write('src/components/search.tsx', 'export const Search = "변경 검색";')
        self.commit()
        second_sha = self.command('rev-parse', 'HEAD')
        second, second_docs = sync('model-v41-20261223-02', second_sha)
        self.assertEqual(second['transfer']['uploaded'], 1)
        self.assertEqual(second['transfer']['reused'], len(second_docs)-1)
        self.assertEqual(api.embedding_calls-initial_embedding_calls, 1)
        second_files = [file for file in api.files if file['knowledge_id'] == second['knowledge_id']]
        self.assertEqual(len(second_files), len(second_docs))
        self.assertEqual(len(first_ids & {file['id'] for file in second_files}), len(first_docs)-1)
        # A new tag on exactly the same source transfers no documents and does
        # not call an embedding provider, but still has the complete inventory.
        calls = api.embedding_calls
        third, third_docs = sync('model-v41-20261223-03', second_sha)
        self.assertEqual(third['transfer']['uploaded'], 0)
        self.assertEqual(third['transfer']['reused'], len(third_docs))
        self.assertEqual(api.embedding_calls, calls)
        self.assertEqual(len([file for file in api.files if file['knowledge_id'] == third['knowledge_id']]), len(third_docs))
        self.assertEqual(first_ids, {file['id'] for file in api.files if file['knowledge_id'] == first['knowledge_id']})

    def test_deleted_or_renamed_files_only_change_new_snapshot(self):
        api = FakeAPI()
        original_info, original_docs, _ = release.build_source(self.repo, self.sha, 'web', TAG)
        out = self.root/'original';out.mkdir()
        original = release.sync_source(api, TAG, 'web', original_info, original_docs, out, 20)
        (self.repo/'src/services/search.ts').unlink()
        (self.repo/'src/components/search.tsx').rename(self.repo/'src/components/find.tsx')
        self.commit()
        tag = 'model-v41-20261223-02'
        info, docs, _ = release.build_source(self.repo, self.command('rev-parse', 'HEAD'), 'web', tag)
        out = self.root/'next';out.mkdir()
        current = release.sync_source(api, tag, 'web', info, docs, out, 20)
        old_names = {file['filename'] for file in api.files if file['knowledge_id'] == original['knowledge_id']}
        new_names = {file['filename'] for file in api.files if file['knowledge_id'] == current['knowledge_id']}
        self.assertTrue(any(name.startswith('search.ts.part') for name in old_names))
        self.assertFalse(any(name.startswith('search.ts.part') or name.startswith('search.tsx.part') for name in new_names))
        self.assertTrue(any(name.startswith('find.tsx.part') for name in new_names))
        self.assertEqual(current['transfer']['uploaded'], 2)  # renamed file + source path index

    def test_embedding_profile_change_does_not_reuse_incompatible_vectors(self):
        api = FakeAPI()
        for number in (1, 2):
            tag = f'model-v41-20261223-{number:02d}'
            info, docs, _ = release.build_source(self.repo, self.sha, 'web', tag)
            out = self.root/tag;out.mkdir()
            api.fingerprint = str(number)*64
            result = release.sync_source(api, tag, 'web', info, docs, out, 20)
            self.assertEqual(result['transfer']['uploaded'], len(docs))
            self.assertEqual(result['transfer']['reused'], 0)

    def test_missing_reuse_api_fails_before_creating_any_collection(self):
        api = FakeAPI()
        api.request = Mock(side_effect=ValueError('not deployed'))
        info, docs, _ = release.build_source(self.repo, self.sha, 'web', TAG)
        with self.assertRaisesRegex(ValueError, '증분 지식 API'):
            release.sync_source(api, TAG, 'web', info, docs, self.root, 20)
        self.assertEqual(api.knowledge, [])
        self.assertEqual(api.uploads, {})

    def test_same_tag_rejects_different_profiles_between_repositories(self):
        api = FakeAPI()
        info, docs, _ = release.build_source(self.repo, self.sha, 'qa', TAG)
        release.sync_source(api, TAG, 'qa', info, docs, self.root, 20)
        before = copy.deepcopy(api.knowledge)
        api.fingerprint = 'f'*64
        info, docs, _ = release.build_source(self.repo, self.sha, 'web', TAG)
        with self.assertRaisesRegex(ValueError, '다른 소스와 임베딩'):
            release.sync_source(api, TAG, 'web', info, docs, self.root, 20)
        self.assertEqual(api.knowledge, before)

    def test_moved_tag_or_foreign_collection_is_never_overwritten(self):
        api = FakeAPI()
        out = self.root/'state'
        out.mkdir()
        info, docs, _ = release.build_source(self.repo, self.sha, 'web', TAG)
        release.sync_source(api, TAG, 'web', info, docs, out, 20)
        with self.assertRaisesRegex(ValueError, '새 태그'):
            release.sync_source(api, TAG, 'web', dict(info, commit='b'*40), docs, out, 20)
        api.knowledge[0]['description'] = 'another system'
        with self.assertRaisesRegex(ValueError, '덮어쓰지'):
            release.sync_source(api, TAG, 'web', info, docs, out, 20)

    def test_lock_serializes_the_same_tag(self):
        lock_dir = self.root/'locks'
        with release.release_lock(lock_dir, TAG, 1):
            with self.assertRaisesRegex(ValueError, '실행 중'):
                with release.release_lock(lock_dir, TAG, 0):
                    self.fail('must not obtain second lock')

    def test_web_mirror_is_identical(self):
        original = Path(release.__file__).resolve()
        mirror = original.parent.parent/'web-labconnect21/scripts/ci/knowledge_release.py'
        if not mirror.exists():
            self.skipTest('web checkout unavailable')
        self.assertEqual(original.read_bytes(), mirror.read_bytes())


class APITests(unittest.TestCase):
    def test_untagged_or_mismatched_ci_is_rejected_before_git_and_api_access(self):
        for context in ({'BITBUCKET_BUILD_NUMBER': '42'},
                        {'BITBUCKET_PIPELINE_UUID': 'pipeline'},
                        {'BITBUCKET_BUILD_NUMBER': '42', 'BITBUCKET_TAG': 'model-v42-20261223-02'}):
            with self.subTest(context=context), patch.dict(os.environ, context, clear=True), \
                    patch.object(release, 'resolve_source') as source, patch.object(release, 'API') as api, \
                    tempfile.TemporaryDirectory() as directory:
                out = Path(directory)/'output'
                code = release.main(['--source', 'qa', '--tag', TAG, '--output', str(out)])
                self.assertEqual(code, 1)
                source.assert_not_called()
                api.assert_not_called()
                self.assertFalse(out.exists())

    def test_trigger_check_has_no_bundle_output_or_api_side_effects(self):
        with patch.dict(os.environ, {'BITBUCKET_BUILD_NUMBER': '41', 'BITBUCKET_TAG': TAG}, clear=True), \
                patch.object(release, 'resolve_source', return_value='a'*40), \
                patch.object(release, 'build_source') as bundle, patch.object(release, 'API') as api, \
                tempfile.TemporaryDirectory() as directory:
            out = Path(directory)/'output'
            code = release.main(['--source', 'qa', '--check-trigger-only', '--output', str(out)])
            self.assertEqual(code, 0)
            bundle.assert_not_called()
            api.assert_not_called()
            self.assertFalse(out.exists())

    def test_pagination_past_old_100_page_limit_and_http_index_failure(self):
        api = release.API('http://localhost:8080', 'test')
        api.request = Mock(side_effect=[{'items': [{'id': str(i)}], 'total': 120} for i in range(120)])
        self.assertEqual(len(list(api.items('/files'))), 120)
        api.request = Mock(return_value={'status': 'failed'})
        with self.assertRaises(release.IndexingFailed):
            api.wait('file', release.time.monotonic()+5)


if __name__ == '__main__':
    unittest.main()
