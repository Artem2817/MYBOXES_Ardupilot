"""Offline copies of real manifest/asset formats; never create GitHub releases."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zlib

SCRIPTS = Path(__file__).parents[1]
sys.path.insert(0, str(SCRIPTS))
import sync_release_registry as sync
import release_status as status
import build_myboxes_release as builder

SITE = SCRIPTS.parents[1] / 'site/firmware-download'
COMMIT = 'a' * 40
UPSTREAM = 'b' * 40


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hexfile(segments):
    lines = []
    def record(kind, offset, data=b''):
        value = bytes([len(data)]) + offset.to_bytes(2, 'big') + bytes([kind]) + data
        return b':' + (value + bytes([-sum(value) % 256])).hex().encode()
    for address, data in segments:
        for offset in range(0, len(data), 16):
            absolute = address + offset
            lines += [record(4, 0, (absolute >> 16).to_bytes(2, 'big')),
                      record(0, absolute & 65535, data[offset:offset + 16])]
    return b'\n'.join(lines + [record(1, 0)]) + b'\n'


class FakeGitHub:
    def __init__(self):
        self.rows = {repo: [] for repo in sync.REPOS}
        self.data = {}
        self.manifests = {}
        self.calls = 0
        self.ancestry = 'ahead'
        self.offline = False

    def releases(self, repo):
        if self.offline:
            raise OSError('offline')
        return self.rows[repo]

    def asset(self, url, size):
        self.calls += 1
        value = self.data[url]
        if len(value) != size:
            raise ValueError('size mismatch')
        return value

    def api(self, path):
        if '/git/ref/tags/' in path:
            return {'object': {'type': 'commit', 'sha': COMMIT}}
        if '/compare/' in path:
            return {'status': self.ancestry, 'merge_base_commit': {'sha': COMMIT}}
        raise AssertionError(path)

    def source(self, repo, commit, path):
        if path == 'release-line.json':
            # Each call occurs while checking the manifest from its own source commit.
            return json.dumps(self.line)
        if path.endswith('/version.h'):
            return '#define FIRMWARE_VERSION 4,7,1,FIRMWARE_VERSION_TYPE_OFFICIAL\n'
        if path.endswith('/target.h'):
            return '#define USE_ESC_SENSOR\n#define USE_MYBOX_VIB\n'
        if path.endswith('mybox_imu_failover.c'):
            return 'static bool managedGyroRead(gyroDev_t *device);'
        raise AssertionError(path)

    def release(self, platform='inav9', board='mini-v2-vib', version='1.0.1', change=None, artifact_revision=None):
        major = int(platform[4:]) if platform != 'ardupilot' else 4
        upstream = '9.1.0' if major == 9 else '10.0.0' if major == 10 else '4.7.1'
        repo = sync.REPOS[0] if platform == 'ardupilot' else sync.REPOS[1]
        tag = f'myboxh743-{board}-{upstream}-dev{version}'
        if artifact_revision:
            tag += '-' + artifact_revision
        hwdef = 'MyboxH743_' + board.replace('-', '_')
        self.line = dict(branch=f'inav-{major}', inav_major=major, upstream_tag=upstream + ('-rc2' if major == 10 else ''), upstream_commit=UPSTREAM, build_version='1.0.0', configurator='9.1' if major == 9 else '10.0')
        data = {}
        if platform == 'ardupilot':
            manifest_name = f'{hwdef}-{tag}-manifest.json'
            sum_name = f'{hwdef}-{tag}-SHA256SUMS.txt'
            boot = bytes.fromhex('0000022009000008') + b'bootloader'
            data[f'{hwdef}-bootloader-{tag}.bin'] = boot
            data[f'{hwdef}-bootloader-{tag}.hex'] = hexfile([(0x08000000, boot)])
            for vehicle in ('copter', 'plane', 'rover'):
                app = bytes.fromhex('0000022009000208') + vehicle.encode() + b' firmware'
                prefix = f'{hwdef}-{vehicle}-{tag}'
                data[prefix + '.bin'] = app
                data[prefix + '-with-bootloader.hex'] = hexfile([(0x08000000, boot), (0x08020000, app)])
                data[prefix + '.apj'] = json.dumps(dict(board_id=sync.TARGETS[board][2], magic='APJFWv1', summary=hwdef,
                    git_identity=COMMIT[:8], image_size=len(app), image=base64.b64encode(zlib.compress(app)).decode())).encode()
            m = dict(release=tag, board=hwdef, vehicles=['copter', 'plane', 'rover'], source_version=upstream,
                     source_branch='main', git_dirty=False, git_commit=COMMIT, build_version=version)
        else:
            manifest_name, sum_name = 'manifest.json', 'SHA256SUMS.txt'
            payload = b'\0'.join([sync.TARGETS[board][1].encode(), ('DEV ' + version).encode(), COMMIT.encode(), UPSTREAM.encode()]) + b'\0'
            name = f'inav_{upstream}_{sync.TARGETS[board][0]}.hex'
            data[name] = hexfile([(0x08000000, bytes.fromhex('0000022001000408')), (0x08040000, payload)])
            m = dict(schema=2, firmware='inav', release=tag, channel='dev', board=board, target=sync.TARGETS[board][0],
                board_identifier=sync.TARGETS[board][1], version=upstream, revision=1, source_branch=f'inav-{major}',
                inav_major=major, upstream_release=self.line['upstream_tag'], upstream_commit=UPSTREAM,
                git_commit=COMMIT, build_version=version, capabilities=sync.capabilities(major, board),
                build=dict(source_state='clean', commit=COMMIT, release='DEV ' + version, build_version=version,
                           line=f'inav-{major}', branch=f'inav-{major}', upstream_release=self.line['upstream_tag'], upstream_commit=UPSTREAM))
        if artifact_revision:
            m['artifact_revision'] = artifact_revision
        m['files'] = [dict(name=name, size=len(value), sha256=sha(value)) for name, value in data.items()]
        m['changes'] = change or 'Исправлено поведение только этой платы; сохранены остальные функции. Программные проверки не являются аппаратной приёмкой.'
        release = dict(tag_name=tag, draft=False, prerelease=True, assets=[])
        self.rows[repo].append(release)
        self.manifests[tag] = (m, data, manifest_name, sum_name, repo, copy.deepcopy(self.line))
        self.pack(tag)
        return release, m

    def pack(self, tag):
        m, firmware, manifest_name, sum_name, repo, line = self.manifests[tag]
        m['files'] = [dict(name=name, size=len(data), sha256=sha(data)) for name, data in firmware.items()]
        data = dict(firmware)
        data[manifest_name] = (json.dumps(m) + '\n').encode()
        data[sum_name] = ''.join(sha(value) + '  ' + name + '\n' for name, value in data.items()).encode()
        release = next(r for r in self.rows[repo] if r['tag_name'] == tag)
        base = f'https://github.com/{repo}/releases/download/{tag}/'
        release['assets'] = [dict(name=name, size=len(value), state='uploaded', browser_download_url=base + name,
                                 digest='sha256:' + sha(value)) for name, value in data.items()]
        self.data.update({base + name: value for name, value in data.items()})


class RegistrySyncTests(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads((SITE / 'release-registry.json').read_text(encoding='utf-8'))
        # Freeze the offline baseline so advancing the real catalog never makes
        # the future-version tests depend on today's published version or status.
        self.notes = {'schema': 1, 'entries': {}}
        for row in self.registry['variants']:
            row.pop('artifact_revision', None)
            row.update(status='DEV', history=[], index=1)
            platform, board, vehicle = row['platform'], row['board'], row['vehicle']
            row['version'] = {'ardupilot': '4.7.1', 'inav9': '9.1.0', 'inav10': '10.0.0'}[platform]
            if platform == 'ardupilot':
                row.pop('build_version', None)
                suffix = 'dev1-20261224'
            else:
                row['build_version'] = '1.0.0'
                suffix = 'dev1.0.0'
            row['id'] = f'{platform}:{board}:{vehicle}:{suffix}'
            row['tag'] = f'myboxh743-{board}-{row["version"]}-{suffix}'
            repo = sync.REPOS[0] if platform == 'ardupilot' else sync.REPOS[1]
            for file in row['files']:
                file['url'] = f'https://github.com/{repo}/releases/download/{row["tag"]}/{file["name"]}'
            row['content_sha256'] = status.content_digest(row)
            self.notes['entries'][row['id']] = dict(content_sha256=row['content_sha256'], source_commit=row['source_commit'], text='Описание исходного комплекта для отдельного теста.')
        self.client = FakeGitHub()

    def run_sync(self):
        # Sources are pinned per release, including cases with several future versions.
        original = self.client.source
        def source(repo, commit, path):
            return original(repo, commit, path)
        original_api = self.client.api
        def api(path):
            if '/git/ref/tags/' in path:
                tag = path.split('/git/ref/tags/')[1]
                self.client.line = self.client.manifests[tag][-1]
            return original_api(path)
        with patch.object(self.client, 'api', side_effect=api), patch.object(self.client, 'source', side_effect=source):
            return sync.synchronize(self.registry, self.notes, self.client, corrections=getattr(self, "corrections", []))

    def assert_preserved(self):
        result, notes, warnings = self.run_sync()
        self.assertEqual(result, self.registry)
        self.assertEqual(notes, self.notes)
        self.assertTrue(warnings)

    def test_numeric_semver_order_and_new_records_start_dev(self):
        self.client.release(version='1.0.10')
        self.client.release(version='1.0.9')
        result, notes, warnings = self.run_sync()
        self.assertFalse(warnings)
        row = next(r for r in result['variants'] if r['id'] == 'inav9:mini-v2-vib:inav:dev1.0.10')
        self.assertEqual(row['status'], 'DEV'); self.assertEqual(row['history'], [])
        self.assertTrue(row['capabilities']['escTelemetry']); self.assertTrue(row['capabilities']['imuReserve'])
        self.assertEqual(len(result['variants']), 10)
        self.assertEqual(notes['entries'][row['id']]['content_sha256'], row['content_sha256'])
        self.assertEqual([r for r in result['variants'] if r['platform'] == 'ardupilot'], [r for r in self.registry['variants'] if r['platform'] == 'ardupilot'])

    def test_both_inav_lines_and_boards_have_explicit_correct_features(self):
        for platform in ('inav9', 'inav10'):
            for board in ('mini-v2', 'mini-v2-vib'):
                self.client.release(platform, board)
        result, _, warnings = self.run_sync()
        self.assertFalse(warnings)
        for row in result['variants']:
            if row['platform'] != 'ardupilot':
                self.assertEqual(row['build_version'], '1.0.1')
                self.assertTrue(row['capabilities']['escTelemetry'])
                self.assertEqual(row['capabilities']['imuReserve'], row['board'] == 'mini-v2-vib')

    def test_full_ap_bundle_updates_three_vehicles_atomically(self):
        self.client.release('ardupilot', 'mini-v2')
        result, _, warnings = self.run_sync()
        self.assertFalse(warnings)
        rows = [r for r in result['variants'] if r['platform'] == 'ardupilot' and r['board'] == 'mini-v2']
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row['build_version'], '1.0.1')
            own = [f for f in row['files'] if f['component'] == 'vehicle']
            self.assertEqual({f['format'] for f in own}, {'apj', 'bin', 'hex'})
            self.assertTrue(all(f['vehicle'] == row['vehicle'] for f in own))

    def test_incomplete_ap_bundle_preserves_all_previous_vehicles(self):
        release, _ = self.client.release('ardupilot', 'mini-v2')
        release['assets'] = [a for a in release['assets'] if '-rover-' not in a['name']]
        self.assert_preserved()

    def test_conflicting_upstream_tags_for_one_build_version_are_rejected(self):
        release, _ = self.client.release()
        conflict = copy.deepcopy(release)
        conflict['tag_name'] = conflict['tag_name'].replace('9.1.0', '9.2.0')
        self.client.rows[sync.REPOS[1]].append(conflict)
        self.assert_preserved()

    def test_rejects_bad_manifest_and_missing_changes_without_partial_notes(self):
        for field, value in [('git_commit', 'c' * 40), ('board', 'mini-v2'), ('upstream_commit', 'c' * 40),
                             ('changes', ''), ('build_version', '1.0.9'), ('capabilities', {})]:
            with self.subTest(field=field):
                self.client = FakeGitHub()
                release, manifest = self.client.release()
                manifest[field] = value
                self.client.pack(release['tag_name'])
                self.assert_preserved()

    def test_bad_checksum_external_url_and_unmaintained_source_are_rejected(self):
        for failure in ('sha', 'url', 'ancestry', 'missing', 'size'):
            with self.subTest(failure=failure):
                self.client = FakeGitHub(); release, _ = self.client.release()
                item = release['assets'][0]
                if failure == 'sha': self.client.data[item['browser_download_url']] += b'corrupt'
                if failure == 'url': item['browser_download_url'] = 'https://example.invalid/firmware.hex'
                if failure == 'ancestry': self.client.ancestry = 'diverged'
                if failure == 'missing': release['assets'].pop()
                if failure == 'size': item['size'] = sync.MAX_ASSET + 1
                self.assert_preserved()

    def test_binary_model_and_embedded_source_are_checked_after_rehash(self):
        for platform in ('inav9', 'ardupilot'):
            self.client = FakeGitHub(); release, _ = self.client.release(platform, 'mini-v2')
            _, data, *_ = self.client.manifests[release['tag_name']]
            if platform == 'ardupilot':
                name = next(n for n in data if n.endswith('.apj'))
                apj = json.loads(data[name]); apj['board_id'] = 1480
                data[name] = json.dumps(apj).encode()
            else:
                name = next(iter(data))
                payload = b'WRONGBOARD\0DEV 1.0.1\0' + COMMIT.encode() + b'\0' + UPSTREAM.encode() + b'\0'
                data[name] = hexfile([(0x08000000, bytes.fromhex('0000022001000408')), (0x08040000, payload)])
            self.client.pack(release['tag_name'])
            self.assert_preserved()

    def test_repeat_and_status_promotion_do_not_reset_existing_content(self):
        self.client.release()
        result, notes, warnings = self.run_sync(); self.assertFalse(warnings)
        row = next(r for r in result['variants'] if r['id'].endswith('dev1.0.1'))
        status.promote(result, row['id'], 'DEV', 'BETA', row['content_sha256'], 'Host test evidence', 'Artem2817', lambda _: None)
        self.registry, self.notes = result, notes
        calls = self.client.calls
        again, next_notes, warnings = self.run_sync()
        self.assertFalse(warnings); self.assertEqual(again, result); self.assertEqual(next_notes, notes)
        self.assertEqual(self.client.calls, calls)

    def test_drafts_historical_tags_and_equal_version_mutations_never_replace(self):
        release, _ = self.client.release(version='1.0.0')
        release['assets'].clear()
        draft, _ = self.client.release(version='1.0.1'); draft['draft'] = True
        self.client.rows[sync.REPOS[1]].append({'tag_name': 'myboxh743-mini-v2-9.1.0-r99-dev'})
        result, notes, _ = self.run_sync()
        self.assertEqual(result, self.registry); self.assertEqual(notes, self.notes); self.assertEqual(self.client.calls, 0)

    def test_offline_preserves_registry_and_notes(self):
        self.client.offline = True
        self.assert_preserved()

    def test_stale_status_request_cannot_promote_a_new_build(self):
        old = status.select_variant(self.registry, 'inav9', 'mini-v2-vib', 'inav', '1.0.0')
        self.client.release()
        result, _, _ = self.run_sync()
        before = copy.deepcopy(result)
        with self.assertRaises(ValueError):
            status.promote(result, old['id'], 'DEV', 'BETA', old['content_sha256'], 'stale request', 'Artem2817', lambda _: None)
        self.assertEqual(result, before)
        with self.assertRaises(ValueError): status.select_variant(result, 'inav9', 'mini-v2-vib', 'inav', '1.0.0')
        with self.assertRaises(ValueError): status.select_variant(result, 'inav9', 'mini-v2-vib', 'copter')

    def test_descriptions_are_data_and_required_for_packaging(self):
        text = '<b>Исправлено</b> поведение; $(touch should-never-exist)'
        self.client.release(change=text)
        _, notes, warnings = self.run_sync(); self.assertFalse(warnings)
        actual = notes['entries']['inav9:mini-v2-vib:inav:dev1.0.1']['text']
        self.assertIn('$(touch should-never-exist)', actual); self.assertNotIn('<b>', actual)
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'changes.txt'; p.write_text(text)
            self.assertEqual(builder.publication_metadata('1.0.1', p)['build_version'], '1.0.1')
            p.write_text('   ')
            with self.assertRaises(ValueError): builder.publication_metadata('1.0.1', p)
        with self.assertRaises(ValueError): builder.publication_metadata('1.0.1', None)

    def test_existing_file_lock_and_bad_input_do_not_write(self):
        with tempfile.TemporaryDirectory() as temp:
            registry = Path(temp) / 'registry.json'; notes = Path(temp) / 'notes.json'
            registry.write_text(json.dumps(self.registry)); notes.write_text(json.dumps(self.notes))
            original = registry.read_bytes(), notes.read_bytes()
            lock = registry.with_suffix('.json.lock'); lock.touch()
            with patch.object(sys, 'argv', ['sync', '--registry', str(registry), '--notes', str(notes)]):
                with self.assertRaises(FileExistsError): sync.main()
            self.assertEqual((registry.read_bytes(), notes.read_bytes()), original)

    def test_pagination_covers_both_repositories_and_published_pages(self):
        client = sync.GitHub()
        with patch.object(client, 'api', side_effect=[[{'tag_name': 'old'}] * 100, [{'tag_name': 'last'}]]) as api:
            self.assertEqual(len(client.releases(sync.REPOS[1])), 101)
            self.assertIn('page=2', api.call_args.args[0])

    def test_real_workflow_skips_unchanged_schedule_but_keeps_other_deploys(self):
        root = SCRIPTS.parents[1]
        workflow = (root / '.github/workflows/firmware-download-site.yml').read_text(encoding='utf-8')
        start = workflow.index('          if [[ "$EVENT_NAME" != schedule')
        end = workflow.index('          fi', start) + len('          fi')
        gate = '\n'.join(line[10:] for line in workflow[start:end].splitlines())
        for event, changed, expected in [('schedule', 'false', 'false'), ('schedule', 'true', 'true'),
                                         ('push', 'false', 'true'), ('workflow_dispatch', 'false', 'true'),
                                         ('workflow_run', 'false', 'true')]:
            with self.subTest(event=event, changed=changed), tempfile.TemporaryDirectory() as name:
                path = Path(name) / 'output'
                subprocess.run(['bash', '-c', gate], check=True,
                    env={**os.environ, 'EVENT_NAME': event, 'changed': changed, 'GITHUB_OUTPUT': str(path)})
                self.assertEqual(path.read_text().strip(), 'deploy=' + expected)
        status_workflow = (root / '.github/workflows/release-status.yml').read_text(encoding='utf-8')
        for value in (workflow, status_workflow):
            self.assertIn('group: release-registry-write', value)
            self.assertIn('fetch-depth: 1', value)
        self.assertIn("if: needs.build.outputs.should_deploy == 'true'", workflow)


class ApprovedCorrectionTests(unittest.TestCase):
    setUp = RegistrySyncTests.setUp
    run_sync = RegistrySyncTests.run_sync
    assert_preserved = RegistrySyncTests.assert_preserved

    def approval(self, platform='inav9'):
        release, manifest = self.client.release(platform, 'mini-v2-vib', '1.0.0',
            artifact_revision='axes1' if platform != 'ardupilot' else None)
        previous = [r for r in self.registry['variants'] if r['platform'] == platform and r['board'] == 'mini-v2-vib']
        expected = {}
        for file in release['assets']:
            data = self.client.data[file['browser_download_url']]
            expected[file['name']] = dict(size=len(data), sha256=sha(data))
        approval = dict(platform=platform, board='mini-v2-vib', new_tag=release['tag_name'],
            new_source_commit=COMMIT, supersedes=[{k:r[k] for k in ('id','tag','content_sha256')} for r in previous],
            expected_files=expected)
        return approval, release, manifest

    def test_exact_five_variant_correction_is_atomic_and_idempotent(self):
        self.corrections = [self.approval(p)[0] for p in ('ardupilot','inav9','inav10')]
        result, notes, warnings = self.run_sync()
        self.assertFalse(warnings)
        changed = [r for r in result['variants'] if r not in self.registry['variants']]
        self.assertEqual(len(changed), 5)
        self.assertTrue(all(r['status']=='DEV' and not r['history'] for r in changed))
        self.assertEqual(len(result['variants']), 10)
        for row in changed:
            if row['platform'] != 'ardupilot':
                self.assertEqual(row['artifact_revision'], 'axes1')
                self.assertTrue(row['id'].endswith('-axes1'))
        self.registry, self.notes = result, notes
        again, annotations, warnings = self.run_sync()
        self.assertFalse(warnings); self.assertEqual(again,result); self.assertEqual(annotations,notes)

    def test_approval_wrong_source_or_hash_preserves_predecessor(self):
        for bad in ('source','hash'):
            with self.subTest(bad=bad):
                self.setUp(); approval,_,_=self.approval()
                if bad == 'source': approval['new_source_commit']='f'*40
                else: next(iter(approval['expected_files'].values()))['sha256']='f'*64
                self.corrections=[approval]
                self.assert_preserved()

    def test_predecessor_digest_must_match_exactly(self):
        approval,_,_=self.approval()
        approval['supersedes'][0]['content_sha256']='f'*64
        self.corrections=[approval]
        result,notes,_=self.run_sync()
        self.assertEqual(result,self.registry);self.assertEqual(notes,self.notes)

    def test_promoted_predecessor_cannot_be_replaced(self):
        approval,_,_=self.approval()
        row=next(r for r in self.registry['variants'] if r['id']==approval['supersedes'][0]['id'])
        status.promote(self.registry,row['id'],'DEV','BETA',row['content_sha256'],'Подтверждённая проверка','Artem2817',verify=lambda _:None)
        self.corrections=[approval]
        self.assert_preserved()

    def test_revision_requires_the_exact_approval(self):
        self.approval()
        result,notes,warnings=self.run_sync()
        self.assertEqual(result,self.registry);self.assertEqual(notes,self.notes);self.assertFalse(warnings)

    def test_missing_one_ap_file_preserves_all_three(self):
        approval,release,_=self.approval('ardupilot')
        release['assets'].pop()
        self.corrections=[approval]
        self.assert_preserved()

    def test_corrected_variant_promotion_preserves_files_and_repeated_sync(self):
        approval,_,_=self.approval()
        self.corrections=[approval]
        result,notes,warnings=self.run_sync()
        self.assertFalse(warnings)
        row=next(r for r in result['variants'] if r.get('artifact_revision')=='axes1')
        before=copy.deepcopy(row)
        status.promote(result,row['id'],'DEV','BETA',row['content_sha256'],'Проверка на копии','Artem2817',verify=lambda _:None)
        status.promote(result,row['id'],'BETA','STABLE',row['content_sha256'],'Проверка на копии','Artem2817',verify=lambda _:None)
        for key in ('id','tag','files','content_sha256','build_version','artifact_revision'):
            self.assertEqual(row[key],before[key])
        self.registry,self.notes=result,notes
        again,_,warnings=self.run_sync()
        self.assertFalse(warnings);self.assertEqual(again,result)

    def test_unapproved_revision_identity_is_rejected(self):
        approval,_,_=self.approval()
        self.corrections=[approval]
        result,_,_=self.run_sync()
        row=next(r for r in result['variants'] if r.get('artifact_revision')=='axes1')
        row['artifact_revision']='axes2'
        row['content_sha256']=status.content_digest(row)
        with self.assertRaises(ValueError):
            status.validate(result)

    def test_newer_semver_can_never_roll_back_to_the_axes_correction(self):
        approval,_,_=self.approval()
        self.corrections=[approval]
        corrected,notes,warnings=self.run_sync()
        self.assertFalse(warnings)
        self.registry,self.notes=corrected,notes
        self.client.release('inav9','mini-v2-vib','1.0.1')
        newer,notes,warnings=self.run_sync()
        self.assertFalse(warnings)
        self.registry,self.notes=newer,notes
        again,_,warnings=self.run_sync()
        self.assertFalse(warnings);self.assertEqual(again,newer)
        row=status.select_variant(again,'inav9','mini-v2-vib','inav','1.0.1')
        self.assertTrue(row['id'].endswith(':dev1.0.1'))
        self.assertNotIn('artifact_revision',row)


if __name__ == '__main__':
    unittest.main()
