import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import no_new_comments as nnc


def added(path, new, old=''):
    return nnc.check_changes([nnc.change_from_texts(path, old, new)])


def reasons(path, new, old=''):
    return [v['reason'] for v in added(path, new, old)]


class ForbiddenComments(unittest.TestCase):
    def test_line_comment_narration_fails(self):
        self.assertEqual(reasons('a.ts', 'const a = 1\n// 하루 상한을 넘기면 멈춘다\nconst b = 2\n'), ['not-allowed'])

    def test_trailing_comment_fails(self):
        self.assertEqual(reasons('a.ts', 'const a = 1 // fail-open\n'), ['not-allowed'])

    def test_task_number_and_date_is_history(self):
        self.assertEqual(reasons('a.tsx', 'export const x = 1\n/** Task 716, 2026-12-21 */\nexport const y = 2\n'), ['history'])

    def test_date_and_time_next_to_korean_is_history(self):
        self.assertEqual(reasons('a.ts', '/** 03:13 KST에 세 번째 줄이 나갔다 @public */\nexport const a = 1\n'), ['history'])
        self.assertEqual(reasons('a.ts', '// https://bugs.example.com/1 2026-12-21에 확인\nx()\n'), ['history'])

    def test_jsdoc_on_export_without_public_tag_fails(self):
        self.assertEqual(reasons('a.ts', '/** Reads facts from the tail. */\nexport function read() {}\n'), ['doc-not-public'])

    def test_jsx_block_comment_fails(self):
        self.assertEqual(reasons('a.tsx', 'const v = (\n  <div>\n    {/* 0건이면 그리지 않는다 */}\n  </div>\n)\n'), ['not-allowed'])

    def test_commented_out_code_fails(self):
        self.assertEqual(reasons('a.js', '// const old = compute(x)\nconst y = 1\n'), ['not-allowed'])

    def test_python_comment_and_module_docstring_fail(self):
        self.assertEqual(reasons('a.py', '"""이 모듈은 보고를 모은다."""\nx = 1  # 기본값\n'), ['doc-not-public', 'not-allowed'])

    def test_python_docstring_on_private_function_fails(self):
        self.assertEqual(reasons('a.py', 'def _helper():\n    """돕는다. @public"""\n    return 1\n'), ['doc-not-public'])
        self.assertEqual(reasons('a.py', 'def run():\n    """일을 돌린다."""\n    return 1\n'), ['doc-not-public'])

    def test_yaml_pin_with_description_fails(self):
        line = '    uses: o/r/.github/workflows/x.yml@' + 'a' * 40 + ' # ep-pick (pool off -> aws; TASK-060)\n'
        self.assertEqual(reasons('.github/workflows/ci.yml', 'jobs:\n  pick:\n' + line), ['history'])

    def test_shell_comment_fails(self):
        self.assertEqual(reasons('run.sh', '#!/bin/sh\n# 먼저 캐시를 지운다\nrm -rf "$dir"\n'), ['not-allowed'])

    def test_sql_comment_fails(self):
        self.assertEqual(reasons('m.sql', 'ALTER TABLE a ADD b INT; -- 예전 값 호환\n'), ['not-allowed'])

    def test_html_comment_fails(self):
        self.assertEqual(reasons('a.vue', '<template>\n  <!-- 머리 -->\n  <p>x</p>\n</template>\n'), ['not-allowed'])

    def test_css_comment_fails(self):
        self.assertEqual(reasons('a.css', '.a { color: red; } /* 버튼 */\n'), ['not-allowed'])

    def test_slack_link_is_history(self):
        self.assertEqual(reasons('a.ts', '// https://x.slack.com/archives/C1/p1797871722000000\nconst a = 1\n'), ['history'])

    def test_pr_link_is_not_an_issue_link(self):
        self.assertEqual(reasons('a.ts', '// https://github.com/o/r/pull/12\nconst a = 1\n'), ['not-allowed'])

    def test_directive_prefix_with_narration_fails(self):
        cases = [
            ('a.ts', '// eslint complains here so we cast\nx()\n'),
            ('a.ts', '/* global state is mutated here */\nx()\n'),
            ('a.ts', '// global state\nx()\n'),
            ('a.ts', '// c8 ignore the slow path\nx()\n'),
            ('a.ts', '// @preserve order matters\nx()\n'),
            ('a.go', 'package a\n\nfunc f() {\n\tx() // nolint because legacy\n}\n'),
            ('a.py', 'x = 1  # noqa: this computes tax\n'),
            ('a.py', 'import os\n# coding: we retry\n'),
            ('a.sql', '-- rollback is manual: drop the column first\nSELECT 1;\n'),
            ('a.ts', '/** @type {number} we keep the count because the api forgets */\nlet n = 0\n'),
            ('a.ts', '/*! retry because api is flaky */\nx()\n'),
            ('a.ts', '// SAFETY: 이건 안전하다\nconst a = 1\n'),
        ]
        for path, src in cases:
            self.assertEqual(len(added(path, src)), 1, src)

    def test_weak_license_and_links_fail(self):
        cases = [
            ('a.ts', '// ISC handling: skip null users\nx()\n'),
            ('a.ts', '// Copyright note: we loop because the api is slow\nx()\n'),
            ('a.ts', 'const a = 1\n// we multiply by 2 here, see http://localhost:3000\nx()\n'),
            ('a.ts', 'const a = 1\n// per RFC 7231 we loop here\nx()\n'),
            ('a.ts', 'const a = 1\n// a\n// b\n// c\n// d\n// https://bugs.example.org/1\nx()\n'),
        ]
        for path, src in cases:
            self.assertEqual(len(added(path, src)), 1, src)

    def test_second_round_bypasses_fail(self):
        cases = [
            ('a.py', 'import os\n# vim: set this up later\n'),
            ('a.py', 'import os\n# -*- the main loop -*-\n'),
            ('a.ts', 'x()\n// cspell: ignore this hack because api\ny()\n'),
            ('a.ts', 'x()\n// markdownlint-disable because yes\ny()\n'),
            ('a.ts', 'x()\n// go:generate we loop here\ny()\n'),
            ('a.go', 'package a\n\n// go:generate we loop here\nfunc f() {}\n'),
            ('a.ts', 'x()\n// +build the cache first\ny()\n'),
            ('a.ts', 'a()\nb()\nc()\nd()\ne()\nf()\n// @license we retry here\ng()\n'),
            ('a.ts', 'a()\nb()\nc()\n// Copyright 2026 we loop because api slow\nd()\n'),
            ('a.ts', 'x()\n// licensed under the hood, we retry users\ny()\n'),
            ('a.ts', 'x()\nhttp://we loop users\ny()\n'),
            ('a.ts', 'x()\nconst o = { https://loop users\n}\n'),
            ('a.ts', 'x()\n// SAFETY: 셋째 줄에 단언이 있다\nf()\ng()\nconst b = a as Foo\n'),
            ('k.yaml', 'data:\n  entrypoint.sh: |\n    # 먼저 캐시를 지운다\n    rm -rf /c\n'),
        ]
        for path, src in cases:
            self.assertEqual(len(added(path, src)), 1, src)

    def test_new_file_with_generated_marker_is_still_checked(self):
        self.assertEqual(reasons('a.ts', '// @generated\nx()\n// we loop because api slow\ny()\n'), ['not-allowed'])

    def test_new_line_riding_on_existing_link_fails(self):
        old = 'x = 1\n# see https://docs.vendor.io/a\ny = 2\n'
        new = 'x = 1\n# see https://docs.vendor.io/a\n# this new line explains the obvious thing\ny = 2\n'
        self.assertEqual(reasons('s.sh', new, old), ['not-allowed'])

    def test_generated_marker_inside_string_does_not_skip_file(self):
        self.assertEqual(reasons('a.ts', 'const banner = "DO NOT EDIT"\n// sneaky\nx()\n'), ['not-allowed'])

    def test_extensionless_shebang_script_is_checked(self):
        self.assertEqual(reasons('scripts/run', '#!/usr/bin/env bash\n# 먼저 지운다\nrm -f a\n'), ['not-allowed'])
        self.assertEqual(reasons('bin/tool', '#!/usr/bin/env node\n// 시작\nmain()\n'), ['not-allowed'])

    def test_yaml_run_block_comment_fails(self):
        src = 'jobs:\n  a:\n    steps:\n      - run: |\n          # 캐시를 먼저 지운다\n          rm -rf x\n'
        self.assertEqual(reasons('.github/workflows/ci.yml', src), ['not-allowed'])

    def test_shortened_existing_comment_counts_as_new(self):
        old = 'const a = 1\n// 이 값은 하루 상한을 뜻한다(Task 12, 2026-12-01 박상요 결정).\nconst b = 2\n'
        new = 'const a = 1\n// 이 값은 하루 상한을 뜻한다.\nconst b = 2\n'
        self.assertEqual(reasons('a.ts', new, old), ['not-allowed'])

    def test_edited_existing_comment_counts_as_new(self):
        self.assertEqual(reasons('a.ts', '// 둘을 센다\nconst a = 2\n', '// 하나를 센다\nconst a = 2\n'), ['not-allowed'])


