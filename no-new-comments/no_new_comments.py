#!/usr/bin/env python3
import difflib
import json
import os
import re
import subprocess
import sys
from collections import Counter

SKIP_EXT = {
    '.md', '.mdx', '.markdown', '.rst', '.txt', '.json', '.json5', '.lock', '.snap', '.svg', '.png', '.jpg',
    '.jpeg', '.gif', '.webp', '.ico', '.pdf', '.csv', '.tsv', '.log', '.patch', '.diff', '.xml', '.plist',
    '.pbxproj', '.strings', '.map', '.min.js', '.ttf', '.woff', '.woff2', '.otf', '.mp4', '.mp3', '.wav',
    '.zip', '.gz', '.tgz', '.jar', '.bin', '.so', '.dylib', '.dll', '.exe', '.ipynb', '.storyboard', '.xib',
}

SKIP_PATH = re.compile(
    r'(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|Cargo\.lock|bun\.lockb?|'
    r'poetry\.lock|uv\.lock|Gemfile\.lock|composer\.lock|go\.sum|Podfile\.lock|gradle\.lockfile)$'
    r'|\.min\.(js|css)$|(^|/)(dist|out|generated|__generated__|vendor|node_modules|\.next|coverage|'
    r'__snapshots__|Pods|DerivedData|third[_-]party)/|(^|/)build/(?!.*\.gradle)|\.gen\.|\.generated\.|_pb2(_grpc)?\.pyi?$|'
    r'\.pb\.go$|(^|/)CHANGELOG|(^|/)LICEN[CS]E|(^|/)\.env(\.|$)|(^|/)migrations/meta/',
    re.I,
)

LANG_BY_EXT = {
    '.ts': 'js', '.tsx': 'js', '.mts': 'js', '.cts': 'js', '.js': 'js', '.jsx': 'js', '.mjs': 'js', '.cjs': 'js',
    '.jsonc': 'js', '.rs': 'rust', '.go': 'go', '.java': 'java', '.gradle': 'java', '.groovy': 'java',
    '.scala': 'kotlin', '.kt': 'kotlin', '.kts': 'kotlin', '.swift': 'swift', '.dart': 'dart', '.c': 'c',
    '.h': 'c', '.cc': 'c', '.cpp': 'c', '.cxx': 'c', '.hpp': 'c', '.m': 'c', '.mm': 'c', '.proto': 'c',
    '.cs': 'csharp', '.php': 'php', '.prisma': 'prisma', '.css': 'css', '.scss': 'scss', '.sass': 'scss',
    '.less': 'scss', '.html': 'html', '.htm': 'html', '.vue': 'html', '.svelte': 'html', '.astro': 'html',
    '.py': 'python', '.pyi': 'python', '.sh': 'shell', '.bash': 'shell', '.zsh': 'shell', '.fish': 'shell',
    '.yml': 'yaml', '.yaml': 'yaml', '.toml': 'hash', '.ini': 'ini', '.cfg': 'ini', '.conf': 'hash',
    '.properties': 'hash', '.mk': 'hash', '.nix': 'hash', '.r': 'hash', '.pl': 'hash', '.rb': 'hash',
    '.service': 'hash', '.timer': 'hash', '.graphql': 'hash', '.gql': 'hash', '.ps1': 'hash', '.tf': 'hcl',
    '.hcl': 'hcl', '.sql': 'sql', '.dockerfile': 'docker',
}

LANG_BY_NAME = {
    'Dockerfile': 'docker', 'Containerfile': 'docker', 'Makefile': 'hash', 'GNUmakefile': 'hash',
    'Procfile': 'hash', 'Caddyfile': 'hash', 'justfile': 'hash', 'Justfile': 'hash', 'Gemfile': 'hash',
    'Rakefile': 'hash', 'Brewfile': 'hash', 'Podfile': 'hash', 'Fastfile': 'hash', 'Appfile': 'hash',
    '.gitignore': 'hash', '.dockerignore': 'hash', '.gitattributes': 'hash', '.npmrc': 'ini',
    '.editorconfig': 'ini', '.prettierignore': 'hash', '.eslintignore': 'hash', 'CODEOWNERS': 'hash',
    '.vercelignore': 'hash', '.slugignore': 'hash',
}

RULE_LIST = r'[@\w./-]+(?:\s*,\s*[@\w./-]+)*'
WHY = r'(?:\s+--\s+.+)?'
SEVERITY = r'(?:[0-2]|"(?:off|warn|error)"|\'(?:off|warn|error)\'|off|warn|error|\[.*\])'
GLOBAL_ITEM = r'[\w$]+(?:\s*:\s*(?:readonly|writable|writeable|off|true|false))?'
WEBPACK_ITEM = r'webpack[A-Z]\w*\s*:\s*(?:"[^"]*"|\'[^\']*\'|true|false|\d+|\[[^\]]*\]|/[^/]+/\w*)'
BRACES = r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}'

