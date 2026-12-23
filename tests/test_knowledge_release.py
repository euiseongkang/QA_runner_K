import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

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

    def items(self, path):
        return copy.deepcopy(self.knowledge if path == '/api/v1/knowledge/' else self.files)

    def request(self, method, path, data=None):
        if path.endswith('/knowledge/create'):
            item = dict(data, id='knowledge-id', access_grants=[{'permission': 'read'}])
            self.knowledge.append(item)
            return copy.deepcopy(item)
        if path.endswith('/sync/diff'):
            return {'directory_map': dict(self.directories)}
        if path.endswith('/dirs/create'):
            parent = next((p for p, identity in self.directories.items() if identity == data['parent_id']), '')
            target = parent+'/'+data['name'] if parent else data['name']
            if target in self.directories:
                raise AssertionError('duplicate directory')
            identity = 'dir-'+str(len(self.directories))
            self.directories[target] = identity
            return {'id': identity}
        if path.endswith('/file/add'):
            if self.fail_add:
                raise ValueError('add failed')
            doc = self.uploads[data['file_id']]
            directory = next(p for p, identity in self.directories.items() if identity == data['directory_id'])
            self.files.append({'id': data['file_id'], 'filename': doc['filename'], 'directory_path': directory})
            return {}
        if path.endswith('/update'):
            self.knowledge[0].update(data)
            return copy.deepcopy(self.knowledge[0])
        raise AssertionError(path)

    def upload(self, doc):
        identity = 'file-'+str(len(self.uploads))
        self.uploads[identity] = doc
        return identity

    def wait(self, identity, deadline):
        if self.fail_wait:
            raise TimeoutError('temporary processing timeout')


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
        for value in ('검색', '../components/search', self.sha, TAG, '제품 요구사항'):
            self.assertIn(value, text)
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
                self.assertIn('QA_runner_K', api.directories)
                self.assertIn('web-labconnect21/src/components', api.directories)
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
    def test_pagination_past_old_100_page_limit_and_http_index_failure(self):
        api = release.API('http://localhost:8080', 'test')
        api.request = Mock(side_effect=[{'items': [{'id': str(i)}], 'total': 120} for i in range(120)])
        self.assertEqual(len(list(api.items('/files'))), 120)
        api.request = Mock(return_value={'status': 'failed'})
        with self.assertRaises(release.IndexingFailed):
            api.wait('file', release.time.monotonic()+5)


if __name__ == '__main__':
    unittest.main()
