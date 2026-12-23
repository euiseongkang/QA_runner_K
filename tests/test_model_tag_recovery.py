import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import runner_model_pipeline as runner


class ModelTagRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.remote = self.base / 'origin.git'
        self.repo = self.base / 'work'
        self.repo.mkdir()
        subprocess.run(['git', 'init', '--bare', str(self.remote)], check=True, capture_output=True)
        self.git('init')
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '--allow-empty', '-m', 'first')
        self.sha = self.git('rev-parse', 'HEAD')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def tag(self, name, annotated=False):
        arguments = ['tag', name]
        if annotated:
            arguments = ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                         'tag', '-a', name, '-m', 'model']
        self.git(*arguments)
        self.git('push', 'origin', 'refs/tags/' + name)

    def test_untagged_ci_is_blocked_even_when_the_commit_has_a_remote_model_tag(self):
        tag = 'model-v40-20261118-01'
        self.tag(tag)
        self.git('tag', '-d', tag)
        env = {'BITBUCKET_BUILD_NUMBER': '26', 'BITBUCKET_COMMIT': self.sha}
        with patch.dict(os.environ, env, clear=True), patch.object(runner, 'ROOT', self.repo), \
                patch.object(runner, 'recover_model_tag') as recover:
            with self.assertRaisesRegex(ValueError, '태그가 지정되지 않은'):
                runner.check_model_trigger(self.sha)
            self.assertNotIn('BITBUCKET_TAG', os.environ)
            recover.assert_not_called()

    def test_pipeline_uuid_without_build_number_also_requires_a_tag(self):
        with patch.dict(os.environ, {'BITBUCKET_PIPELINE_UUID': 'pipeline'}, clear=True), \
                patch.object(runner, 'recover_model_tag') as recover:
            with self.assertRaises(ValueError):
                runner.check_model_trigger(self.sha)
            recover.assert_not_called()

    def test_explicit_tag_context_is_preserved(self):
        tag = 'model-v42-20261223-02'
        with patch.dict(os.environ, {'BITBUCKET_TAG': tag, 'BITBUCKET_BUILD_NUMBER': '41'}, clear=True):
            self.assertEqual(runner.check_model_trigger(self.sha), tag)

    def test_annotated_tag_is_resolved_to_commit(self):
        self.tag('model-v40-20261118-01', annotated=True)
        self.assertEqual(runner.recover_model_tag(self.sha, self.repo), 'model-v40-20261118-01')

    def test_untagged_other_commit_and_deleted_remote_tag_cannot_start_training(self):
        self.tag('model-v40-20261118-01')
        self.git('push', 'origin', ':refs/tags/model-v40-20261118-01')
        with self.assertRaises(ValueError):
            runner.recover_model_tag(self.sha, self.repo)
        self.tag('model-v40-20261118-02')
        self.git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '--allow-empty', '-m', 'second')
        with self.assertRaises(ValueError):
            runner.recover_model_tag('HEAD', self.repo)
        with self.assertRaisesRegex(ValueError, '체크아웃'):
            runner.recover_model_tag(self.sha, self.repo)

    def test_multiple_tags_are_not_arbitrarily_selected(self):
        self.tag('model-v40-20261118-01')
        self.tag('model-v40-20261118-02')
        with self.assertRaisesRegex(ValueError, '여러 개'):
            runner.recover_model_tag(self.sha, self.repo)

    def test_actor_check_precedes_tag_recovery(self):
        env = {'BITBUCKET_BUILD_NUMBER': '26', 'QA_MODEL_BUILD_ALLOWED_ACTOR_UUID': 'owner',
               'BITBUCKET_STEP_TRIGGERER_UUID': 'someone-else'}
        with patch.dict(os.environ, env, clear=True), patch.object(runner, 'recover_model_tag') as recover:
            with self.assertRaisesRegex(ValueError, '허용된 계정'):
                runner.check_model_trigger(self.sha)
            recover.assert_not_called()

    def test_explicit_invalid_tag_is_not_replaced_by_a_different_valid_tag(self):
        with patch.dict(os.environ, {'BITBUCKET_TAG': 'bad-tag'}, clear=True), \
                patch.object(runner, 'recover_model_tag') as recover:
            with self.assertRaises(ValueError):
                runner.check_model_trigger(self.sha)
            recover.assert_not_called()