DIRECTIVE_ANY = [
    r'eslint-disable-(?:next-)?line(?:\s+' + RULE_LIST + ')?' + WHY,
    r'oxlint-disable(?:-next-line|-line)?(?:\s+' + RULE_LIST + ')?' + WHY,
    r'oxlint-enable(?:\s+' + RULE_LIST + ')?' + WHY,
    r'stylelint-disable(?:-next-line|-line)?(?:\s+' + RULE_LIST + ')?' + WHY,
    r'stylelint-enable(?:\s+' + RULE_LIST + ')?' + WHY,
    r'biome-ignore(?:-all|-start|-end)?\s+[\w/]+(?:\([^)]*\))?\s*:\s*.+',
    r'prettier-ignore(?:-start|-end)?',
    r'@ts-(?:expect-error|ignore)(?:\s.*)?', r'@ts-(?:nocheck|check)',
    r'/\s*<(?:reference|amd-module|amd-dependency)\s[^>]*/>',
    r'@(?:vitest|jest)-environment\s+\S+', r'@(?:vitest|jest)-environment-options\s+\{.*\}',
    r'@jsxImportSource\s+\S+', r'@jsxRuntime\s+(?:classic|automatic)', r'@jsx\s+[\w.]+', r'@jsxFrag\s+[\w.]+',
    r'@refresh\s+reset',
    r'(?:istanbul|c8|v8|node:coverage)\s+ignore(?:\s+(?:next|else|if|file|start|stop|\d+))*',
    r'(?:node:coverage|c8|v8)\s+(?:disable|enable)',
    WEBPACK_ITEM + r'(?:\s*,\s*' + WEBPACK_ITEM + ')*',
    r'@vite-ignore', r'[#@]__(?:PURE|NO_SIDE_EFFECTS|INLINE|NOINLINE)__', r'[#@]\s*source(?:Mapping)?URL=\S+',
    r'svelte-ignore\s+[\w-]+(?:\s+[\w-]+)*', r'@vue-(?:ignore|expect-error|skip)',
    r'deno-lint-ignore(?:-file)?(?:\s+[\w-]+)*', r'deno-fmt-ignore(?:-file)?', r'dprint-ignore(?:-file)?',
    r'noqa(?:\s*:\s*[A-Z]+\d*(?:\s*,\s*[A-Z]+\d*)*)?', r'ruff\s*:\s*noqa(?:\s*:\s*[A-Z]+\d*(?:\s*,\s*[A-Z]+\d*)*)?',
    r'type\s*:\s*ignore(?:\[[\w\s,-]+\])?',
    r'pyright\s*:\s*(?:ignore(?:\[[\w\s,]+\])?|basic|strict|standard|\w+\s*=\s*\w+(?:\s*,\s*\w+\s*=\s*\w+)*)',
    r'mypy\s*:\s*[\w-]+(?:\s*=\s*\S+)?(?:\s*,\s*[\w-]+(?:\s*=\s*\S+)?)*',
    r'pylint\s*:\s*(?:disable|enable)\s*=\s*[\w-]+(?:\s*,\s*[\w-]+)*', r'pylint\s*:\s*skip-file',
    r'pragma\s*:?\s*no\s*(?:cover|branch|mutate)', r'pragma\s+once',
    r'fmt\s*:\s*(?:off|on|skip)', r'isort\s*:\s*(?:skip|skip_file|off|on)', r'yapf\s*:\s*(?:disable|enable)',
    r'nosec(?:\s+B\d+(?:\s*,\s*B\d+)*)?', r'nosemgrep(?:\s*:\s*[\w.,-]+)?', r'gitleaks\s*:\s*allow',
    r'checkov\s*:\s*skip=\S+(?:\s*:.*)?', r'tfsec\s*:\s*ignore\s*:\s*\S+', r'trivy\s*:\s*ignore\s*:\s*\S+',
    r'kics-scan\s+(?:ignore|ignore-line|ignore-block|disable=\S+)',
    r'hadolint\s+(?:global\s+)?ignore\s*=\s*DL\d+(?:\s*,\s*DL\d+)*', r'NOSONAR',
    r'shellcheck(?:\s+(?:disable|enable|source|shell|external-sources|source-path)=\S+)+',
    r'-\*-\s*(?:[\w-]+\s*:\s*[\w.+-]+\s*;?\s*)+-\*-', r'-\*-\s*[\w+-]+\s*-\*-',
    r'(?:vim?|ex)\s*:\s*set?\s+(?:no)?\w+(?:=\S+)?(?:\s+(?:no)?\w+(?:=\S+)?)*\s*:', r'coding[:=]\s*[\w-]+',
    r'swiftlint:(?:disable|enable)(?::(?:next|this|previous))?\s+\w+(?:\s+\w+)*',
    r'swift-format-ignore(?:-file)?(?:\s*:\s*[\w, ]+)?',
    r'rubocop:(?:disable|enable|todo)\s+[\w/]+(?:\s*,\s*[\w/]+)*', r'frozen_string_literal:\s*(?:true|false)',
    r'typed:\s*(?:ignore|false|true|strict|strong)', r'encoding:\s*[\w-]+',
    r'(?:cspell|spell-checker):\s*(?:disable|enable|disable-next-line|disable-line)',
    r'markdownlint-(?:disable|enable|capture|restore|disable-next-line|disable-line|disable-file|enable-file)'
    r'(?:\s+(?:MD\d{3}|[a-z]+(?:-[a-z]+)+))*',
    r'jscpd:ignore-(?:start|end)', r'yaml-language-server:\s*\$schema=\S+', r':schema\s+\S+',
    r'@generated(?:\s.*)?', r'Code generated .* DO NOT EDIT\.?', r'DO NOT EDIT\.?', r'<auto-generated.*',
    r'noinspection\s+\w+(?:\s*,?\s*\w+)*', r'language=\w+(?:\s+(?:prefix|suffix)=.*)?',
    r'@formatter:(?:off|on)', r'clang-format\s+(?:off|on)', r'NOLINT(?:NEXTLINE|BEGIN|END)?(?:\([\w,.*-]+\))?',
    r'ktlint-(?:disable|enable)(?::[\w:,-]+)?',
    r'@flow(?:\s+(?:strict|strict-local|weak))?', r'@noflow', r'@format', r'@noformat',
    r'@preserve',
]
DIRECTIVE_GO = [
    r'go:(?:build|generate|embed|linkname|noinline|nosplit|noescape)\s.*', r'\+build\s.*',
    r'nolint(?::[\w-]+(?:,[\w-]+)*)?(?:\s+//\s*.+)?', r'lint:(?:ignore|file-ignore)\s+\S+\s+.+',
]
DIRECTIVE_BLOCK = [
    r'eslint-disable(?:\s+' + RULE_LIST + ')?' + WHY,
    r'eslint-enable(?:\s+' + RULE_LIST + ')?' + WHY,
    r'eslint-env\s+[\w-]+(?:\s*,\s*[\w-]+)*',
    r'eslint\s+[@\w./-]+\s*:\s*' + SEVERITY + r'(?:\s*,\s*[@\w./-]+\s*:\s*' + SEVERITY + ')*',
    r'globals?\s+' + GLOBAL_ITEM + r'(?:\s*,\s*' + GLOBAL_ITEM + ')*',
    r'exported\s+[\w$]+(?:\s*,\s*[\w$]+)*',
]
DIRECTIVE_SQL = [
    r'migrate:(?:up|down)(?:\s+\w+:\S+)*',
    r'\+goose\s+(?:Up|Down|StatementBegin|StatementEnd|NO TRANSACTION|ENVSUB ON|ENVSUB OFF)',
    r'\+migrate\s+(?:Up|Down|StatementBegin|StatementEnd)(?:\s+notransaction)?',
    r'(?:Up|Down)\s+Migration',
    r'>\s*statement-breakpoint',
    r'name:\s*\w+\s+:(?:one|many|exec|execrows|execresult|execlastid|copyfrom|batchexec|batchmany|batchone)',
    r'atlas:\w+(?:\s+\S+)*', r'liquibase\s+formatted\s+sql', r'changeset\s+\S+:\S+(?:\s+\w+:\S+)*',
    r'rollback\s+(?:(?:drop|alter|delete|insert|update|create|truncate|rename)\s.+|not\s+required|empty)',
    r'(?:Create|Alter|Drop|Rename|Add)(?:Table|Index|ForeignKey|Enum|Extension|Column|PrimaryKey|Schema|Sequence|View)',
    r'Warnings:',
]
DIRECTIVE_DOCKER = [r'syntax\s*=\s*\S+', r'escape\s*=\s*\S', r'check\s*=\s*\S+']


def compile_full(parts):
    return re.compile('(?:' + '|'.join(parts) + r')\s*', re.I)