class AllowedComments(unittest.TestCase):
    def test_lint_and_format_directives_pass(self):
        src = ('// eslint-disable-next-line no-console -- 운영 로그다\nconsole.log(1)\n'
               '// oxlint-disable-next-line anti-slop/no-runtime-typeof\nconst t = typeof x\n'
               '// prettier-ignore\nconst m = [1,0,\n0,1]\n// @ts-expect-error 외부 타입 누락\nlib.call()\n'
               '/// <reference types="vite/client" />\n')
        self.assertEqual(added('a.ts', src), [])

    def test_safety_comment_passes(self):
        self.assertEqual(added('a.ts', '// SAFETY: id 가 있는 행만 남겼다.\nconst q = row as Quiz\n'), [])

    def test_license_header_passes(self):
        self.assertEqual(added('a.js', '/*\n * Copyright 2026 Example\n * SPDX-License-Identifier: MIT\n */\nexport {}\n'), [])

    def test_issue_link_passes(self):
        self.assertEqual(added('a.ts', '// iOS Safari 가 blur 를 두 번 보낸다: https://bugs.webkit.org/show_bug.cgi?id=1\nel.blur()\n'), [])

    def test_dated_vendor_url_is_not_history(self):
        self.assertEqual(added('a.ts', '// Notion API는 버전 헤더가 필요하다: https://developers.notion.com/reference/versioning#2022-06-28\nh()\n'), [])

    def test_public_api_doc_passes(self):
        src = '/**\n * 금액을 원 단위로 반올림한다.\n * @public\n */\nexport function round(v: number) { return v }\n'
        self.assertEqual(added('a.ts', src), [])

    def test_public_member_doc_passes(self):
        src = 'export interface Props {\n  /** 미션 ID @public */\n  missionId: string\n}\n'
        self.assertEqual(added('a.ts', src), [])

    def test_js_type_annotation_passes(self):
        self.assertEqual(added('next.config.mjs', "/** @type {import('next').NextConfig} */\nconst c = {}\nexport default c\n"), [])

    def test_python_directives_and_public_docstring_pass(self):
        src = ('#!/usr/bin/env python3\nimport x  # noqa: F401\n\n\ndef run(\n    a,\n):\n    """Run the job. @public"""\n'
               '    return a  # type: ignore[no-any-return]\n')
        self.assertEqual(added('a.py', src), [])

    def test_yaml_pin_with_version_label_passes(self):
        line = '      - uses: actions/checkout@' + 'b' * 40 + ' # v4.2.2\n'
        self.assertEqual(added('.github/workflows/ci.yml', 'steps:\n' + line), [])

    def test_shellcheck_and_shebang_pass(self):
        self.assertEqual(added('a.sh', '#!/bin/bash\n# shellcheck disable=SC2086\necho $x\n'), [])

    def test_sql_tool_directives_pass(self):
        src = '-- migrate:up\n-- CreateTable\nCREATE TABLE a (id INT);\n--> statement-breakpoint\n-- name: GetA :one\nSELECT 1;\n'
        self.assertEqual(added('a.sql', src), [])

    def test_node_pg_migrate_markers_pass(self):
        src = ('-- Up Migration\n\nALTER TABLE evelab_users ADD COLUMN auto_link boolean NOT NULL DEFAULT true;\n\n'
               '-- Down Migration\n\nALTER TABLE evelab_users DROP COLUMN auto_link;\n')
        self.assertEqual(added('packages/db/migrations/1798083940074_evelab-auto-link.sql', src), [])

    def test_node_pg_migrate_marker_with_prose_fails(self):
        cases = [
            '-- Up Migration: add the link column\nALTER TABLE a ADD b INT;\n',
            '-- Down Migration because rollback is manual\nALTER TABLE a DROP b;\n',
            '-- Up Migration\nALTER TABLE a ADD b INT; -- 예전 값 호환\n',
            '-- Migration\nSELECT 1;\n',
        ]
        for src in cases:
            self.assertEqual(reasons('m.sql', src), ['not-allowed'], src)

    def test_dockerfile_parser_directive_passes(self):
        self.assertEqual(added('Dockerfile', '# syntax=docker/dockerfile:1.7\nFROM node:22\n'), [])

    def test_rust_doc_on_pub_item_passes(self):
        self.assertEqual(added('lib.rs', '/// Parses a pool label. @public\npub fn parse(s: &str) -> u8 { 0 }\n'), [])

    def test_full_directive_forms_pass(self):
        src = ('/* eslint-disable no-console, no-alert -- 운영 로그 */\n/* global window: readonly */\n'
               '// c8 ignore next\n// istanbul ignore next\nx()\n'
               '// biome-ignore lint/style/noNonNullAssertion: 외부 타입\ny()!\n'
               "import(/* webpackChunkName: \"page\" */ './p')\n")
        self.assertEqual(added('a.ts', src), [])
        py = 'import x  # noqa\ny = 1  # type: ignore[attr-defined]\n# pylint: disable=too-many-locals\n'
        self.assertEqual(added('a.py', py), [])
        self.assertEqual(added('a.sh', '# shellcheck disable=SC2086 source=lib.sh\necho $x\n'), [])


    def test_existing_generated_header_skips_file(self):
        old = '// Code generated by openapi-gen. DO NOT EDIT.\nexport type A = 1\n'
        new = '// Code generated by openapi-gen. DO NOT EDIT.\n// x\nexport type A = 2\n'
        self.assertEqual(added('src/api/types.ts', new, old), [])

    def test_real_tool_directives_still_pass(self):
        self.assertEqual(added('a.go', 'package a\n\n//go:generate stringer -type=Kind\ntype Kind int\n'), [])
        self.assertEqual(added('a.py', '# -*- coding: utf-8 -*-\nimport os\n# vim: set ts=4 sw=4:\n'), [])
        self.assertEqual(added('a.ts', '// cspell:disable-next-line\nconst k = "qwzx"\n'), [])
        src = 'const v = foo(\n  // SAFETY: 응답은 스키마로 검증했다.\n  bar(\n    x,\n  ) as Baz,\n)\n'
        self.assertEqual(added('a.ts', src), [])
        self.assertEqual(added('a.ts', '// SPDX-License-Identifier: MIT\n// Copyright 2026 Example Inc.\nexport {}\n'), [])

    def test_safety_on_rust_unsafe_passes(self):
        src = 'fn f(p: *const u8) -> u8 {\n    // SAFETY: p 는 호출자가 살아 있는 버퍼를 준다.\n    unsafe { *p }\n}\n'
        self.assertEqual(added('a.rs', src), [])

    def test_moved_comment_is_not_new(self):
        old = 'function a() {}\n// 외부 API는 빈 배열을 null 로 보낸다\nfunction b() {}\n'
        new = 'function b() {}\nfunction a() {}\n  // 외부 API는 빈 배열을 null 로 보낸다\n'
        self.assertEqual(added('a.ts', new, old), [])

    def test_existing_comments_are_ignored(self):
        old = '// 예전 주석\nconst a = 1\n'
        self.assertEqual(added('a.ts', old + 'const b = 2\n', old), [])


