"""Run: python3 -m unittest discover -s tests -v"""
import importlib.util
from pathlib import Path
import re
import sys
import types
import unittest

try:
    import deoplete.source.base  # noqa: F401
except ModuleNotFoundError:
    pkg, sub, base = (types.ModuleType(n) for n in ('deoplete', 'deoplete.source', 'deoplete.source.base'))

    class Base:
        def __init__(self, vim):
            self.vim = vim
            self.input_pattern = ''
            self.input_patterns = {}

        def get_input_pattern(self, filetype):
            return self.input_patterns.get(filetype, self.input_patterns.get('_', self.input_pattern))

    base.Base = Base
    sys.modules.update({'deoplete': pkg, 'deoplete.source': sub, 'deoplete.source.base': base})

spec = importlib.util.spec_from_file_location(
    'vim_lsp', Path(__file__).parents[1] / 'rplugin/python3/deoplete/sources/vim_lsp.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SpyVars(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reads = 0

    def __getitem__(self, key):
        self.reads += 1
        return super().__getitem__(key)


class Vim:
    def __init__(self):
        self.vars = SpyVars({'deoplete#sources#vim_lsp#log': ''})
        self.requests = []
        self.calls = []
        self.servers = {'test': 'running'}
        self.triggers = ['"', ':', '[', '.']
        self.auto_complete = True
        self.reply = None

    def call(self, name, *args):
        self.calls.append(name)
        if name == 'lsp#get_allowed_servers':
            return list(self.servers)
        if name == 'lsp#get_server_status':
            return self.servers[args[0]]
        if name == 'lsp#get_server_capabilities':
            return {'completionProvider': {'triggerCharacters': self.triggers}}
        if name == 'deoplete_vim_lsp#request':
            self.requests.append(args)
            self.vars.update({'deoplete#source#vim_lsp#_items': [],
                              'deoplete#source#vim_lsp#_done': False,
                              'deoplete#source#vim_lsp#_incomplete': False})
            if self.reply:
                self.vars.update(self.reply)
        if name == 'deoplete#custom#_get_option':
            return self.auto_complete


def context(text, line=1, bufnr=1, kw=r'\w*$|$'):
    pos = len(text[:re.search(kw, text).start()].encode('utf-8'))
    return {'input': text, 'position': [0, line, len(text.encode('utf-8')) + 1, 0],
            'complete_position': pos, 'bufnr': bufnr, 'event': 'TextChangedI'}


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.vim = Vim()
        self.source = module.Source(self.vim)

    def respond(self, incomplete=False, items=None):
        self.vim.vars['deoplete#source#vim_lsp#_items'] = (
            [{'word': 'matchDepTypes"'}] if items is None else items)
        self.vim.vars['deoplete#source#vim_lsp#_done'] = True
        self.vim.vars['deoplete#source#vim_lsp#_incomplete'] = incomplete

    def test_complete_response_reused_across_prefix_and_hyphen_without_repeat_rpc(self):
        self.source.gather_candidates(context('  "'))
        self.respond()
        self.assertEqual(self.source.gather_candidates(context('  "')), [{'word': 'matchDepTypes"'}])
        reads = self.vim.vars.reads
        for text in ['  "m', '  "ma', '  "match']:
            self.assertEqual(self.source.gather_candidates(context(text)), [{'word': 'matchDepTypes"'}])
        self.assertEqual(self.vim.vars.reads, reads)
        self.assertEqual(self.vim.requests, [('test', 3)])

        self.source.gather_candidates(context('background', kw=r'[-\w]*$|$'))
        self.respond()
        self.assertTrue(self.source.gather_candidates(context('background-c', kw=r'[-\w]*$|$')))
        self.assertEqual(len(self.vim.requests), 2)

    def test_incomplete_and_failed_responses_refresh_on_growth(self):
        self.source.gather_candidates(context('fmt.'))
        self.respond(incomplete=True)
        self.assertTrue(self.source.gather_candidates(context('fmt.')))
        self.assertEqual(self.source.gather_candidates(context('fmt.P')), [])
        self.assertEqual(len(self.vim.requests), 2)

        # Failed response after pending growth retries immediately, not in a loop.
        self.assertEqual(self.source.gather_candidates(context('fmt.Pr')), [])
        self.respond(incomplete=True, items=[])
        self.assertEqual(self.source.gather_candidates(context('fmt.Pr')), [])
        self.assertEqual(len(self.vim.requests), 3)
        self.respond(incomplete=True, items=[])
        self.assertEqual(self.source.gather_candidates(context('fmt.Pr')), [])
        self.assertEqual(len(self.vim.requests), 3)

    def test_invalidation_on_edit_line_buffer_trigger_and_server_change(self):
        self.source.requested_context = context('  "ma')
        for bad in [context('other "match'), context('  "m'), context('  "max;other'),
                    context('  "mb'), context('  "match', line=2), context('  "match', bufnr=2)]:
            self.assertFalse(self.source.match_context(bad), bad)
        self.assertTrue(self.source.match_context(context('  "match')))

        # Negotiated trigger and primary server startup both force fresh requests.
        self.source.gather_candidates(context('fmt'))
        self.respond()
        self.assertEqual(self.source.gather_candidates(context('fmt.')), [])
        self.source.on_event({'event': 'BufEnter'})
        self.vim.requests.clear()
        self.vim.servers = {'primary': 'starting', 'fallback': 'running'}
        self.source.gather_candidates(context('m'))
        self.respond()
        self.vim.servers['primary'] = 'running'
        self.assertEqual(self.source.gather_candidates(context('ma')), [])
        self.assertEqual(self.vim.requests, [('fallback', 0), ('primary', 0)])

    def test_triggers_overrides_null_and_caching(self):
        self.assertRegex('fmt.', self.source.get_input_pattern('go'))
        self.source.get_input_pattern('go')
        self.assertEqual(self.vim.calls.count('lsp#get_allowed_servers'), 1)
        self.assertEqual(self.vim.calls.count('lsp#get_server_capabilities'), 1)

        self.vim.triggers = None
        self.source.on_event({'event': 'BufEnter'})
        self.assertEqual(self.source.get_input_pattern('json'), '')

        # Empty server list in non-LSP buffers stays cached.
        self.vim.servers = {}
        self.source.on_event({'event': 'BufEnter'})
        before = self.vim.calls.count('lsp#get_allowed_servers')
        for _ in range(3):
            self.assertEqual(self.source.get_input_pattern('markdown'), '')
        self.assertEqual(self.vim.calls.count('lsp#get_allowed_servers'), before + 1)

        self.source.input_patterns = {'go': r'\?$'}
        self.assertEqual(self.source.get_input_pattern('go'), r'\?$')
        self.source.input_patterns['_'] = r'!$'
        self.assertEqual(self.source.get_input_pattern('json'), r'!$')

    def test_manual_sync_completion(self):
        self.vim.auto_complete = False
        self.vim.reply = {'deoplete#source#vim_lsp#_done': True,
                          'deoplete#source#vim_lsp#_items': [{'word': 'print'}]}
        ctx = context('pri')
        self.assertEqual(self.source.gather_candidates(ctx), [{'word': 'print'}])
        self.assertFalse(ctx['is_async'])
        self.vim.reply = None
        self.assertEqual(self.source.gather_candidates(context('pri')), [])


if __name__ == '__main__':
    unittest.main()