RE_DIRECTIVE = compile_full(DIRECTIVE_ANY)
RE_DIRECTIVE_BLOCK = compile_full(DIRECTIVE_ANY + DIRECTIVE_BLOCK)
RE_DIRECTIVE_SQL = compile_full(DIRECTIVE_SQL)
RE_DIRECTIVE_DOCKER = compile_full(DIRECTIVE_DOCKER)
RE_DIRECTIVE_GO = compile_full(DIRECTIVE_GO)
RE_TYPE_ONLY = re.compile(
    r'@(?:type|satisfies|this|extends|augments|implements|enum)\s*' + BRACES + r'\s*'
    r'|@typedef\s*' + BRACES + r'\s*[\w.$]+\s*'
    r'|@template\s+[\w$]+(?:\s*,\s*[\w$]+)*\s*'
    r'|@import\s+.+\s+from\s+[\'"][^\'"]+[\'"]\s*'
    r'|@callback\s+[\w$]+\s*'
    r'|@(?:param|arg|argument|property|prop)\s*' + BRACES + r'\s*\[?[\w.$]+(?:=[^\]]*)?\]?\s*'
    r'|@returns?\s*' + BRACES + r'\s*'
)
RE_SAFETY = re.compile(r'SAFETY:\s*\S.*')
RE_LICENSE = re.compile(
    r'SPDX-License-Identifier:\s*[\w.+()-]+|copyright\s*(?:\(c\)|©)?\s*\d{4}|©\s*\d{4}|all rights reserved|'
    r'@license\s+[\w.+-]+',
    re.I,
)
LICENSE_MAX_START = 2
RE_GENERATED = re.compile(r'@generated\b|Code generated .*DO NOT EDIT|DO NOT EDIT|<auto-generated')
RE_URL = re.compile(r'https?://[^\s)>\]\'"`]+')
RE_BAD_URL = re.compile(
    r'slack\.com/|\.slack\.com|notion\.(so|site)/|github\.com/[^/\s]+/[^/\s]+/(pull|commit|commits|compare)/|'
    r'^https?://(localhost|127\.|0\.0\.0\.0|\[::1\]|[^/]*\.local(:|/|$)|[^/]*\.internal(:|/|$)|'
    r'(www\.)?example\.(com|org|net)(:|/|$))',
    re.I,
)
LINK_BLOCK_MAX_LINES = 4
RE_URL_SCHEME_END = re.compile(r'(?<![\w.+-])(?:https?|wss?|ftp|file|s3|gs):$')
RE_URL_HOST_START = re.compile(r'(?:localhost\b|[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b|\d+\.\d+\.\d+\.\d+)')
RE_HISTORY = re.compile(
    r'(?<![A-Za-z])TASK[-_ ]?#?\d+|(?<![A-Za-z])Task\s*#?\d+|태스크\s*#?\d+|(?<!\d)1\d{9}\.\d{6}(?!\d)|'
    r'(?<![A-Za-z0-9])p1\d{15}(?!\d)|slack\.com/|(?<!\d)20\d\d[-.]\d{1,2}[-.]\d{1,2}(?!\d)|'
    r'(?<!\d)\d{1,2}:\d{2}\s*KST(?![A-Za-z])|윤성호|박상요|최용철|강정모|이상민|오승환|이은우|최형석',
    re.I,
)
RE_PUBLIC_TAG = re.compile(r'(^|\s)@(public|packageDocumentation)\b')
RE_VERSION_PIN = re.compile(r'^\s*-?\s*uses:\s*\S+@[0-9a-f]{40}\s*$')

DOC_LINE_LANGS = {'rust', 'swift', 'dart', 'csharp', 'prisma'}
NESTED_BLOCK_LANGS = {'rust', 'swift', 'kotlin', 'dart'}
REGEX_KEYWORDS = {'return', 'typeof', 'instanceof', 'in', 'of', 'new', 'delete', 'void', 'throw', 'case', 'do',
                  'else', 'yield', 'await'}
INTEGRATION_BRANCHES = {'main', 'master', 'dev', 'develop', 'upstream-base'}

MESSAGE = (
    '새 주석 금지(코드 맥락 유지 규칙, context-maintenance): 이 주석은 허용 5가지에 들지 않습니다. '
    '허용: ① 파일 첫 줄의 저작권·라이선스 머리말 ② 외부 의존성·플랫폼이 강제하는 동작(이번에 넣은 벤더 문서·issue 링크, 4줄 이하) '
    '③ lint·포맷 표시(eslint-disable·prettier-ignore·@ts-expect-error 등)와 anti-slop `// SAFETY:` '
    '④ 공개 API doc(export·pub 선언 바로 위이고 `@public` 표시) ⑤ issue·RFC 링크. '
    '주석을 지우고 이유는 PR 본문·ADR로, 지킬 제약은 이름·타입·테스트로 옮기세요.'
)
REASONS = {
    'history': 'Task 번호·날짜·사람 이름·Slack 같은 이력이 든 주석',
    'doc-not-public': '공개 API doc이 아닌 doc 주석·docstring(export·pub 선언 바로 위이고 `@public` 표시가 있어야 함)',
    'not-allowed': '허용 5가지가 아닌 주석(코드 서술·이유·주석 처리한 코드 등)',
}


def has_history(text):
    return bool(RE_HISTORY.search(RE_URL.sub(lambda m: ' slack.com/ ' if 'slack.com' in m.group(0) else ' ', text)))


def lang_of(path):
    base = os.path.basename(path)
    if base in LANG_BY_NAME:
        return LANG_BY_NAME[base]
    if base.startswith('Dockerfile') or base.endswith('.Dockerfile'):
        return 'docker'
    if base.startswith('Makefile'):
        return 'hash'
    low = base.lower()
    if low.endswith('.min.js') or low.endswith('.min.css'):
        return None
    ext = os.path.splitext(low)[1]
    if ext in SKIP_EXT:
        return None
    return LANG_BY_EXT.get(ext)


def should_check(path):
    if not path or SKIP_PATH.search(path):
        return None
    return lang_of(path)


class Comment:
    def __init__(self, kind, start, raw, trailing, prefix, marker):
        self.kind = kind
        self.start = start
        self.raw = raw
        self.trailing = trailing
        self.prefix = prefix
        self.marker = marker
        self.end = start + raw.count('\n')


def line_prefix(text, i):
    j = text.rfind('\n', 0, i) + 1
    return text[j:i]


def make_comment(out, kind, text, i, j, line, marker):
    prefix = line_prefix(text, i)
    out.append(Comment(kind, line, text[i:j], bool(prefix.strip()), prefix, marker))


def scan_quoted(text, i, quote, multiline, escapes=True):
    n = len(text)
    j = i + len(quote)
    while j < n:
        c = text[j]
        if escapes and c == '\\':
            j += 2
            continue
        if text.startswith(quote, j):
            return j + len(quote)
        if c == '\n' and not multiline:
            return j
        j += 1
    return n


def starts_inside_block(text):
    for raw in text.split('\n'):
        s = raw.strip()
        if not s:
            continue
        if not s.startswith('*'):
            return False
        break
    a = text.find('*/')
    b = text.find('/*')
    return a != -1 and (b == -1 or a < b)