class NotComments(unittest.TestCase):
    def test_comment_markers_inside_strings_pass(self):
        src = ('const u = "https://example.com/a"\nconst g = \'**/*.ts\'\nconst t = `// ${host} /* x */`\n'
               'const re = /\\/\\/+/g\nconst d = a / b / c\nconst h = "#fff"\n')
        self.assertEqual(added('a.ts', src), [])

    def test_template_literal_with_nested_expression(self):
        src = 'const s = `a ${fn({ k: `b // ${c}` })} /* d */`\nconst e = 1\n'
        self.assertEqual(added('a.ts', src), [])

    def test_python_hash_in_strings_and_multiline_data(self):
        src = 'x = "# not a comment"\ny = f"{a}#{b}"\nsql = """\n-- data\n# data\n"""\n'
        self.assertEqual(added('a.py', src), [])

    def test_shell_special_hashes(self):
        src = 'n=$#\nlen=${#arr[@]}\necho "a # b" \'c # d\'\ncat <<EOF\n# heredoc body\nEOF\n'
        self.assertEqual(added('a.sh', src), [])

    def test_yaml_hash_inside_quotes(self):
        self.assertEqual(added('a.yml', 'color: "#fff"\nurl: http://x/#top\n'), [])

    def test_rust_lifetimes_and_raw_strings(self):
        src = "fn f<'a>(s: &'a str) -> char { let r = r#\"// x\"#; 'c' }\n"
        self.assertEqual(added('a.rs', src), [])

    def test_url_text_in_jsx_and_postgres_xor(self):
        self.assertEqual(added('a.tsx', 'const v = (\n  <a href={u}>\n    https://cashpanda.kr\n  </a>\n)\n'), [])
        self.assertEqual(added('q.sql', 'SELECT a # b FROM t;\n'), [])

    def test_yaml_block_scalar_text_is_not_a_comment(self):
        src = 'body:\n  - type: textarea\n    attributes:\n      value: |\n        ## Summary\n        # heading\n'
        self.assertEqual(added('.github/ISSUE_TEMPLATE/bug.yml', src), [])
        self.assertEqual(added('a.yml', 'x: &note |\n  # 글 제목\n  본문\ny: *note\n'.replace('x:', 'description:')), [])

    def test_skipped_files(self):
        for path in ('README.md', 'package-lock.json', 'dist/a.js', 'src/a.generated.ts', '.env.local', 'vendor/x.js'):
            self.assertEqual(added(path, '// x\n# y\n'), [], path)


