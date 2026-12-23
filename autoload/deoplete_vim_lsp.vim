function! deoplete_vim_lsp#log(...) abort
    if !empty(g:deoplete#sources#vim_lsp#log)
        call writefile([strftime('%c') . ':' . json_encode(a:000)], g:deoplete#sources#vim_lsp#log, 'a')
    endif
endfunction

let s:seq = 0

function! deoplete_vim_lsp#request(server_name, complete_position) abort
    let s:seq += 1
    let g:deoplete#source#vim_lsp#_items = []
    let g:deoplete#source#vim_lsp#_incomplete = 0
    let g:deoplete#source#vim_lsp#_done = 0
    let l:ctx = {
        \ 'seq': s:seq,
        \ 'bufnr': bufnr('%'),
        \ 'position': lsp#get_position(),
        \ 'complete_position': a:complete_position,
        \ 'input': strpart(getline('.'), 0, col('.') - 1),
        \ }
    call lsp#send_request(a:server_name, {
        \ 'method': 'textDocument/completion',
        \ 'params': {
        \   'textDocument': lsp#get_text_document_identifier(),
        \   'position': l:ctx.position,
        \ },
        \ 'on_notification': function('s:handle_completion', [lsp#get_server_info(a:server_name), l:ctx]),
        \ })
endfunction

function! s:finish(items, incomplete) abort
    let s:seq += 1
    let g:deoplete#source#vim_lsp#_items = a:items
    let g:deoplete#source#vim_lsp#_incomplete = a:incomplete
    let g:deoplete#source#vim_lsp#_done = 1
    if index(['i', 'ic', 'ix'], mode()) >= 0
        call deoplete#auto_complete()
    endif
endfunction

function! s:handle_completion(server, ctx, data) abort
    if a:ctx.seq != s:seq
        return
    endif
    try
        let l:res = type(a:data) == type({}) && type(get(a:data, 'response')) == type({}) ? a:data.response : {}
        let l:input = strpart(getline('.'), 0, col('.') - 1)
        if !has_key(l:res, 'result') || a:ctx.bufnr != bufnr('%') || a:ctx.position.line + 1 != line('.')
            \ || stridx(l:input, a:ctx.input) != 0 || strpart(l:input, strlen(a:ctx.input)) !~# '^\k*$'
            if lsp#client#is_error(l:res)
                call deoplete_vim_lsp#log('completion error', l:res)
            endif
            call s:finish([], 1)
            return
        endif
        let l:comp = lsp#omni#get_vim_completion_items({'server': a:server, 'position': a:ctx.position, 'response': l:res})
        let l:offset = a:ctx.complete_position - (l:comp.startcol - 1)
        if l:offset > 0
            let l:prefix = strpart(a:ctx.input, l:comp.startcol - 1, l:offset)
            for l:item in l:comp.items
                if stridx(l:item.word, l:prefix) == 0
                    let l:item.word = strpart(l:item.word, l:offset)
                endif
            endfor
        endif
        call s:finish(l:comp.items, l:comp.incomplete)
    catch
        call s:finish([], 1)
        call deoplete_vim_lsp#log('handle error', v:exception, v:throwpoint)
    endtry
endfunction