def lex_clike(text, lang, fragment=False, line0=0):
    out = []
    n = len(text)
    i = 0
    line = line0
    js = lang == 'js'
    slash_line = lang != 'css'
    hash_line = lang in ('php', 'hcl')
    nested = lang in NESTED_BLOCK_LANGS
    prev = ''
    last_word = ''
    stack = []
    if text.startswith('#!'):
        i = text.find('\n')
        i = n if i == -1 else i
    if fragment and starts_inside_block(text):
        j = text.find('*/') + 2
        out.append(Comment('block', line, text[:j], False, '', '/*'))
        line += text.count('\n', 0, j)
        i = j

    def template(k):
        nonlocal line
        while k < n:
            c = text[k]
            if c == '\\':
                if k + 1 < n and text[k + 1] == '\n':
                    line += 1
                k += 2
                continue
            if c == '`':
                return k + 1, False
            if c == '$' and k + 1 < n and text[k + 1] == '{':
                stack.append(0)
                return k + 2, True
            if c == '\n':
                line += 1
            k += 1
        return n, False

    while i < n:
        c = text[i]
        if c == '\n':
            line += 1
            i += 1
            continue
        if c in ' \t\r\f\v':
            i += 1
            continue
        two = text[i:i + 2]
        if two == '/*':
            if nested:
                depth = 1
                j = i + 2
                while j < n and depth:
                    if text.startswith('/*', j):
                        depth += 1
                        j += 2
                    elif text.startswith('*/', j):
                        depth -= 1
                        j += 2
                    else:
                        j += 1
            else:
                j = text.find('*/', i + 2)
                j = n if j == -1 else j + 2
            raw = text[i:j]
            kind = 'doc' if raw.startswith('/**') and not raw.startswith('/**/') else 'block'
            make_comment(out, kind, text, i, j, line, '/*')
            line += raw.count('\n')
            i = j
            continue
        if slash_line and two == '//' and RE_URL_SCHEME_END.search(line_prefix(text, i)) and RE_URL_HOST_START.match(
                text, i + 2):
            i += 2
            prev = '/'
            continue
        if (slash_line and two == '//') or (hash_line and c == '#'):
            j = text.find('\n', i)
            j = n if j == -1 else j
            raw = text[i:j]
            kind = 'line'
            if lang in DOC_LINE_LANGS and raw.startswith('///') and not raw.startswith('////'):
                kind = 'doc'
            if lang == 'rust' and raw.startswith('//!'):
                kind = 'innerdoc'
            make_comment(out, kind, text, i, j, line, '#' if c == '#' else '//')
            i = j
            continue
        if lang in ('css', 'scss') and text.startswith('url(', i):
            j = text.find(')', i)
            j = n if j == -1 else j + 1
            line += text.count('\n', i, j)
            i = j
            prev = ')'
            continue
        if c == '"':
            if lang in ('kotlin', 'swift', 'dart') and text.startswith('"""', i):
                j = scan_quoted(text, i, '"""', True)
            else:
                j = scan_quoted(text, i, '"', lang in ('rust', 'csharp', 'php'))
            line += text.count('\n', i, j)
            i = j
            prev = 'a'
            last_word = ''
            continue
        if c == "'":
            if lang in ('js', 'php', 'dart', 'css', 'scss', 'hcl'):
                if lang == 'dart' and text.startswith("'''", i):
                    j = scan_quoted(text, i, "'''", True)
                else:
                    j = scan_quoted(text, i, "'", lang == 'php')
            else:
                m = re.match(r"'(\\.[^'\n]{0,10}|[^\\'\n])'", text[i:i + 16])
                j = i + m.end() if m else i + 1
            line += text.count('\n', i, j)
            i = j
            prev = 'a'
            last_word = ''
            continue
        if c == '`':
            if js:
                j, in_expr = template(i + 1)
                i = j
                prev = 'a' if not in_expr else '{'
                last_word = ''
                continue
            if lang == 'go':
                j = text.find('`', i + 1)
                j = n if j == -1 else j + 1
                line += text.count('\n', i, j)
                i = j
                prev = 'a'
                continue
            j = text.find('`', i + 1)
            k = text.find('\n', i + 1)
            if j != -1 and (k == -1 or j < k):
                i = j + 1
            else:
                i += 1
            prev = 'a'
            continue
        if js and c == '/' and (prev == '' or prev in '(,=:[!&|?{};+-*%<>~^' or last_word in REGEX_KEYWORDS):
            j = i + 1
            in_class = False
            closed = False
            while j < n and text[j] != '\n':
                d = text[j]
                if d == '\\':
                    j += 2
                    continue
                if in_class:
                    if d == ']':
                        in_class = False
                elif d == '[':
                    in_class = True
                elif d == '/':
                    closed = True
                    break
                j += 1
            if closed:
                j += 1
                while j < n and (text[j].isalnum() or text[j] == '_'):
                    j += 1
                i = j
                prev = 'a'
                last_word = ''
                continue
            i += 1
            prev = '/'
            last_word = ''
            continue
        if lang == 'csharp' and text.startswith('@"', i):
            j = scan_quoted(text, i + 1, '"', True, escapes=False)
            line += text.count('\n', i, j)
            i = j
            prev = 'a'
            continue
        if c.isalpha() or c == '_' or c == '$':
            if lang == 'rust' and c in 'rb':
                m = re.match(r'b?r(#*)"', text[i:i + 40])
                if m:
                    end = '"' + m.group(1)
                    j = text.find(end, i + m.end())
                    j = n if j == -1 else j + len(end)
                    line += text.count('\n', i, j)
                    i = j
                    prev = 'a'
                    continue
            m = re.match(r'[\w$]+', text[i:i + 200])
            last_word = m.group(0)
            i += m.end()
            prev = 'a'
            continue
        if js and stack:
            if c == '{':
                stack[-1] += 1
            elif c == '}':
                if stack[-1] == 0:
                    stack.pop()
                    j, in_expr = template(i + 1)
                    i = j
                    prev = 'a' if not in_expr else '{'
                    last_word = ''
                    continue
                stack[-1] -= 1
        prev = c
        last_word = ''
        i += 1
    return out


def lex_python(text, line0=0):
    out = []
    strings = []
    n = len(text)
    i = 0
    line = line0
    depth = 0
    if text.startswith('#!'):
        i = text.find('\n')
        i = n if i == -1 else i
    while i < n:
        c = text[i]
        if c == '\n':
            line += 1
            i += 1
            continue
        if c == '#':
            j = text.find('\n', i)
            j = n if j == -1 else j
            make_comment(out, 'line', text, i, j, line, '#')
            i = j
            continue
        m = re.match(r'([rRbBuUfF]{0,2})(\'\'\'|"""|\'|")', text[i:i + 6]) if (c in '\'"' or c.isalpha()) else None
        if m and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == '_')):
            q = m.group(2)
            start = i
            j = scan_quoted(text, i + len(m.group(1)), q, len(q) == 3)
            prefix = line_prefix(text, start)
            rest_end = text.find('\n', j)
            rest = text[j:n if rest_end == -1 else rest_end]
            if depth == 0 and not prefix.strip() and (not rest.strip() or rest.strip().startswith('#')):
                strings.append((line, text[start:j], prefix))
            line += text.count('\n', start, j)
            i = j
            continue
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth = max(0, depth - 1)
        elif c == '\\' and i + 1 < n and text[i + 1] == '\n':
            line += 1
            i += 2
            continue
        if c.isalpha() or c == '_':
            m = re.match(r'\w+', text[i:i + 200])
            i += m.end()
            continue
        i += 1
    for start, raw, prefix in strings:
        out.append(Comment('docstring', start, raw, False, prefix, '"'))
    return out


def lex_shell(text, line0=0):
    out = []
    n = len(text)
    i = 0
    line = line0
    if text.startswith('#!'):
        i = text.find('\n')
        i = n if i == -1 else i
    while i < n:
        c = text[i]
        if c == '\n':
            line += 1
            i += 1
            continue
        if c == '\\':
            if i + 1 < n and text[i + 1] == '\n':
                line += 1
            i += 2
            continue
        if c == '#' and (i == 0 or text[i - 1] in ' \t\n;&|()'):
            j = text.find('\n', i)
            j = n if j == -1 else j
            make_comment(out, 'line', text, i, j, line, '#')
            i = j
            continue
        if c == "'":
            j = scan_quoted(text, i, "'", True, escapes=text[i - 1:i] == '$')
            line += text.count('\n', i, j)
            i = j
            continue
        if c == '"':
            j = scan_quoted(text, i, '"', True)
            line += text.count('\n', i, j)
            i = j
            continue
        if text.startswith('<<', i) and not text.startswith('<<<', i):
            m = re.match(r'<<(-?)\s*([\'"]?)([A-Za-z_][\w]*)\2', text[i:i + 80])
            if m:
                eol = text.find('\n', i)
                if eol == -1:
                    break
                strip = m.group(1) == '-'
                k = eol + 1
                found = False
                while k < n:
                    e = text.find('\n', k)
                    e = n if e == -1 else e
                    body = text[k:e]
                    if (body.lstrip('\t') if strip else body).rstrip() == m.group(3):
                        found = True
                        break
                    k = e + 1
                rest = text[i + m.end():eol]
                for mm in re.finditer(r'(^|[\s;&|()])(#.*)$', rest):
                    pos = i + m.end() + mm.start(2)
                    make_comment(out, 'line', text, pos, eol, line, '#')
                line += text.count('\n', i, k if found else n)
                i = k if found else n
                continue
        i += 1
    return out


