local M = {}

local state = {
  session = nil,
  pending = nil,
  buf = nil,
  win = nil,
  hermes = nil,
  listeners = false,
}

local function log(line)
  local buf = M._ensure_buffer()
  if not buf then
    return
  end
  local lines = vim.split(tostring(line), "\n", { plain = true })
  vim.api.nvim_buf_set_lines(buf, -1, -1, false, lines)
  if state.win and vim.api.nvim_win_is_valid(state.win) then
    local last = vim.api.nvim_buf_line_count(buf)
    vim.api.nvim_win_set_cursor(state.win, { last, 0 })
  end
end

function M._ensure_buffer()
  if state.buf and vim.api.nvim_buf_is_valid(state.buf) then
    return state.buf
  end
  local ok, buf = pcall(vim.api.nvim_create_buf, false, true)
  if not ok then
    return nil
  end
  state.buf = buf
  pcall(vim.api.nvim_buf_set_name, buf, "core://chat")
  pcall(function()
    vim.bo[buf].buftype = "nofile"
    vim.bo[buf].swapfile = false
  end)
  return buf
end

function M.open()
  local buf = M._ensure_buffer()
  if state.win and vim.api.nvim_win_is_valid(state.win) then
    vim.api.nvim_set_current_win(state.win)
    return
  end
  state.win = vim.api.nvim_open_win(buf, true, {
    split = "below",
    height = math.max(10, math.floor(vim.o.lines / 4)),
  })
end

local HERMES_EVENTS = {
  AgentImageMessage = true,
  AgentImageThought = true,
  AgentList = true,
  AgentResourceLinkMessage = true,
  AgentResourceLinkThought = true,
  AgentResourceMessage = true,
  AgentResourceThought = true,
  AgentTextMessage = true,
  AgentTextThought = true,
  Authenticated = true,
  AvailableCommands = true,
  CompactionSummaryChunk = true,
  CompactionUpdate = true,
  ConfigOptions = true,
  ConfigurationOption = true,
  ConfigurationUpdated = true,
  ConnectionInitialized = true,
  ElicitationComplete = true,
  FormElicitation = true,
  LoggedOut = true,
  ModeCurrent = true,
  ModelConfigurations = true,
  ModelConfigurationUpdated = true,
  Models = true,
  Modes = true,
  ModeUpdated = true,
  Notice = true,
  PermissionRequest = true,
  Plan = true,
  Progress = true,
  Prompted = true,
  ReadTextFile = true,
  RequestCancelled = true,
  SessionClosed = true,
  SessionCreated = true,
  SessionDeleted = true,
  SessionForked = true,
  SessionLoaded = true,
  SessionModelUpdated = true,
  SessionResumed = true,
  SessionsListed = true,
  SessionUpdate = true,
  TerminalAuthentication = true,
  TerminalCreate = true,
  TerminalExit = true,
  TerminalKill = true,
  TerminalOutput = true,
  TerminalRelease = true,
  ThoughtLevels = true,
  ThoughtLevelUpdated = true,
  ToolCall = true,
  ToolCallUpdate = true,
  UrlElicitation = true,
  UsageUpdate = true,
  UserImageMessage = true,
  UserResourceLinkMessage = true,
  UserResourceMessage = true,
  UserTextMessage = true,
  WriteTextFile = true,
}

local function compact(value)
  local text = vim.inspect(value):gsub("%s+", " ")
  if #text > 200 then
    return text:sub(1, 200) .. "…"
  end
  return text
end

local function handle_event(args)
  local hermes = state.hermes
  if args.match == "PermissionRequest" then
    local data = args.data or {}
    local options = data.options or {}
    vim.ui.select(options, {
      prompt = "CORE permission request",
      format_item = function(option)
        return option.name or option.id or tostring(option)
      end,
    }, function(choice)
      if choice and choice.id and data.requestId then
        pcall(hermes.respond, data.requestId, choice.id)
        log("[core] responded: " .. tostring(choice.id))
      elseif data.requestId then
        pcall(hermes.cancel, data.requestId)
        log("[core] permission request cancelled")
      end
    end)
    return
  end

  if args.match == "SessionCreated" then
    local data = args.data or {}
    state.session = data.sessionId
    log("[core] session ready: " .. tostring(state.session))
    if state.pending then
      hermes.prompt(state.session, {
        type = hermes.ContentType.text,
        text = state.pending,
      })
      state.pending = nil
    end
    return
  end

  if not HERMES_EVENTS[args.match] then
    return
  end
  log("[" .. tostring(args.match) .. "] " .. compact(args.data))
end

local function register_listeners()
  if state.listeners or not state.hermes then
    return false
  end
  local ok = pcall(vim.api.nvim_get_autocmds, { group = "hermes" })
  if not ok then
    return false
  end
  for event in pairs(HERMES_EVENTS) do
    vim.api.nvim_create_autocmd("User", {
      group = "hermes",
      pattern = event,
      callback = handle_event,
    })
  end
  state.listeners = true
  log("[core] listening for hermes events")
  return true
end

function M.setup(opts)
  opts = opts or {}
  local root = opts.root
    or vim.env.WORLDAI_ROOT
    or vim.fn.expand("~/WORLDai")
  local ok, hermes = pcall(require, "hermes")
  if not ok then
    vim.notify(
      "[worldai-core] hermes.nvim is not installed or not synced "
        .. "(run :Lazy sync)",
      vim.log.levels.ERROR
    )
    return
  end
  state.hermes = hermes

  local setup_ok, setup_err = pcall(hermes.setup, {
    agents = {
      core = {
        command = "python3",
        args = {
          root .. "/core-acp/src/acp_agent.py",
          "--root",
          root,
        },
        description = "CORE (WORLDai) governed agent",
      },
    },
  })
  if not setup_ok then
    vim.notify(
      "[worldai-core] hermes.setup failed: " .. tostring(setup_err),
      vim.log.levels.ERROR
    )
  end

  local timer = vim.uv.new_timer()
  local tries = 0
  timer:start(0, 200, vim.schedule_wrap(function()
    if state.listeners or tries > 150 then
      timer:stop()
      return
    end
    tries = tries + 1
    if register_listeners() then
      timer:stop()
    end
  end))

  vim.api.nvim_create_user_command("CoreConnect", function()
    hermes.connect("core")
    log("[core] connecting…")
  end, {})

  vim.api.nvim_create_user_command("CorePrompt", function(ctx)
    local text = ctx.args
    if not text or text == "" then
      vim.notify("usage: :CorePrompt <message>", vim.log.levels.WARN)
      return
    end
    M.open()
    if state.session then
      hermes.prompt(state.session, {
        type = hermes.ContentType.text,
        text = text,
      })
    else
      state.pending = text
      hermes.create_session()
      log("[core] creating session…")
    end
  end, { nargs = "+" })

  vim.api.nvim_create_user_command("CoreOpen", function()
    M.open()
  end, {})

  if opts.auto_connect then
    vim.schedule(function()
      hermes.connect("core")
      log("[core] connecting…")
    end)
  end
end

return M
