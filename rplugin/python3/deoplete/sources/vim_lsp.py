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

        self.on_event(None)

    def on_event(self, context):
        self.server_names = None
        self.server_capabilities = {}
        self.requested_context = None
        self.result = None

    def get_input_pattern(self, filetype):
        if (self.input_pattern or filetype in self.input_patterns
                or '_' in self.input_patterns):
            return super().get_input_pattern(filetype)

        _, provider = self.completion_server()
        triggers = isinstance(provider, dict) and provider.get('triggerCharacters')
        return '|'.join(re.escape(c) for c in triggers or [])

    def completion_server(self):
        if not self.server_names:
            self.server_names = self.vim.call('lsp#get_allowed_servers')

        for name in self.server_names:
            if name not in self.server_capabilities:
                # Capabilities can only be obtained when the server is running.
                if self.vim.call('lsp#get_server_status', name) != 'running':
                    continue
                self.server_capabilities[name] = self.vim.call(
                    'lsp#get_server_capabilities', name)
            provider = self.server_capabilities[name].get('completionProvider')
            if provider is not None and provider is not False:
                return name, provider
        return None, None

    def gather_candidates(self, context):
        server_name, _ = self.completion_server()
        if not server_name:
            return []
        if self.vim.call('deoplete#custom#_get_option', 'auto_complete'):
            return self.async_completion(server_name, context)
        return self.sync_completion(server_name, context)

    def sync_completion(self, server_name, context):
        self.request_lsp_completion(server_name, context)
        for _ in range(10):
            result = self.vim.vars['deoplete#source#vim_lsp#_result']
            if result:
                return result[0]
            time.sleep(0.01)
        return []

    def async_completion(self, server_name, context):
        if not self.match_context(context):
            self.request_lsp_completion(server_name, context)
            return []

        self.result = self.result or self.vim.vars['deoplete#source#vim_lsp#_result']
        if not self.result:
            return []

        items, incomplete = self.result
        if incomplete and context['input'] != self.requested_context['input']:
            self.request_lsp_completion(server_name, context)
            return []
        return items

    def request_lsp_completion(self, server_name, context):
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
