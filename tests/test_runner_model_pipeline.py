import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import runner_model_pipeline as pipeline
from tests.training_fixtures import write_reviewed_export

class RunnerModelTests(unittest.TestCase):
    def test_release_name_follows_tag_and_preserves_weight_origin(self):
        self.assertEqual(pipeline.release_model_name('0.40.0', 'model-v42-20261223-03'), 'qa-tc-optimizer-v42')
        self.assertEqual(pipeline.release_model_name('0.42.0', ''), 'qa-tc-optimizer-v42')
        self.assertEqual(pipeline.release_model_name('0.42.0', 'model-v0.42.0-20261223-03'), 'qa-tc-optimizer-v0.42.0')
        old={'name':'qa-tc-optimizer-v40','training_commit':'old','gguf':'old.gguf'}
        candidate={'latest':old}
        pipeline.set_release_identity(candidate,'qa-tc-optimizer-v42','model-v42-20261223-03')
        self.assertEqual(candidate['latest']['weights_name'], 'qa-tc-optimizer-v40')
        self.assertEqual(candidate['latest']['training_commit'], 'old')
        self.assertEqual(candidate['latest']['gguf'], 'old.gguf')
        self.assertEqual(old['name'], 'qa-tc-optimizer-v40')

    def test_unchanged_dataset_publishes_tag_version_without_training_including_retry(self):
        for existing_candidate in (False, True):
            with self.subTest(existing_candidate=existing_candidate), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                dataset=self.dataset(root,'qa_tc_dataset_20261223')
                registry={'latest':{'name':'qa-tc-optimizer-v40','fused_model':'base',
                    'dataset_sha256':pipeline.dataset_hash(dataset),'training_commit':'original-training'},'history':[]}
                cache=root/'finetuning/.runner';cache.mkdir()
                (cache/'model_registry.json').write_text(json.dumps(registry))
                if existing_candidate:
                    work=cache/'runs'/('a'*40);work.mkdir(parents=True)
                    (work/'candidate_registry.json').write_text(json.dumps(dict(registry,export_sha256=pipeline.dataset_hash(dataset))))
                python=root/'python';python.touch()
                llama=root/'llama';llama.mkdir();(llama/'convert_hf_to_gguf.py').touch()
                args=argparse.Namespace(artifact_root=str(root),commit='HEAD',training_python=str(python),
                    llama_cpp=str(llama),iters=20,dry_run=False,distribution_python='python')
                def publish(command):
                    self.assertEqual(Path(command[1]).name,'distribution_package.py')
                    value=json.loads(Path(command[command.index('--model-registry')+1]).read_text())
                    self.assertEqual(value['latest']['name'],'qa-tc-optimizer-v42')
                    self.assertEqual(value['latest']['weights_name'],'qa-tc-optimizer-v40')
                    self.assertEqual(value['latest']['training_commit'],'original-training')
                with patch.object(pipeline,'check_model_trigger',return_value='model-v42-20261223-03'), \
                     patch.object(pipeline,'build_bundle',return_value=({'commit':'a'*40,'version':'0.42.0'},b'')), \
                     patch.object(pipeline,'verify_model'),patch.object(pipeline,'check_training_environment'), \
                     patch.object(pipeline,'run',side_effect=publish) as run:
                    pipeline.pipeline(args)
                self.assertEqual(run.call_count,1)
                self.assertEqual(json.loads((cache/'model_registry.json').read_text())['latest']['name'],'qa-tc-optimizer-v42')

    def test_training_interpreter_preserves_venv_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            system=root/'system-python';system.touch()
            venv=root/'venv/bin/python';venv.parent.mkdir(parents=True);venv.symlink_to(system)
            self.assertEqual(pipeline.training_interpreter(venv),venv)
            self.assertNotEqual(pipeline.training_interpreter(venv),venv.resolve())

    def dataset(self, root, name):
        return write_reviewed_export(root/'finetuning'/name)

    def test_latest_complete_export_and_content_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            self.dataset(root,'qa_tc_dataset_20261012_a')
            latest=self.dataset(root,'qa_tc_dataset_20261013_b')
            (root/'finetuning/qa_tc_dataset_20261014_partial').mkdir()
            self.assertEqual(pipeline.select_dataset(root),latest)
            before=pipeline.dataset_hash(latest)
            (latest/'train.jsonl').write_text('{"messages":[{"content":"changed"}]}\n')
            self.assertNotEqual(pipeline.dataset_hash(latest),before)

    def scenario(self,root,fail=False):
        self.dataset(root,'qa_tc_dataset_20261013_b')
        python=root/'finetuning/.venv/bin/python';python.parent.mkdir(parents=True);python.touch()
        llama=root/'llama';llama.mkdir();(llama/'convert_hf_to_gguf.py').touch()
        args=argparse.Namespace(artifact_root=str(root),commit='HEAD',training_python=None,
            llama_cpp=str(llama),iters=20,dry_run=False,distribution_python='distribution-python')
        registry={'latest':{'name':'v33','fused_model':'base','modelfile':'Modelfile'},'history':[]}
        events=[]
        def execute(command):
            if Path(command[1]).name=='distribution_package.py':
                events.append('publish')
                candidate=Path(command[command.index('--model-registry')+1])
                self.assertEqual(json.loads(candidate.read_text())['latest']['name'],'qa-tc-optimizer-v35')
                if fail:raise ValueError('upload failed')
                return
            stage=command[2];events.append(stage)
            snapshot=Path(command[command.index('--dataset')+1]);state=snapshot/'model_release.json'
            if stage=='train':
                plan={'name':'qa-tc-optimizer-v35','base_model':str(root/'base'),'stage':'train',
                    'fused_model':str(snapshot/'fused'),'gguf':str(snapshot/'new.gguf'),
                    'modelfile':str(snapshot/'Modelfile'),'template_source':str(root/'Modelfile')}
            else:
                plan=json.loads(state.read_text());plan['stage']=stage
            state.write_text(json.dumps(plan))
        with patch.object(pipeline,'build_bundle',return_value=({'commit':'a'*40,'version':'0.35.0'},b'')), \
             patch.object(pipeline,'git',return_value=json.dumps(registry)),patch.object(pipeline,'verify_model'), \
             patch.object(pipeline,'check_training_environment'), \
             patch.object(pipeline.release,'modelfile',return_value='FROM ./new.gguf'),patch.object(pipeline,'run',side_effect=execute):
            if fail:
                with self.assertRaisesRegex(ValueError,'upload failed'):pipeline.pipeline(args)
            else:
                pipeline.pipeline(args)
                self.assertEqual(events,['train','post','gguf','publish'])
                events.clear();pipeline.pipeline(args)
                self.assertEqual(events,['publish'])
        return json.loads((root/'finetuning/.runner/model_registry.json').read_text())

    def test_train_post_gguf_publish_then_promote_and_no_retraining(self):
        with tempfile.TemporaryDirectory() as directory:
            registry=self.scenario(Path(directory))
            self.assertEqual(registry['latest']['stage'],'published')
            self.assertEqual(registry['latest']['name'],'qa-tc-optimizer-v35')
            self.assertEqual(registry['history'][0]['name'],'v33')

    def test_failed_publish_preserves_previous_base(self):
        with tempfile.TemporaryDirectory() as directory:
            registry=self.scenario(Path(directory),True)
            self.assertEqual(registry['latest']['name'],'v33')

    def test_old_export_stops_before_training_environment_or_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            folder=self.dataset(root,'qa_tc_dataset_20261013_b')
            report=json.loads((folder/'export_summary.json').read_text())
            report['schema_version']=2
            (folder/'export_summary.json').write_text(json.dumps(report))
            args=argparse.Namespace(artifact_root=str(root),commit='HEAD',training_python=None,
                llama_cpp=str(root/'llama'),iters=20,dry_run=False,distribution_python='python')
            registry={'latest':{'name':'v33','fused_model':'base','modelfile':'Modelfile'},'history':[]}
            with patch.object(pipeline,'build_bundle',return_value=({'commit':'a'*40,'version':'0.35.0'},b'')), \
                 patch.object(pipeline,'git',return_value=json.dumps(registry)), \
                 patch.object(pipeline,'check_training_environment') as environment, \
                 patch.object(pipeline,'run') as run:
                with self.assertRaisesRegex(ValueError,'이전 형식'):
                    pipeline.pipeline(args)
            environment.assert_not_called()
            run.assert_not_called()
            self.assertFalse((root/'finetuning/.runner/model_registry.json').exists())