YAML_PROSE_KEYS = {'value', 'description', 'body', 'text', 'message', 'about', 'help', 'summary', 'title', 'label',
                   'placeholder', 'comment', 'comments', 'notes', 'changelog', 'markdown', 'md', 'prompt',
                   'instructions', 'readme'}
RE_YAML_BLOCK = re.compile(r'^(\s*)(?:-\s+)?([\w./-]+)\s*:\s*(?:&\S+\s+)?(?:!\S*\s+)?[|>][-+0-9]*\s*(#.*)?$')


def yaml_block_is_code(key):
    key = key.lower()
    if key.endswith(('.md', '.txt', '.markdown', '.rst')):
        return False
    return key not in YAML_PROSE_KEYS


def lex_hash(text, lang, line0=0):
    out = []
    lines = text.split('\n')
    block = None
    for idx, raw in enumerate(lines):
        if idx == 0 and raw.startswith('#!'):
            continue
        if block is not None:
            if not raw.strip():
                continue
            if len(raw) - len(raw.lstrip()) > block[0]:
                if not block[1]:
                    continue
            else:
                block = None
        if lang == 'yaml':
            m = RE_YAML_BLOCK.match(raw)
            if m:
                block = (len(m.group(1)), yaml_block_is_code(m.group(2)))
        s = raw.lstrip()
        if s.startswith('#') or (lang == 'ini' and s.startswith(';')):
            pos = len(raw) - len(s)
            out.append(Comment('line', line0 + idx, raw[pos:], False, raw[:pos], s[0]))
            continue
        quote = ''
        k = 0
        while k < len(raw):
            ch = raw[k]
            if quote:
                if ch == '\\' and quote == '"':
                    k += 2
                    continue
                if ch == quote:
                    quote = ''
            elif ch in '\'"' and (k == 0 or not raw[k - 1].isalnum()):
                quote = ch
            elif ch == '#' and k > 0 and raw[k - 1] in ' \t':
                out.append(Comment('line', line0 + idx, raw[k:], True, raw[:k], '#'))
                break
            k += 1
    return out


def lex_sql(text, line0=0):
    out = []
    n = len(text)
    i = 0
    line = line0
    while i < n:
        c = text[i]
        if c == '\n':
            line += 1
            i += 1
            continue
        if text.startswith('--', i) or (c == '#' and (i + 1 >= n or text[i + 1] in ' \t\n') and
                                        not line_prefix(text, i).strip()):
            j = text.find('\n', i)
            j = n if j == -1 else j
            make_comment(out, 'line', text, i, j, line, '--' if c == '-' else '#')
            i = j
            continue
        if text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j == -1 else j + 2
            make_comment(out, 'block', text, i, j, line, '/*')
            line += text.count('\n', i, j)
            i = j
            continue
        if c == "'" or c == '"':
            j = i + 1
            while j < n:
                if text[j] == c:
                    if j + 1 < n and text[j + 1] == c:
                        j += 2
                        continue
                    break
                if text[j] == '\\' and c == "'":
                    j += 2
                    continue
                j += 1
            j = min(n, j + 1)
            line += text.count('\n', i, j)
            i = j
            continue
        i += 1
    return out


def lex_html(text, lang, line0=0):
    out = []
    pos = 0
    tag = re.compile(r'<!--|<script\b[^>]*>|<style\b[^>]*>', re.I)
    while True:
        m = tag.search(text, pos)
        if not m:
            break
        line = line0 + text.count('\n', 0, m.start())
        if m.group(0) == '<!--':
            j = text.find('-->', m.end())
            j = len(text) if j == -1 else j + 3
            make_comment(out, 'block', text, m.start(), j, line, '<!--')
            pos = j
            continue
        is_script = m.group(0).lower().startswith('<script')
        close = re.compile(r'</script\s*>' if is_script else r'</style\s*>', re.I).search(text, m.end())
        end = close.start() if close else len(text)
        body = text[m.end():end]
        body_line = line0 + text.count('\n', 0, m.end())
        if is_script:
            sub = lex_clike(body, 'js', False, body_line)
        else:
            sub_lang = 'scss' if re.search(r'lang=["\']?(scss|sass|less)', m.group(0)) else 'css'
            sub = lex_clike(body, sub_lang, False, body_line)
        for s in sub:
            s.prefix = s.prefix if s.start != body_line else text[text.rfind('\n', 0, m.end()) + 1:m.end()] + s.prefix
            s.trailing = bool(s.prefix.strip())
        out.extend(sub)
        pos = end
    return out


def lex(text, lang, fragment=False):
    if lang == 'python':
        return lex_python(text)
    if lang == 'shell':
        return lex_shell(text)
    if lang in ('hash', 'ini', 'docker', 'yaml'):
        return lex_hash(text, lang)
    if lang == 'sql':
        return lex_sql(text)
    if lang == 'html':
        return lex_html(text, lang)
    return lex_clike(text, lang, fragment)


def body_lines(c):
    raw = c.raw
    res = []
    if c.kind == 'docstring':
        m = re.match(r'[rRbBuUfF]{0,2}(\'\'\'|"""|\'|")', raw)
        q = m.group(1)
        inner = raw[m.end():]
        if inner.endswith(q):
            inner = inner[:-len(q)]
        for k, part in enumerate(inner.split('\n')):
            res.append((c.start + k, part.strip()))
        return res
    parts = raw.split('\n')
    for k, part in enumerate(parts):
        s = part.strip()
        if c.marker == '/*':
            if k == 0:
                s = re.sub(r'^/\*+!?', '', s)
            s = re.sub(r'\*+/$', '', s)
            if k > 0:
                s = re.sub(r'^\*+(?!/)', '', s)
        elif c.marker == '<!--':
            if k == 0:
                s = s[4:]
            if s.endswith('-->'):
                s = s[:-3]
        elif c.marker == '//':
            s = s[2:]
            if c.kind in ('doc', 'innerdoc'):
                s = s[1:]
        elif c.marker == '--':
            s = s[2:]
        elif c.marker in ('#', ';'):
            s = s[1:]
        res.append((c.start + k, s.strip()))
    return res


def group_comments(comments):
    groups = []
    for c in sorted(comments, key=lambda x: x.start):
        if (groups and c.kind in ('line', 'doc', 'innerdoc') and not c.trailing and c.raw.count('\n') == 0):
            g = groups[-1]
            last = g[-1]
            if (last.kind == c.kind and not last.trailing and last.marker == c.marker and last.end + 1 == c.start
                    and last.raw.count('\n') == 0):
                g.append(c)
                continue
        groups.append([c])
    return groups


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def is_directive(body, lang, in_block, raw=''):
    pattern = RE_DIRECTIVE_BLOCK if in_block else RE_DIRECTIVE
    if pattern.fullmatch(body):
        return True
    if lang == 'go' and raw.startswith('//') and raw[2:3] not in (' ', '\t') and RE_DIRECTIVE_GO.fullmatch(body):
        return True
    if lang == 'sql' and RE_DIRECTIVE_SQL.fullmatch(body):
        return True
    if lang == 'docker' and RE_DIRECTIVE_DOCKER.fullmatch(body):
        return True
    return False


