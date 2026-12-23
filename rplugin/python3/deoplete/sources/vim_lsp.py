import re
import time

from deoplete.source.base import Base


class Source(Base):
    def __init__(self, vim):
        super().__init__(vim)

        self.name = 'lsp'
        self.mark = '[lsp]'
        self.rank = 500
        self.is_volatile = True
        self.events = ['BufEnter']

        self.reset()

    def reset(self):
        self.server_names = None
        self.server_capabilities = {}
        self.requested_server = None
        self.requested_context = None
        self.result = None

    def on_event(self, context):
        if context['event'] == 'BufEnter':
            self.reset()

    def get_input_pattern(self, filetype):
        if (self.input_pattern or filetype in self.input_patterns
                or '_' in self.input_patterns):
            return super().get_input_pattern(filetype)

        triggers = [c for s in self.running_servers()
                    for c in self.trigger_characters(s)]
        if not triggers:
            return ''
        return '(?:' + '|'.join(re.escape(c) for c in triggers) + ')$'

    def running_servers(self):
        if self.server_names is None:
            self.server_names = self.vim.call('lsp#get_allowed_servers')

        running = []
        for name in self.server_names:
            if name not in self.server_capabilities:
                if self.vim.call('lsp#get_server_status', name) != 'running':
                    continue
                self.server_capabilities[name] = (
                    self.vim.call('lsp#get_server_capabilities', name) or {})
            running.append(name)
        return running

    def trigger_characters(self, server_name):
        provider = self.server_capabilities[server_name].get('completionProvider')
        if isinstance(provider, dict):
            return provider.get('triggerCharacters') or []
        return []

    def gather_candidates(self, context):
        for server_name in self.running_servers():
            provider = self.server_capabilities[server_name].get('completionProvider')
            if provider is False or provider is None:
                continue
            if self.vim.call('deoplete#custom#_get_option', 'auto_complete'):
                return self.async_completion(server_name, context)
            return self.sync_completion(server_name, context)
        return []

    def sync_completion(self, server_name, context):
        self.request_lsp_completion(server_name, context)
        for _ in range(10):
            if self.vim.vars['deoplete#source#vim_lsp#_done']:
                context['is_async'] = False
                return self.vim.vars['deoplete#source#vim_lsp#_items']
            time.sleep(0.01)
        return []

    def async_completion(self, server_name, context):
        if server_name != self.requested_server or not self.match_context(context):
            self.request_lsp_completion(server_name, context)
            return []

        now_input = context['input']
        prev_input = self.requested_context['input']
        if now_input != prev_input and now_input[-1:] in self.trigger_characters(server_name):
            self.request_lsp_completion(server_name, context)
            return []

        if self.result is None:
            if not self.vim.vars['deoplete#source#vim_lsp#_done']:
                return []
            self.result = (
                self.vim.vars['deoplete#source#vim_lsp#_items'],
                bool(self.vim.vars['deoplete#source#vim_lsp#_incomplete']),
            )

        items, incomplete = self.result
        if incomplete and now_input != prev_input:
            self.request_lsp_completion(server_name, context)
            return []
        return items

    def request_lsp_completion(self, server_name, context):
        self.requested_server = server_name
        self.requested_context = context
        self.result = None
        self.vim.call('deoplete_vim_lsp#request', server_name, context['complete_position'])

    def match_context(self, context):
        before = self.requested_context
        return bool(
            before
            and context['bufnr'] == before['bufnr']
            and context['position'][1] == before['position'][1]
            and context['complete_position'] == before['complete_position']
            and context['input'].startswith(before['input'])
        )