class DiffInput(unittest.TestCase):
    def test_unified_diff_only_added_lines(self):
        diff = ('diff --git a/a.ts b/a.ts\n--- a/a.ts\n+++ b/a.ts\n@@ -1,2 +1,3 @@\n // 원래 주석\n'
                '+// 새 주석\n const a = 1\n')
        v = nnc.check_changes(nnc.parse_diff(diff))
        self.assertEqual([(x['path'], x['line']) for x in v], [('a.ts', 2)])

    def test_deleted_sql_comment_is_not_a_header(self):
        diff = ('diff --git a/m.sql b/m.sql\n--- a/m.sql\n+++ b/m.sql\n@@ -1,2 +1,2 @@\n'
                '--- 옛 설명\n+-- 옛 설명\n SELECT 1;\n')
        self.assertEqual(nnc.check_changes(nnc.parse_diff(diff)), [])

    def test_deleted_file_is_ignored(self):
        diff = 'diff --git a/a.ts b/a.ts\ndeleted file mode 100644\n--- a/a.ts\n+++ /dev/null\n@@ -1 +0,0 @@\n-// x\n'
        self.assertEqual(nnc.check_changes(nnc.parse_diff(diff)), [])


class CiSkip(unittest.TestCase):
    def test_skips_only_same_repo_integration_heads(self):
        same = {'head': {'repo': {'full_name': 'o/r'}}, 'base': {'repo': {'full_name': 'o/r'}}}
        fork = {'head': {'repo': {'full_name': 'x/r'}}, 'base': {'repo': {'full_name': 'o/r'}}}
        self.assertTrue(nnc.is_integration_head(same, 'dev'))
        self.assertTrue(nnc.is_integration_head(same, 'release/2026-1'))
        self.assertFalse(nnc.is_integration_head(same, 'hotfix-login'))
        self.assertFalse(nnc.is_integration_head(same, 'staging'))
        self.assertFalse(nnc.is_integration_head(fork, 'main'))

    def test_annotation_properties_are_escaped(self):
        self.assertEqual(nnc.gh_escape_prop('a,b:c\n::warning::x'), 'a%2Cb%3Ac%0A%3A%3Awarning%3A%3Ax')


