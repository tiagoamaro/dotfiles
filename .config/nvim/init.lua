-- Shared with Vim: the repo's .vimrc, found next to this file even through the symlink.
local vimrc = vim.fn.fnamemodify(vim.fn.resolve(debug.getinfo(1, "S").source:sub(2)), ":h:h:h") .. "/.vimrc"
if vim.fn.filereadable(vimrc) == 1 then
  vim.cmd.source(vimrc)
end

-- :find searches the whole project, fuzzy matched, via rg (respects .gitignore).
vim.opt.wildoptions:append("fuzzy")
vim.opt.wildmode = "longest:full,full"

function _G.RgFind(arg)
  local files = vim.fn.systemlist("rg --files --hidden --glob '!.git'")
  if arg == "" then
    return files
  end
  return vim.fn.matchfuzzy(files, arg)
end
vim.o.findfunc = "v:lua.RgFind"

-- Ruby LSP needs the Gemfile dir as root: start nvim in tc/rails, not the parent.
vim.lsp.config("ruby_lsp", {
  cmd = { "ruby-lsp" },
  filetypes = { "ruby", "eruby" },
  root_markers = { "Gemfile", ".git" },
})
vim.lsp.config("herb", {
  cmd = { "herb-language-server", "--stdio" },
  filetypes = { "eruby" },
  root_markers = { "Gemfile", ".git" },
})
vim.lsp.enable({ "ruby_lsp", "herb" })

vim.api.nvim_create_autocmd("LspAttach", {
  callback = function(ev)
    vim.lsp.completion.enable(true, ev.data.client_id, ev.buf, { autotrigger = true })
  end,
})