def type_only(bodies):
    texts = [b for b in bodies if b]
    return bool(texts) and all(RE_TYPE_ONLY.fullmatch(b) for b in texts)


def safety_ok(lang, lines, comment, end_idx, comment_only):
    if lang not in ('js', 'rust'):
        return False
    want = re.compile(r'\bas\s+(?!const\b)\S') if lang == 'js' else re.compile(r'\bunsafe\b')
    if comment.trailing:
        return bool(want.search(comment.prefix))
    k = end_idx + 1
    while k < len(lines) and (k in comment_only or not lines[k].strip()):
        k += 1
    if k >= len(lines):
        return False
    first = lines[k]
    indent = len(first) - len(first.lstrip())
    for j in range(k, min(len(lines), k + 8)):
        raw = lines[j]
        if j > k:
            ind = len(raw) - len(raw.lstrip())
            if raw.strip() and ind <= indent and not raw.lstrip().startswith((')', ']', '}')):
                break
        if want.search(raw):
            return True
    return False


def next_code_line(lines, end_idx, comment_only):
    k = end_idx + 1
    while k < len(lines):
        s = lines[k].strip()
        if k in comment_only:
            k += 1
            continue
        if s.startswith('@') or s.startswith('#[') or s.startswith('#!['):
            k += 1
            continue
        if not s:
            return None
        return lines[k]
    return None


def container_line(lines, idx, comment_only):
    k = idx - 1
    while k >= 0:
        raw = lines[k]
        if raw.strip() and k not in comment_only and not raw[:1].isspace():
            return raw
        k -= 1
    return None


RE_JS_PUBLIC = re.compile(r'^\s*(export\s|module\.exports\b|exports\.)')
RE_JS_CONTAINER = re.compile(
    r'^export\s+(default\s+)?(declare\s+)?(abstract\s+)?(interface|type|class|enum|namespace|const\s+enum)\b')
RE_JS_DECL = re.compile(r'^\s*(declare\s|interface\s|type\s|function\s|class\s|const\s|let\s|var\s|namespace\s|enum\s)')


def is_public_target(lang, path, lines, block_start, block_end, comment_only, kind):
    target = next_code_line(lines, block_end, comment_only)
    if target is None:
        return False
    s = target.strip()
    indented = target[:1].isspace()
    if lang == 'js':
        if RE_JS_PUBLIC.match(target) and not indented:
            return True
        if path.endswith('.d.ts') and RE_JS_DECL.match(target):
            return True
        if indented and not re.match(r'(private|protected|#)', s):
            cont = container_line(lines, block_start, comment_only)
            return bool(cont and RE_JS_CONTAINER.match(cont))
        return False
    if lang == 'rust':
        if kind == 'innerdoc':
            return os.path.basename(path) == 'lib.rs'
        if re.match(r'pub\s', s):
            return True
        if indented:
            cont = container_line(lines, block_start, comment_only)
            return bool(cont and re.match(r'pub\s+(struct|enum|trait|union)\b', cont) and not re.match(r'(fn|let)\s', s))
        return False
    if lang == 'go':
        return bool(re.match(r'(func|type|var|const)\s+(\([^)]*\)\s*)?[A-Z]', s)) and not indented
    if lang in ('java', 'csharp'):
        return bool(re.search(r'\b(public|protected)\b', s))
    if lang == 'kotlin':
        return bool(re.search(r'\b(fun|class|interface|object|val|var|enum|typealias|constructor)\b', s)) and not re.search(
            r'\b(private|internal)\b', s)
    if lang == 'swift':
        return bool(re.search(r'\b(public|open)\b', s))
    if lang == 'dart':
        m = re.search(r'\b(class|enum|mixin|extension|typedef|void|final|const|var|\w+)\s+([A-Za-z_]\w*)', s)
        return bool(m) and not m.group(2).startswith('_')
    if lang == 'prisma':
        return True
    if lang == 'php':
        return bool(re.search(r'\b(public|function|class|interface|trait)\b', s)) and not re.search(
            r'\b(private|protected)\b', s)
    if lang == 'c':
        return path.endswith(('.h', '.hpp')) and not s.startswith('static')
    return False


def python_doc_public(lines, idx):
    if not 0 <= idx < len(lines):
        return False
    indent = len(lines[idx]) - len(lines[idx].lstrip())
    k = idx - 1
    while k >= 0 and not lines[k].strip():
        k -= 1
    if k < 0 or not lines[k].split('#')[0].rstrip().endswith(':'):
        return False
    for j in range(k, max(-1, k - 40), -1):
        raw = lines[j]
        s = raw.strip()
        if not s:
            continue
        ind = len(raw) - len(raw.lstrip())
        m = re.match(r'(async\s+def|def|class)\s+(\w+)', s)
        if m and ind < indent:
            name = m.group(2)
            return not name.startswith('_') or (name.startswith('__') and name.endswith('__'))
        if ind < indent and not s.startswith((')', ']', '}')):
            return False
    return False


def link_ok(bodies, touched):
    texts = [b for _, b in bodies if b]
    if not texts or len(texts) > LINK_BLOCK_MAX_LINES:
        return False
    urls = RE_URL.findall('\n'.join(texts))
    if not urls or any(RE_BAD_URL.search(u) for u in urls):
        return False
    return any(ln in touched and RE_URL.search(b) for ln, b in bodies)


def classify(group, lang, path, lines, comment_only, touched=frozenset()):
    first = group[0]
    bodies = []
    for c in group:
        bodies.extend(body_lines(c))
    texts = [b for _, b in bodies]
    joined = '\n'.join(texts)
    start_idx = first.start
    end_idx = group[-1].end
    per_line_ok = {}
    if first.kind in ('line', 'doc', 'innerdoc') and first.marker != '/*':
        for c in group:
            for ln, b in body_lines(c):
                ok = is_directive(b, lang, False, c.raw.strip())
                if not ok and RE_SAFETY.fullmatch(b) and len(group) == 1:
                    ok = safety_ok(lang, lines, c, c.end, comment_only)
                per_line_ok[ln] = ok
        if lang == 'yaml' and len(group) == 1 and first.trailing and len(texts) == 1 and RE_VERSION_PIN.match(
                first.prefix) and re.fullmatch(r'\S+', texts[0]):
            per_line_ok[bodies[0][0]] = True
    else:
        flat = ' '.join(b for b in texts if b)
        ok = is_directive(flat, lang, True) or (lang == 'js' and first.kind == 'doc' and type_only(texts))
        if not ok and RE_SAFETY.fullmatch(flat):
            ok = safety_ok(lang, lines, first, end_idx, comment_only)
        for ln, _ in bodies:
            per_line_ok[ln] = ok
    if all(per_line_ok.values()):
        hist = [ln for ln, b in bodies if has_history(b) and not RE_LICENSE.search(b)]
        return per_line_ok, None if not hist else 'history', set(hist)
    if RE_LICENSE.search(joined) and start_idx <= LICENSE_MAX_START and not first.trailing:
        return {ln: True for ln, _ in bodies}, None, set()
    bad = set(ln for ln, ok in per_line_ok.items() if not ok)
    if has_history(joined):
        return per_line_ok, 'history', bad
    if link_ok(bodies, touched):
        return {ln: True for ln, _ in bodies}, None, set()
    public = bool(RE_PUBLIC_TAG.search(joined))
    go_doc = lang == 'go' and first.kind == 'line' and not first.trailing
    if first.kind in ('doc', 'innerdoc') or go_doc:
        if public and is_public_target(lang, path, lines, start_idx, end_idx, comment_only, first.kind):
            return {ln: True for ln, _ in bodies}, None, set()
        if not go_doc:
            return per_line_ok, 'doc-not-public', bad
    if first.kind == 'docstring':
        if public and python_doc_public(lines, start_idx):
            return {ln: True for ln, _ in bodies}, None, set()
        return per_line_ok, 'doc-not-public', bad
    return per_line_ok, 'not-allowed', bad


