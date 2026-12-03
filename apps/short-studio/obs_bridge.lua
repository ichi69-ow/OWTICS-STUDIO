obs = obslua
local dir = script_path() .. "bridge/"
local intervals, segment, record_start = {}, nil, nil
local owned = false
local was_live = false
local function close_interval()
    if segment then
        table.insert(intervals, {segment, os.time()})
        segment = nil
    end
end
local function event(e)
    if e == obs.OBS_FRONTEND_EVENT_STREAMING_STARTED then
        was_live = true
        if not obs.obs_frontend_recording_active() then
            owned = true
            obs.obs_frontend_recording_start()
        end
    elseif e == obs.OBS_FRONTEND_EVENT_RECORDING_STARTED then
        intervals = {}
        record_start = os.time()
        segment = record_start
        was_live = owned or obs.obs_frontend_streaming_active()
    elseif e == obs.OBS_FRONTEND_EVENT_RECORDING_PAUSED then
        close_interval()
    elseif e == obs.OBS_FRONTEND_EVENT_RECORDING_UNPAUSED then
        segment = os.time()
    elseif e == obs.OBS_FRONTEND_EVENT_STREAMING_STOPPED then
        if owned and obs.obs_frontend_recording_active() then obs.obs_frontend_recording_stop() end
        owned = false
    elseif e == obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED then
        close_interval()
        if was_live and record_start then
            local path = obs.obs_frontend_get_last_recording()
            local base = dir .. tostring(record_start) .. "-" .. tostring(os.time())
            local f = io.open(base .. ".tmp", "wb")
            if f and path and path ~= "" then
                f:write(path .. "\n")
                for _, v in ipairs(intervals) do f:write(v[1] .. " " .. v[2] .. "\n") end
                f:close()
                os.rename(base .. ".tmp", base .. ".ready")
            else
                if f then f:close() end
                obs.script_log(obs.LOG_WARNING, "Short Studio could not write the recording path. Use inbox.")
            end
        end
        was_live = false; owned = false; record_start = nil
    end
end
function script_description()
    return "Short Studio | 방송 시작 시 녹화하고 방송 종료 후 쇼츠 편집기에 원본을 전달합니다. OBS 30 이상, 단일 파일 녹화를 사용하세요."
end
local function heartbeat()
    local live=obs.obs_frontend_streaming_active()
    local rec=obs.obs_frontend_recording_active()
    local code=live and (rec and "both" or "live") or (rec and "rec" or "idle")
    if rec and obs.obs_frontend_recording_paused and obs.obs_frontend_recording_paused() then code="paused" end
    local f=io.open(dir .. "heartbeat.txt","wb")
    if f then f:write(os.time() .. " " .. code); f:close() end
end
function script_load(settings)
    obs.obs_frontend_add_event_callback(event)
    heartbeat()
    obs.timer_add(heartbeat,4000)
end
function script_unload() obs.timer_remove(heartbeat) end
