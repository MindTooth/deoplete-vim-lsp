" Run: LAB=<deps> vim -Nu NONE -i NONE -n -es -S tests/test_bridge.vim < /dev/null
set nocompatible encoding=utf-8
let s:root = fnamemodify(expand('<sfile>'), ':p:h:h')
let &runtimepath = $VIMRUNTIME . (!empty($LAB) ? ',' . $LAB . '/vim-lsp' : '') . ',' . s:root
runtime plugin/lsp.vim
runtime plugin/deoplete_vim_lsp.vim
runtime autoload/deoplete_vim_lsp.vim
call lsp#register_server({'name': 'test', 'cmd': {s->[]}, 'allowlist': ['json'], 'config': {'refresh_pattern': '\("\k*\|\k\+\)$'}})
execute 'source ' . fnameescape(s:root . '/tests/fixtures/autoload/lsp.vim')
let g:test_lsp_requests = []

function! s:start(...) abort
  call deoplete_vim_lsp#request('test', get(a:000, 0, 0))
  return g:test_lsp_requests[-1].on_notification
endfunction

function! s:reply(Callback, result) abort
  call call(a:Callback, [{'response': {'result': a:result}}])
endfunction

function! s:words() abort
  return map(copy(g:deoplete#source#vim_lsp#_result[0]), 'v:val.word')
endfunction

function! s:check(line, edit_start, request_col, keyword_byte, expected, incomplete, ...) abort
  call setline(1, a:line)
  call cursor(1, strlen(a:line))
  let item = {'label': 'matchDepTypes', 'insertTextFormat': 2, 'textEdit': {'range': {'start': {'line': 0, 'character': a:edit_start}, 'end': {'line': 0, 'character': a:request_col}}, 'newText': get(a:000, 0, '"matchDepTypes"')}}
  call s:reply(s:start(a:keyword_byte), {'items': [item], 'isIncomplete': a:incomplete})
  call assert_equal([a:expected], s:words())
  call assert_equal(a:incomplete, g:deoplete#source#vim_lsp#_result[1])
  call assert_equal(item, lsp#omni#get_managed_user_data_from_completed_item(g:deoplete#source#vim_lsp#_result[0][0]).completion_item)
endfunction

" Quoted prefixes, multibyte offsets, and punctuation replacement (#r -> red/rgb).
call s:check('  " ', 2, 3, 3, 'matchDepTypes"', 0)
call s:check('  "m ', 2, 4, 3, 'matchDepTypes"', 0)
call s:check('é "m ', 2, 4, 4, 'matchDepTypes"', 1)
call s:check('  m ', 2, 3, 2, '"matchDepTypes"', 0)
call s:check('#r ', 0, 2, 1, 'rgb', 0, 'rgb(${1:})')
call s:check('#r ', 0, 2, 1, 'red', 0, 'red')

" Mixed replacement starts in one response.
call setline(1, '#r ')
call cursor(1, 3)
call s:reply(s:start(1), {'items': [
      \ {'label': 'red', 'textEdit': {'range': {'start': {'line': 0, 'character': 0}, 'end': {'line': 0, 'character': 2}}, 'newText': 'red'}},
      \ {'label': 'rgb', 'textEdit': {'range': {'start': {'line': 0, 'character': 1}, 'end': {'line': 0, 'character': 2}}, 'newText': 'rgb'}},
      \ ], 'isIncomplete': v:false})
call assert_equal(['red', 'rgb'], s:words())

" Out-of-order replies are ignored.
call setline(1, 'pri ')
call cursor(1, 4)
let s:Old = s:start()
let s:New = s:start()
call s:reply(s:Old, [{'label': 'old'}])
call assert_equal([], g:deoplete#source#vim_lsp#_result)
call s:reply(s:New, [{'label': 'new'}])
call s:reply(s:Old, [{'label': 'old'}])
call assert_equal(['new'], s:words())

" Keyword growth (ASCII and multibyte) keeps the pending reply.
for s:prefix in ['pri', 'pré']
  call setline(1, [s:prefix . ' '])
  call cursor(1, strlen(s:prefix) + 1)
  let s:Cb = s:start()
  call setline(1, [s:prefix . 'nt '])
  call cursor(1, strlen(s:prefix) + 3)
  call s:reply(s:Cb, [{'label': 'print'}])
  call assert_equal(['print'], s:words())
endfor

" Null result is complete/empty; errors log and stay retryable.
call s:reply(s:start(), v:null)
call assert_equal([[], 0], g:deoplete#source#vim_lsp#_result)

let g:deoplete#sources#vim_lsp#log = tempname()
call call(s:start(), [{'response': {'error': {'code': -32603, 'message': 'boom'}}}])
call assert_equal([[], 1], g:deoplete#source#vim_lsp#_result)
call assert_match('completion error.*boom', join(readfile(g:deoplete#sources#vim_lsp#log)))
call delete(g:deoplete#sources#vim_lsp#log)
let g:deoplete#sources#vim_lsp#log = ''

if !empty(v:errors)
  cquit
endif
qa!