class Hunk:
    def __init__(self, old_start, new_start):
        self.old_start = old_start
        self.new_start = new_start
        self.old = []
        self.old_del = []
        self.new = []
        self.new_add = []


class FileChange:
    def __init__(self, path):
        self.path = path
        self.hunks = []


def unquote_path(p):
    p = p.strip()
    if p.startswith('"') and p.endswith('"'):
        p = p[1:-1]
        try:
            p = p.encode('latin1').decode('unicode_escape').encode('latin1').decode('utf-8', 'replace')
        except (UnicodeDecodeError, UnicodeEncodeError):
            pass
    return p


def parse_diff(text):
    files = []
    cur = None
    hunk = None
    rem_old = rem_new = 0
    for raw in text.split('\n'):
        if raw.endswith('\r'):
            raw = raw[:-1]
        if rem_old <= 0 and rem_new <= 0:
            if raw.startswith('diff --git '):
                m = re.match(r'diff --git (?:"?a/)(.*?)"? (?:"?b/)(.*?)"?$', raw)
                cur = FileChange(unquote_path(m.group(2)) if m else '')
                files.append(cur)
                hunk = None
                continue
            if cur is None:
                continue
            if raw.startswith('+++ '):
                p = unquote_path(raw[4:])
                cur.path = None if p == '/dev/null' else (p[2:] if p.startswith('b/') else p)
                continue
            if raw.startswith('--- '):
                continue
            m = re.match(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', raw)
            if m:
                hunk = Hunk(int(m.group(1)), int(m.group(3)))
                cur.hunks.append(hunk)
                rem_old = int(m.group(2)) if m.group(2) is not None else 1
                rem_new = int(m.group(4)) if m.group(4) is not None else 1
            continue
        if hunk is None:
            continue
        tag = raw[:1]
        body = raw[1:]
        if tag == '\\':
            continue
        if tag == '+':
            hunk.new.append(body)
            hunk.new_add.append(True)
            rem_new -= 1
        elif tag == '-':
            hunk.old.append(body)
            hunk.old_del.append(True)
            rem_old -= 1
        else:
            hunk.old.append(body)
            hunk.old_del.append(False)
            hunk.new.append(body)
            hunk.new_add.append(False)
            rem_old -= 1
            rem_new -= 1
    return [f for f in files if f.path]


def change_from_texts(path, old_text, new_text):
    fc = FileChange(path)
    h = Hunk(1, 1)
    a = old_text.split('\n')
    b = new_text.split('\n')
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1):
                h.old.append(a[i1 + k])
                h.old_del.append(False)
                h.new.append(b[j1 + k])
                h.new_add.append(False)
            continue
        for k in range(i1, i2):
            h.old.append(a[k])
            h.old_del.append(True)
        for k in range(j1, j2):
            h.new.append(b[k])
            h.new_add.append(True)
    fc.hunks.append(h)
    return fc


def comment_lines(comments):
    res = set()
    for c in comments:
        if c.trailing:
            continue
        for k in range(c.start, c.end + 1):
            res.add(k)
    return res


def tokens(s):
    return tuple(re.findall(r'\w+|[^\w\s]', s))


class RemovedPool:
    def __init__(self):
        self.items = []

    def add(self, text):
        self.items.append(tokens(text))

    def take(self, text):
        tok = tokens(text)
        if not tok:
            return False
        for k, item in enumerate(self.items):
            if item == tok:
                del self.items[k]
                return True
        return False


SHEBANG_LANGS = [
    (re.compile(r'python'), 'python'),
    (re.compile(r'\b(node|deno|bun|tsx|ts-node|zx)\b'), 'js'),
    (re.compile(r'\b(sh|bash|zsh|dash|ksh)\b'), 'shell'),
    (re.compile(r'\b(ruby|perl)\b'), 'hash'),
]


def file_lang(fc):
    lang = should_check(fc.path)
    if lang or not fc.path or SKIP_PATH.search(fc.path):
        return lang
    base = os.path.basename(fc.path)
    if os.path.splitext(base)[1] or base in LANG_BY_NAME:
        return None
    for h in fc.hunks:
        if h.new_start == 1 and h.new and h.new[0].startswith('#!'):
            for pattern, name in SHEBANG_LANGS:
                if pattern.search(h.new[0]):
                    return name
    return None


def is_generated(h, comments):
    if h.new_start != 1:
        return False
    for c in comments:
        if c.start >= 5:
            continue
        for ln, b in body_lines(c):
            if RE_GENERATED.search(b) and 0 <= ln < len(h.new_add) and not h.new_add[ln]:
                return True
    return False


def check_changes(changes):
    removed = RemovedPool()
    prepared = []
    for fc in changes:
        lang = file_lang(fc)
        if not lang:
            continue
        for h in fc.hunks:
            old_comments = lex('\n'.join(h.old), lang, h.old_start > 1)
            for c in old_comments:
                for ln, b in body_lines(c):
                    if 0 <= ln < len(h.old_del) and h.old_del[ln] and b:
                        removed.add(b)
            if not any(h.new_add):
                continue
            comments = lex('\n'.join(h.new), lang, h.new_start > 1)
            if is_generated(h, comments):
                continue
            prepared.append((fc.path, lang, h, comments))
    violations = []
    for path, lang, h, comments in prepared:
        only = comment_lines(comments)
        for group in group_comments(comments):
            touched = set(ln for c in group for ln in range(c.start, c.end + 1)
                          if 0 <= ln < len(h.new_add) and h.new_add[ln])
            if not touched:
                continue
            ok_map, reason, bad = classify(group, lang, path, h.new, only, touched)
            if reason is None:
                continue
            bodies = dict(ln_b for c in group for ln_b in body_lines(c))
            hits = []
            for ln in sorted(touched):
                b = bodies.get(ln, '')
                if not b:
                    continue
                if ok_map.get(ln) and ln not in bad:
                    continue
                if removed.take(b):
                    continue
                hits.append(ln)
            if hits:
                violations.append({
                    'path': path,
                    'line': h.new_start + hits[0],
                    'lines': [h.new_start + x for x in hits],
                    'text': h.new[hits[0]].strip()[:200],
                    'reason': reason,
                })
    return violations


def gh_escape(s):
    return s.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def gh_escape_prop(s):
    return gh_escape(s).replace(':', '%3A').replace(',', '%2C')


