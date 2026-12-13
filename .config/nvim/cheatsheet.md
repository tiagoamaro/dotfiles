# Find (telescope)
  ,f            find files by name
  ,g            grep the project (Ctrl-Space: fuzzy-filter the results)
  ,b            open buffers
  :Telescope keymaps    search every mapping
  In a picker:  Ctrl-N/P move · Enter open · Ctrl-V vsplit
                Ctrl-X split · Ctrl-T tab · Ctrl-Q quickfix · Ctrl-C close

# File tree (nvim-tree)
  ,e            toggle the tree
  Enter / o     open · Ctrl-V vsplit · Ctrl-X split · Ctrl-T tab
  a / d / r     create / delete / rename
  c / x / p     copy / cut / paste
  H / I         show dotfiles / gitignored files
  - / R         up a directory / refresh
  g? / q        tree help / close

# Tabs
  gt / gT       next / previous tab
  3gt           tab 3
  :tabnew       new tab · :tabclose close tab · :tabonly keep this one

# Windows
  Ctrl-H/J/K/L  move to the left/down/up/right window
  :sp / :vs     split below / beside
  Ctrl-W c      close window · Ctrl-W o close the others
  Ctrl-W =      equal sizes

# Code (LSP)
  gh            docs for the symbol (gh again: into the popup)
  Ctrl-] / Ctrl-T    go to definition / back
  grr / gri     references / implementations
  grn / gra     rename / code action
  gO            symbols in this file
  ]d / [d       next / previous diagnostic · Ctrl-W d show it
  Ctrl-S        signature help (insert mode)

# Editing (.vimrc)
  Shift-K / Shift-J    move line up / down
  Tab / Shift-Tab      indent selection (visual mode)
  F7            reindent the file
  ,h            clear search highlight

# Files and quitting
  :w · :q · :wq · :qa     save · close · save and close · quit all
  :e path       open a file

# Terminal
  :split | terminal     terminal below · i to type
  Ctrl-\ Ctrl-N         back to normal mode

# Plugins
  :packupdate   update (review, then :w)

  q / Esc / ,?  close this sheet
