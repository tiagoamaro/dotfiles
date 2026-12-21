ZSH=$HOME/.oh-my-zsh
ZSH_THEME="bira"
COMPLETION_WAITING_DOTS="true"
plugins=(zsh-autosuggestions zsh-syntax-highlighting)

# Keeps pasted URLs fast and unescaped with zsh-autosuggestions active.
pasteinit() {
  OLD_SELF_INSERT=${${(s.:.)widgets[self-insert]}[2,3]}
  zle -N self-insert url-quote-magic
}
pastefinish() {
  zle -N self-insert $OLD_SELF_INSERT
}
zstyle :bracketed-paste-magic paste-init pasteinit
zstyle :bracketed-paste-magic paste-finish pastefinish

source $ZSH/oh-my-zsh.sh

HISTSIZE=50000
SAVEHIST=50000
setopt HIST_IGNORE_ALL_DUPS HIST_IGNORE_SPACE

alias be='bundle exec'
alias brew-update='brew update && brew upgrade --no-ask && brew cleanup --prune=all'
_parallel_updates() {
  emulate -L zsh
  unsetopt monitor bgnice
  local -a pids labels=(Codex Claude mise) colors=(magenta yellow green)
  local -i i rc result=0

  print -P "%BRunning Codex, Claude and mise in the background. Their output follows below.%b"
  command codex update </dev/null >| "$1" 2>&1 &
  pids+=($!)
  command claude update </dev/null >| "$2" 2>&1 &
  pids+=($!)
  command mise self-update --yes </dev/null >| "$3" 2>&1 &
  pids+=($!)

  print -P "%B%F{cyan}━━━ Homebrew · Update ━━━━━━━━━━━━━━━━━%f%b" &&
  brew update &&
  print -P "\n%B%F{blue}━━━ Homebrew · Upgrade ━━━━━━━━━━━━━━━━%f%b" &&
  brew upgrade --no-ask &&
  print -P "\n%B%F{green}━━━ Homebrew · Cleanup ━━━━━━━━━━━━━━━━%f%b" &&
  brew cleanup --prune=all
  result=$?
  if (( result )); then
    print -P "%F{red}Homebrew failed (exit $result). Skipping GitHub CLI extensions.%f"
  else
    print -P "\n%B%F{cyan}━━━ GitHub CLI extensions ━━━━━━━━━━━━━%f%b"
    command gh extension upgrade --all
    result=$?
    (( result )) && print -P "%F{red}GitHub CLI extensions failed (exit $result)%f"
  fi

  for (( i = 1; i <= ${#pids}; i++ )); do
    print -P "\n%B%F{$colors[i]}━━━ $labels[i] ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%f%b"
    wait "$pids[i]"
    rc=$?
    cat "$argv[i]"
    if (( rc )); then
      print -P "%F{red}$labels[i] failed (exit $rc)%f"
      (( result )) || result=$rc
    fi
  done
  return $result
}

# Zsh removes the temporary logs before Oh My Zsh can restart the shell.
alias update-everything='
  _parallel_updates =(true) =(true) =(true) &&
  print -P "\n%B%F{cyan}━━━ Oh My Zsh ━━━━━━━━━━━━━━━━━━━━━━━━━%f%b" &&
  omz update'
alias docker-remove-stopped-containers='docker rm $(docker ps -aq --no-trunc -f status=exited)'
alias docker-remove-created-containers='docker rm $(docker ps -aq --no-trunc -f status=created)'
alias docker-remove-untagged-images='docker rmi $(docker images --quiet --filter "dangling=true")'
alias gall='gitk --all'
git-delete-merged-on-main() {
  local branches=$(git branch --merged | grep -v "^\s*\*\|\s*main$\|\s*master$")
  if [ -n "$branches" ]; then
    echo "$branches" | xargs git branch -d
  else
    echo "No merged branches to delete"
  fi
}
git-fetch-main() {
  local current_branch=$(git symbolic-ref --short HEAD 2>/dev/null)
  if [ -z "$current_branch" ]; then
    echo "Not on a branch (detached HEAD?). Aborting."
    return 1
  fi
  local stash_output=$(git stash --include-untracked)
  local stashed=false
  [[ "$stash_output" != "No local changes to save" ]] && stashed=true
  git checkout main
  git fetch
  git reset --hard origin/main
  git checkout "$current_branch"
  $stashed && git stash pop
}
git-copy-branch-name() {
  local branch=$(git symbolic-ref --short HEAD 2>/dev/null)
  if [ -z "$branch" ]; then
    echo "Not on a branch (detached HEAD?). Aborting."
    return 1
  fi
  echo -n "$branch" | pbcopy
  echo "Copied: $branch"
}
alias gitlog="git log --graph --pretty=format:'%Cred%h%Creset -%C(yellow)%d%Creset %s %Cgreen(%cr) %C(bold blue)<%aN>%Creset'"
alias l='ls'
alias ll='ls -lash'
alias npm-cleanup='npm dedupe && npm prune && npm install'
alias mine='/Applications/RubyMine.app/Contents/MacOS/rubymine'
# One root per tc app so each language server finds its own Gemfile/tsconfig.
# Main checkouts only: workbench worktrees would duplicate every file in search.
zed-conversation() {
  (
    cd ~/Downloads/Railsapps/conversation || return
    local -a apps=(rails analytics frontend shared-libraries promos-client router sharejs)
    local -a repos=(tc-donations tc-data-client tc-share tc-analytics tc-ops docs docker-images
      brand-kit buildkite-agent-metrics-logger carlton gke-cluster-notifier minesweeper
      secret-manager-notifier user-analytics-events-collector)
    zed -n tc/${^apps} $repos
  )
}
# Compares files on disk, so uncommitted and untracked changes on either side count.
git-worktree-open-mine() {
  local top main
  top=$(git rev-parse --show-toplevel) || return 1
  main=$(git worktree list --porcelain | head -1)
  main=${main#worktree }
  [[ $top == $main ]] && { echo "already in the main worktree"; return 1 }
  local -aU files=(
    ${(f)"$(git -C $top diff --name-only "$(git -C $main rev-parse HEAD)")"}
    ${(f)"$(git -C $top ls-files --others --exclude-standard)"}
    ${(f)"$(git -C $main diff --name-only HEAD)"}
  )
  local f open=()
  for f in $files; do
    [[ -f $top/$f ]] || continue
    [[ -f $main/$f ]] && cmp -s $main/$f $top/$f && continue
    open+=($top/$f)
  done
  (( $#open )) || { echo "no changed files vs $main"; return 1 }
  mine $open
}
claude-personal() {
  "$HOME/.claude/scripts/sync-claude-personal.sh" || echo "claude-personal: config sync failed" >&2
  CLAUDE_CONFIG_DIR="$HOME/.claude-personal" command claude --model opus --effort high "$@"
}
codex() {
  if (( $# == 0 )); then
    set -- agents
  fi
  # Leave scripts, management commands and remote servers alone.
  case ${1-} in
    exec|e|review|login|logout|mcp|plugin|app-server|remote-control|app|completion|\
    update|doctor|sandbox|debug|queue|archive|delete|migrate-*|unarchive|exec-server|\
    features|help|-h|--help|-V|--version|--remote*|--cloud)
      command codex "$@"
      return
      ;;
  esac
  # Resolve this file's symlink so both homes use the same footer from dotfiles.
  local footer=${${(%):-%x}:A:h}/.config/codex/statusline.py
  local label=default
  [[ ${CODEX_HOME:-} == "$HOME/.codex-personal" ]] && label=personal
  local -a footer_args=()
  if [[ -t 0 && -t 1 && -r $footer && ${CODEX_STATUSLINE:-1} != 0 ]]; then
    # Per-launch configuration requires the embedded server.
    (( ${@[(Ie)--no-daemon]} )) || footer_args+=(--no-daemon)
    footer_args+=(--enable tui_extensions_statusline
      -c "mcp_servers.codex-footer={command='python3',args=['-B','-u','$footer','$label','${CODEX_HOME:-$HOME/.codex}'],env_vars=['REX_BLOCK','REX_SERVER','CODEX_WPM']}"
      -c 'tui.status_line_provider={server="codex-footer",tool="statusline"}')
  fi
  command codex "${footer_args[@]}" "$@"
}
codex-personal() {
  mkdir -p "$HOME/.codex-personal" || return 1
  CODEX_HOME="$HOME/.codex-personal" codex "$@"
}
unalias opencode-personal 2>/dev/null || true
function opencode-personal {
  local -x CLAUDE_CONFIG_DIR="$HOME/.claude-personal"
  local -x XDG_DATA_HOME="$HOME/.local/share/opencode-personal-data"
  local -x XDG_STATE_HOME="$HOME/.local/state/opencode-personal"
  if [[ "${1:-}" == --pups ]]; then
    shift
    "$HOME/Downloads/Pack-of-Pups/bin/pups-personal" "$@"
  else
    command opencode --standalone "$@"
  fi
}
# Usage: nosleep [minutes], default 60. One root process so the re-enable doesn't need sudo after its cache expires.
nosleep() {
  local minutes="${1:-60}"
  [[ "$minutes" =~ ^[0-9]+$ ]] || { echo "usage: nosleep [minutes]" >&2; return 1; }
  sudo -v || return 1
  # An older timer would re-enable sleep when it ends, cutting this one short.
  sudo pkill -f "^sh -c pmset -a disablesleep 1; sleep"
  sudo nohup sh -c "pmset -a disablesleep 1; sleep $((minutes * 60)); pmset -a disablesleep 0" >/dev/null 2>&1 &!
  echo "Sleep disabled for $minutes min"
}
alias shrug="echo \"\\\`¯\_(ツ)_/¯\\\`\" | pbcopy"
alias ports='rex do dev_ports_pane'  # toggles the Rex dev ports split, same as ctrl+q

export LANGUAGE=en_US.UTF-8
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8
export EDITOR="code --wait"

export PATH="$HOME/.opencode/bin:$HOME/.local/bin:$PATH"

eval "$(direnv hook zsh)"

eval "$(/Users/tiago.amaro/.local/bin/mise activate zsh)"

[[ -n $REX_SESSION && $PWD == $HOME ]] && cd ~/Downloads/Railsapps/conversation
