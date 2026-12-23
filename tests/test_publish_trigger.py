import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import runner_model_pipeline as runner

ROOT = Path(__file__).resolve().parents[1]


class PublishTriggerTests(unittest.TestCase):
    def invoke(self, arguments=(), tag='', enabled='1'):
        with tempfile.TemporaryDirectory() as directory:
            python = Path(directory) / 'python'
            python.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            python.chmod(0o700)
            env = dict(os.environ, QA_DISTRIBUTION_PYTHON=str(python),
                       QA_DRIVE_PUBLISH_ENABLED=enabled, BITBUCKET_COMMIT='commit', BITBUCKET_TAG=tag)
            return subprocess.run(['bash',str(ROOT/'scripts/publish_distribution.sh'),*arguments],
                                  env=env,text=True,capture_output=True)

    def test_explicit_local_knowledge_publish_does_not_train(self):
        for tag in ('', 'model-v35-20261014-01'):
            result=self.invoke(tag=tag)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout.splitlines(),['distribution_package.py','--commit','commit','--upload'])
            self.assertNotIn('runner_model_pipeline',result.stdout)

    def test_model_mode_dispatches_to_single_runner_tag_check(self):
        result=self.invoke(['--model'])
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('runner_model_pipeline',result.stdout)
        result=self.invoke(['--model'],tag='model-v35-20261014-01')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('runner_model_pipeline.py',result.stdout)

    def test_v40_tag_and_manual_rerun_use_the_same_runner(self):
        result=self.invoke(['--model'],tag='model-v40-20261118-01')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('runner_model_pipeline.py',result.stdout)
        result=self.invoke(['--model'])
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('runner_model_pipeline.py',result.stdout)

    def test_direct_runner_from_branch_is_blocked_before_dataset_access(self):
        env={'BITBUCKET_BUILD_NUMBER':'12','BITBUCKET_TAG':''}
        with patch.dict(os.environ,env,clear=True),patch.object(runner,'select_dataset') as dataset, \
             patch.object(runner,'recover_model_tag',side_effect=ValueError('모델 태그 없음')):
            with self.assertRaisesRegex(ValueError,'태그'):runner.pipeline(None)
            dataset.assert_not_called()

    def test_untagged_ci_cannot_publish_knowledge_or_models(self):
        with patch.dict(os.environ, {'BITBUCKET_PIPELINE_UUID': 'pipeline', 'BITBUCKET_TAG': ''}, clear=True):
            for arguments in ([], ['--model']):
                result = self.invoke(arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('태그', result.stderr)
                self.assertNotIn('distribution_package.py', result.stdout)
                self.assertNotIn('runner_model_pipeline.py', result.stdout)

    def test_disabled_model_upload_is_not_reported_as_success(self):
        self.assertNotEqual(self.invoke(['--model'], tag='model-v40-20261118-01', enabled='0').returncode, 0)
        self.assertEqual(self.invoke(enabled='0').returncode, 0)

    def test_valid_tag_and_optional_actor_allowlist(self):
        env={'BITBUCKET_BUILD_NUMBER':'12','BITBUCKET_TAG':'model-v35-20261014-01',
             'QA_MODEL_BUILD_ALLOWED_ACTOR_UUID':'{owner}', 'BITBUCKET_STEP_TRIGGERER_UUID':'{other}'}
        with patch.dict(os.environ,env,clear=True):
            with self.assertRaisesRegex(ValueError,'허용된 계정'):runner.check_model_trigger()
            os.environ['BITBUCKET_STEP_TRIGGERER_UUID']='owner'
            self.assertEqual(runner.check_model_trigger(),env['BITBUCKET_TAG'])
            os.environ['BITBUCKET_TAG']='v0.35.0'
            with self.assertRaises(ValueError):runner.check_model_trigger()

    def test_main_only_mirrors_and_tag_steps_require_a_tag_context(self):
        import yaml
        config=yaml.safe_load((ROOT/'bitbucket-pipelines.yml').read_text())['pipelines']
        self.assertEqual(set(config), {'branches', 'tags'})
        self.assertEqual(set(config['branches']), {'main'})
        main = config['branches']['main']
        self.assertEqual(len(main), 1)
        mirror = main[0]['step']
        self.assertNotIn('condition', mirror)
        self.assertIn('git push github HEAD:main', mirror['script'])
        main_script = '\n'.join(mirror['script'])
        for command in ('rag_sync.py', 'knowledge_release.py', 'publish_distribution.sh', 'runner_model_pipeline.py'):
            self.assertNotIn(command, main_script)
        self.assertEqual(set(config['tags']), {'model-v*'})
        steps=[item['step'] for item in config['tags']['model-v*']]
        self.assertEqual(len(steps), 2)
        for step in steps:
            self.assertEqual(step['condition']['state'], 'glob(BITBUCKET_TAG, "model-v*")')
            self.assertEqual(step['runs-on'], ['self.hosted', 'macos'])
            self.assertIn('knowledge_release.py', step['script'][0])
        release=steps[0]
        self.assertEqual(release['script'], ['python3 knowledge_release.py --source qa --commit "$BITBUCKET_COMMIT" --tag "$BITBUCKET_TAG"'])
        self.assertIn('--check-trigger-only', steps[1]['script'][0])
        self.assertFalse(any('git push github' in line for step in steps for line in step['script']))
        self.assertEqual(steps[1]['script'][-2:], ['python3 rag_sync.py --commit "$BITBUCKET_COMMIT"',
                                                 'bash scripts/publish_distribution.sh --model'])