class Hook(unittest.TestCase):
    def run_hook(self, payload):
        err = io.StringIO()
        with mock.patch('sys.stdin', io.StringIO(json.dumps(payload))), redirect_stderr(err):
            code = nnc.cmd_hook([])
        return code, err.getvalue()

    def test_edit_adding_comment_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.ts')
            with open(p, 'w', encoding='utf-8') as f:
                f.write('const a = 1\n')
            code, err = self.run_hook({'tool_name': 'Edit', 'tool_input': {
                'file_path': p, 'old_string': 'const a = 1', 'new_string': '// 하나\nconst a = 1'}})
        self.assertEqual(code, 2)
        self.assertIn('no-new-comments', err)

    def test_write_without_comment_and_non_code_pass(self):
        with tempfile.TemporaryDirectory() as d:
            code, _ = self.run_hook({'tool_name': 'Write', 'tool_input': {
                'file_path': os.path.join(d, 'a.ts'), 'content': 'export const a = 1\n'}})
            self.assertEqual(code, 0)
            code, _ = self.run_hook({'tool_name': 'Write', 'tool_input': {
                'file_path': os.path.join(d, 'notes.md'), 'content': '# 제목\n'}})
            self.assertEqual(code, 0)

    def test_multiedit_keeps_existing_comment(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.py')
            with open(p, 'w', encoding='utf-8') as f:
                f.write('# 예전 주석\nx = 1\n')
            code, _ = self.run_hook({'tool_name': 'MultiEdit', 'tool_input': {
                'file_path': p, 'edits': [{'old_string': 'x = 1', 'new_string': 'x = 2'}]}})
        self.assertEqual(code, 0)

    def test_bad_input_fails_open(self):
        with mock.patch('sys.stdin', io.StringIO('not json')):
            self.assertEqual(nnc.cmd_hook([]), 0)


if __name__ == '__main__':
    unittest.main()
