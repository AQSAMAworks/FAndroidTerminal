# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.request
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import artifacts
from publish_preview import StripCrossHostAuth, fetch_build, validate_source

class PreviewPublisherTest(unittest.TestCase):
    def fixtures(self):
        sha = 'a' * 40
        run = {'id':10,'run_attempt':1,'run_number':3,'event':'pull_request','conclusion':'success','path':'.github/workflows/ci.yml','head_repository':{'full_name':'owner/repo'},'head_sha':sha,'pull_requests':[{'number':2}]}
        meta = {'repository':'owner/repo','run_id':10,'run_attempt':1,'pr':2,'commit':sha,'version_code':1003}
        pr = {'number':2,'state':'open','head':{'sha':sha,'repo':{'full_name':'owner/repo'}}}
        return run,meta,pr

    def test_only_current_same_repository_pr_can_be_signed(self):
        run,meta,pr = self.fixtures()
        validate_source(run,meta,pr,'owner/repo')
        for change in [('head',{'sha':'b'*40,'repo':{'full_name':'owner/repo'}}), ('state','closed')]:
            changed = {**pr, change[0]:change[1]}
            with self.assertRaises(ValueError): validate_source(run,meta,changed,'owner/repo')
        with self.assertRaises(ValueError): validate_source(run,{**meta,'version_code':1},pr,'owner/repo')
        with self.assertRaises(ValueError): validate_source({**run,'head_repository':{'full_name':'other/fork'}},meta,pr,'owner/repo')
        with self.assertRaises(ValueError): validate_source({**run,'path':'.github/workflows/other.yml'},meta,pr,'owner/repo')

    def build(self, extra=None, corrupt=False, large=False):
        """What the store lists and what it hands out for a PR build."""
        data = {'unsigned-preview.apk':b'preview','bootstrap-debug.apk':b'debug'}
        meta = {'sha256':{name:hashlib.sha256(value).hexdigest() for name,value in data.items()}}
        if corrupt: meta['sha256']['unsigned-preview.apk'] = '0'*64
        data['build.json'] = json.dumps(meta).encode()
        if extra: data[extra] = b'extra'
        listed = [{'name':name,'size':300*1024*1024 if large else len(value)} for name,value in data.items()]
        def download(run, name, directory):
            for file,value in data.items(): (directory/file).write_bytes(value)
        return mock.patch.multiple(artifacts, files=lambda *_: listed, download=download)

    def test_fixed_build_contract_and_digests(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.build(): self.assertIn('sha256',fetch_build(10,Path(folder)))
            for wrong in [self.build('../escape'),self.build('run.sh'),self.build(corrupt=True),self.build(large=True)]:
                with wrong, self.assertRaises(ValueError): fetch_build(10,Path(folder))

    def test_a_run_that_built_nothing_publishes_nothing(self):
        with mock.patch.object(artifacts,'files',side_effect=artifacts.Missing):
            self.assertIsNone(fetch_build(10,Path('unused')))

    def test_cross_host_redirect_drops_authorization(self):
        handler = StripCrossHostAuth()
        request = urllib.request.Request('https://api.github.com/artifact',headers={'Authorization':'Bearer example'})
        redirected = handler.redirect_request(request,None,302,'Found',{},'https://objects.githubusercontent.com/file')
        self.assertIsNone(redirected.get_header('Authorization'))
        same_host = handler.redirect_request(request,None,302,'Found',{},'https://api.github.com/next')
        self.assertEqual('Bearer example',same_host.get_header('Authorization'))

if __name__ == '__main__': unittest.main()
