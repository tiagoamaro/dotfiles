-- Same list as the Claude Code dev-ports mod: ~/.claude/dev-ports.sh prints
-- one "<group> <port> <kind> [<tunnel url>]" line per listener, "mailpit 0 off"
-- when it's down.
-- /bin/bash because the Rex server's PATH has no Homebrew bash.
local DEV_PORTS = { "/bin/bash", os.getenv("HOME") .. "/.claude/dev-ports.sh" }
local DEV_PORTS_TIMEOUT_S = 5

rex.action{
  name     = "dev_ports",
  title    = "Dev Ports…",
  category = "Ports",
  keywords = "ports port server dev localhost listen mailpit",
  args     = { list = "boolean?" },
  run      = function(ctx, args)
    local r, err = rex.exec(DEV_PORTS, { timeout = DEV_PORTS_TIMEOUT_S })
    if r == nil then error(err, 0) end
    if not r.ok then error(r.stderr, 0) end

    local items = {}
    for line in r.stdout:gmatch("[^\n]+") do
      local group, port, kind, tunnel = line:match("^(%S+)%s+(%d+)%s+(%S+)%s*(%S*)$")
      if kind == "off" then
        items[#items + 1] = { id = group .. ":off", title = group, detail = "off", icon = "server" }
      elseif group then
        items[#items + 1] = {
          id = "http://localhost:" .. port, title = group,
          subtitle = tunnel ~= "" and (kind .. " · " .. tunnel) or kind,
          detail = ":" .. port, icon = "globe",
        }
      end
    end
    -- `rex do dev_ports list=true` prints the items without a prompt.
    if args.list then return items end

    local url = rex.ui.pick{ title = "Dev ports", placeholder = "Filter ports", items = items }
    if url == nil or not url:match("^http") then return end
    rex.client.queue("client.url.open", { url = url })
  end,
}

local PANE_LABEL = "Dev ports"
-- Share kept by the pane above the split, so the list gets the bottom 30%.
local SPLIT_RATIO = 0.7
-- Same 10 s refresh as the Claude Code mod; the list is built before `clear`
-- so the pane never flashes empty. Columns fit their content and a tunnel's
-- URL gets its own line, so the table fits a ~50-column pane on a phone.
local PANE_LOOP = [=[
while :; do
  out=$(/bin/bash "$1" | awk '
    # Rows grouped and colored per workbench (per group outside one), so each
    # slot reads as a block. Cyan is left for tunnel URLs, dim for servers that are off.
    BEGIN { w1 = 5; w2 = 4; n = split("32 33 34 35 91 92 93 94 95", pal) }
    { g[NR] = $1; k[NR] = $3; l[NR] = ($3 == "off" ? "" : "http://localhost:" $2); t[NR] = $4
      s[NR] = match($1, /workbench-[0-9]+$/) ? substr($1, RSTART) : $1
      if (!(s[NR] in c)) { order[++slots] = s[NR]; c[s[NR]] = pal[((slots - 1) % n) + 1] }
      if (length($1) > w1) w1 = length($1); if (length($3) > w2) w2 = length($3) }
    END {
      if (!NR) exit
      f = "%-" w1 "s  %-" w2 "s  %s"
      printf "\033[1m" f "\033[0m\n", "GROUP", "KIND", "LOCAL"
      for (j = 1; j <= slots; j++) for (i = 1; i <= NR; i++) {
        if (s[i] != order[j]) continue
        printf "\033[" (k[i] == "off" ? 2 : c[s[i]]) "m" f "\033[0m\n", g[i], k[i], l[i]
        if (t[i] != "") printf "\033[36m%s\033[0m\n", t[i]
      }
    }')
  clear
  printf '%s\n' "${out:-No dev servers}"
  sleep 10
done
]=]

local function find_pane()
  local view, err = rex.session.view{}
  if view == nil then error(err, 0) end
  for _, w in ipairs(view.windows or {}) do
    for _, layer in ipairs(w.layers or {}) do
      for _, b in ipairs(layer.blocks or {}) do
        if b.label == PANE_LABEL then return b.block_id end
      end
    end
  end
end

-- A split rather than a floating pane, since RexPocket on Android doesn't show
-- floating panes.
rex.action{
  name     = "dev_ports_pane",
  title    = "Toggle Dev Ports Pane",
  category = "Ports",
  keywords = "ports port server dev localhost listen mailpit pane",
  run      = function(ctx, args)
    local _, err
    local open_id = find_pane()
    if open_id then
      _, err = rex.call("block.close", { session_id = ctx.session_id, block_id = open_id })
    else
      _, err = rex.session.new_split{
        anchor_id = ctx.block_id, direction = "vertical", side = "after",
        ratio = SPLIT_RATIO, focus = false,
        layout = rex.layout.block{
          flavor  = "com.superlogical.terminal.shell",
          label   = PANE_LABEL,
          options = { shell = "none", command = { "/bin/bash", "-c", PANE_LOOP, "dev-ports", DEV_PORTS[2] } },
        },
      }
    end
    if err ~= nil then error(err, 0) end
  end,
}

-- Rex sees keys before the pane, so ctrl+q never reaches zsh (push-line), the
-- only program here that uses it. Rex and Claude Code don't bind it.
rex.bind("ctrl+q", "dev_ports_pane")

local REPORT_TOP_RATIO = 0.35

local function report_in_window(anchor, label)
  local view, err = rex.session.view{}
  if not view then error(err, 0) end
  for _, window in ipairs(view.windows or {}) do
    local current, report
    for _, layer in ipairs(window.layers or {}) do
      for _, block in ipairs(layer.blocks or {}) do
        if block.block_id == anchor then current = true end
        if block.label == label then report = block.block_id end
      end
    end
    if current then return report end
  end
end

local function toggle_report(label, command)
  return function(ctx)
    local open_id = report_in_window(ctx.block_id, label)
    local _, err
    if open_id then
      _, err = rex.call("block.close", { session_id = ctx.session_id, block_id = open_id })
    else
      local argv = type(command) == "function" and command(ctx.block_id) or command
      _, err = rex.session.new_split{
        anchor_id = ctx.block_id, direction = "vertical", side = "after",
        ratio = REPORT_TOP_RATIO, focus = true,
        layout = rex.layout.block{
          flavor = "com.superlogical.terminal.shell",
          label = label,
          options = { shell = "none", command = argv },
        },
      }
    end
    if err then error(err, 0) end
  end
end

rex.action{
  name = "review_queue_toggle",
  title = "Toggle Saved Review Queue",
  category = "Reviews",
  keywords = "linear review queue saved previous results",
  run = toggle_report("Review Queue", function(anchor)
    return {
      "/opt/homebrew/bin/python3", "-B", "/Users/tiago.amaro/.codex/skills/review-linear/review_queue.py",
      "--view", anchor,
    }
  end),
}

rex.action{
  name = "slot_board_toggle",
  title = "Toggle Slot Board",
  category = "Development",
  keywords = "tc slots workbenches board",
  run = toggle_report("Slot Board", {
    "/opt/homebrew/bin/python3", "-B", "/Users/tiago.amaro/.codex/skills/slot-board/slot_board.py", "--view",
  }),
}

rex.bind("ctrl+shift+j", "review_queue_toggle")
rex.bind("ctrl+shift+b", "slot_board_toggle")
