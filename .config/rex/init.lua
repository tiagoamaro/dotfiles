-- Same list as the Claude Code dev-ports mod: ~/.claude/dev-ports.sh prints
-- one "<group> <port> <kind>" line per listener, "mailpit 0 off" when it's down.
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
    for group, port, kind in r.stdout:gmatch("(%S+)%s+(%d+)%s+(%S+)") do
      if kind == "off" then
        items[#items + 1] = { id = group .. ":off", title = group, detail = "off", icon = "server" }
      else
        items[#items + 1] = {
          id = "http://localhost:" .. port, title = group,
          subtitle = kind, detail = ":" .. port, icon = "globe",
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

rex.bind("alt+cmd+p", "dev_ports")