def report(violations, stream, annotate=False):
    total = sum(len(v['lines']) for v in violations)
    for v in violations:
        extra = '' if len(v['lines']) == 1 else ' (+%d줄)' % (len(v['lines']) - 1)
        stream.write('%s:%d: %s%s: %s\n' % (v['path'], v['line'], REASONS[v['reason']], extra, v['text']))
        if annotate:
            stream.write('::error file=%s,line=%d,title=no-new-comments::%s\n' % (
                gh_escape_prop(v['path']), v['line'], gh_escape(REASONS[v['reason']] + ' — ' + v['text'])))
    if violations:
        stream.write('\n새 주석 %d줄(%d곳)을 찾았습니다.\n%s\n' % (total, len(violations), MESSAGE))
    return total


def git(*args, cwd=None):
    return subprocess.run(['git', '-c', 'core.quotePath=false', *args], cwd=cwd, check=True,
                          capture_output=True).stdout.decode('utf-8', 'replace')


def git_diff(base, head, cwd=None):
    return git('diff', '--no-color', '--no-ext-diff', '-M', '-U99999', base, head, cwd=cwd)


def cmd_diff(args):
    text = open(args[0], encoding='utf-8', errors='replace').read() if args else sys.stdin.read()
    v = check_changes(parse_diff(text))
    report(v, sys.stdout)
    return 1 if v else 0


def cmd_git(args):
    if len(args) != 2:
        sys.stderr.write('usage: no_new_comments.py git BASE HEAD\n')
        return 2
    v = check_changes(parse_diff(git_diff(args[0], args[1])))
    report(v, sys.stdout)
    return 1 if v else 0


def is_integration_head(pr, head_ref):
    head_repo = ((pr.get('head') or {}).get('repo') or {}).get('full_name')
    base_repo = ((pr.get('base') or {}).get('repo') or {}).get('full_name')
    if not head_repo or head_repo != base_repo:
        return False
    return head_ref in INTEGRATION_BRANCHES or head_ref.startswith(('release-', 'release/'))


def cmd_ci(args):
    event = {}
    path = os.environ.get('GITHUB_EVENT_PATH')
    if path and os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            event = json.load(f)
    pr = event.get('pull_request') or {}
    head_ref = (pr.get('head') or {}).get('ref') or os.environ.get('GITHUB_HEAD_REF') or ''
    if is_integration_head(pr, head_ref):
        print('건너뜀: %s 은(는) 통합 브랜치라 각 기능 PR에서 이미 검사했습니다.' % head_ref)
        return 0
    parents = git('rev-list', '--parents', '-n', '1', 'HEAD').split()
    if len(parents) >= 3:
        base, head = 'HEAD^1', 'HEAD'
    else:
        base_sha = (pr.get('base') or {}).get('sha')
        if not base_sha:
            sys.stderr.write('PR 이벤트가 아니라 비교할 기준이 없습니다.\n')
            return 2
        subprocess.run(['git', 'fetch', '--no-tags', '--depth=200', 'origin', base_sha], check=False, capture_output=True)
        base = git('merge-base', base_sha, 'HEAD').strip()
        head = 'HEAD'
    v = check_changes(parse_diff(git_diff(base, head)))
    total = report(v, sys.stdout, annotate=True)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            if v:
                f.write('### no-new-comments: 새 주석 %d줄\n\n' % total)
                for x in v[:50]:
                    f.write('- `%s:%d` %s\n' % (x['path'], x['line'], REASONS[x['reason']]))
                f.write('\n' + MESSAGE + '\n')
            else:
                f.write('### no-new-comments: 새 주석 없음\n')
    return 1 if v else 0


def apply_edit(text, old, new, replace_all):
    if old == '':
        return None
    if old not in text:
        return None
    return text.replace(old, new) if replace_all else text.replace(old, new, 1)


def committed_texts(path):
    folder, name = os.path.split(os.path.realpath(path))
    refs = ('HEAD', 'origin/HEAD', 'origin/main', 'origin/master')
    asked = ''.join('%s:./%s\n' % (ref, name) for ref in refs)
    out = subprocess.run(['git', 'cat-file', '--batch'], cwd=folder, input=asked.encode('utf-8'), timeout=2,
                         env=dict(os.environ, GIT_NO_LAZY_FETCH='1'), capture_output=True).stdout
    found = {}
    pos = 0
    for ref in refs:
        end = out.index(b'\n', pos)
        head = out[pos:end].split(b' ')
        pos = end + 1
        if len(head) == 3 and head[1] == b'blob' and head[2].isdigit():
            size = int(head[2])
            found[ref] = out[pos:pos + size].decode('utf-8', 'replace')
            pos += size + 1
    default = next((found[ref] for ref in refs[1:] if ref in found), None)
    return [text for text in (found.get('HEAD'), default) if text is not None]


def comment_bodies(text, lang):
    return [(ln, b) for c in lex(text, lang) for ln, b in body_lines(c) if b]


def drop_restored(violations, path, new):
    lang = file_lang(change_from_texts(path, '', new))
    here = comment_bodies(new, lang)
    on_line = {}
    for ln, b in here:
        on_line.setdefault(ln, []).append(b)
    count = Counter(b for _, b in here)
    committed = [Counter(b for _, b in comment_bodies(text, lang)) for text in committed_texts(path)]

    def restored(n):
        bodies = on_line.get(n - 1)
        return bool(bodies) and any(all(count[b] <= base[b] for b in bodies) for base in committed)

    kept = []
    for v in violations:
        lines = [n for n in v['lines'] if not restored(n)]
        if lines:
            kept.append(dict(v, line=lines[0], lines=lines, text=new.split('\n')[lines[0] - 1].strip()[:200]))
    return kept


def cmd_hook(args):
    try:
        data = json.load(sys.stdin)
        tool = data.get('tool_name', '')
        ti = data.get('tool_input') or {}
        path = ti.get('file_path') or ''
        if not should_check(path):
            return 0
        old = ''
        if os.path.isfile(path):
            with open(path, encoding='utf-8', errors='replace') as f:
                old = f.read()
        if tool == 'Write':
            new = ti.get('content') or ''
        elif tool == 'Edit':
            new = apply_edit(old, ti.get('old_string') or '', ti.get('new_string') or '', bool(ti.get('replace_all')))
        elif tool == 'MultiEdit':
            new = old
            for e in ti.get('edits') or []:
                new = apply_edit(new, e.get('old_string') or '', e.get('new_string') or '', bool(e.get('replace_all')))
                if new is None:
                    break
        else:
            return 0
        if new is None:
            return 0
        rel = path
        v = check_changes([change_from_texts(rel, old, new)])
    except Exception:
        return 0
    if not v:
        return 0
    try:
        v = drop_restored(v, path, new)
    except Exception:
        pass
    if not v:
        return 0
    sys.stderr.write('[no-new-comments] 새 주석을 쓰지 않습니다. 이 편집은 막았습니다.\n')
    for x in v[:10]:
        sys.stderr.write('  %s:%d: %s: %s\n' % (os.path.basename(x['path']), x['line'], REASONS[x['reason']], x['text']))
    sys.stderr.write(MESSAGE + '\n')
    return 2


def main(argv):
    if not argv:
        sys.stderr.write('usage: no_new_comments.py diff [FILE] | git BASE HEAD | ci | hook\n')
        return 2
    cmd, args = argv[0], argv[1:]
    table = {'diff': cmd_diff, 'git': cmd_git, 'ci': cmd_ci, 'hook': cmd_hook}
    if cmd not in table:
        sys.stderr.write('unknown command: %s\n' % cmd)
        return 2
    return table[cmd](args)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
