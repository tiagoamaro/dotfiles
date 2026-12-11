-- nvim-tree replaces netrw, which must be off before any plugin loads.
vim.g.loaded_netrw = 1
vim.g.loaded_netrwPlugin = 1

-- The dotfiles repo, found through the ~/.config/nvim/init.lua symlink.
local nvim_dir = vim.fn.fnamemodify(vim.fn.resolve(debug.getinfo(1, "S").source:sub(2)), ":h")
local dotfiles = vim.fn.fnamemodify(nvim_dir, ":h:h")

-- Shared with Vim.
local vimrc = dotfiles .. "/.vimrc"
if vim.fn.filereadable(vimrc) == 1 then
  vim.cmd.source(vimrc)
end

-- Plugins: the lockfile lives in the repo so every machine gets the same revisions.
vim.o.packlockfile = nvim_dir .. "/nvim-pack-lock.json"
vim.pack.add({
  "https://github.com/nvim-lua/plenary.nvim",
  "https://github.com/nvim-telescope/telescope.nvim",
  "https://github.com/nvim-tree/nvim-tree.lua",
  "https://github.com/Shatur/neovim-ayu",
})

-- Same theme as Zed; "ayu" picks dark or light from the detected terminal background.
vim.cmd.colorscheme("ayu")

local telescope = require("telescope.builtin")
require("telescope").setup({})
vim.keymap.set("n", "<leader>f", telescope.find_files, { desc = "Find files" })
vim.keymap.set("n", "<leader>g", telescope.live_grep, { desc = "Grep project" })
vim.keymap.set("n", "<leader>b", telescope.buffers, { desc = "Find buffers" })
-- Plain glyphs, so no Nerd Font is needed.
require("nvim-tree").setup({
  renderer = {
    icons = {
      show = { file = false, folder = false },
      glyphs = { folder = { arrow_closed = "▸", arrow_open = "▾" } },
    },
  },
  update_focused_file = { enable = true },
})
vim.keymap.set("n", "<leader>e", "<cmd>NvimTreeToggle<CR>", { desc = "Toggle file tree" })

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
    -- K stays "move line up" from .vimrc, so docs live on gh.
    vim.keymap.set("n", "gh", vim.lsp.buf.hover, { buffer = ev.buf, desc = "LSP docs" })
  end,
})
