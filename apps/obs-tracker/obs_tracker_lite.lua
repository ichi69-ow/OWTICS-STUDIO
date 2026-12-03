obs = obslua
local base = obs.os_get_config_path_ptr('ShortsObsTracker/bridge') .. '/'
local event_buffer=''
obs.os_mkdirs(base)
local function escape(s) return tostring(s or ''):gsub('\\','\\\\'):gsub('"','\\"'):gsub('\r','\\r'):gsub('\n','\\n') end
local function stamp() return os.time() end
local function write(name,text)
 obs.os_quick_write_utf8_file(base..name,text,#text,false)
end
local function code()
 local live=obs.obs_frontend_streaming_active();local rec=obs.obs_frontend_recording_active()
 if rec and obs.obs_frontend_recording_paused and obs.obs_frontend_recording_paused() then return 'paused' end
 return live and (rec and 'both' or 'live')or(rec and 'rec'or'idle')
end
local function heartbeat() write('heartbeat.txt',tostring(stamp())..' '..code()) end
local function event(e)
 local names={[obs.OBS_FRONTEND_EVENT_STREAMING_STARTED]='방송 시작',[obs.OBS_FRONTEND_EVENT_STREAMING_STOPPED]='방송 종료',[obs.OBS_FRONTEND_EVENT_RECORDING_STARTED]='녹화 시작',[obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED]='녹화 종료',[obs.OBS_FRONTEND_EVENT_RECORDING_PAUSED]='녹화 일시정지',[obs.OBS_FRONTEND_EVENT_RECORDING_UNPAUSED]='녹화 재개'}
 local name=names[e];if not name then return end
 local path=''
 if e==obs.OBS_FRONTEND_EVENT_RECORDING_STOPPED then path=obs.obs_frontend_get_last_recording()or'';write('last_recording.txt',path) end
 event_buffer=event_buffer..'{"time":'..stamp()..',"event":"'..escape(name)..'","state":"'..code()..'","path":"'..escape(path)..'"}\n'
 if #event_buffer>1048576 then local cut=event_buffer:find('\n',#event_buffer-524288);if cut then event_buffer=event_buffer:sub(cut+1)end end
 write('events.jsonl',event_buffer)
 heartbeat()
end
function script_description() return 'OBS 트래커 Lite · 방송/녹화 상태와 마지막 녹화 경로만 기록합니다. 자동 녹화·영상 분석·업로드를 실행하지 않습니다. 먼저 OBS 트래커 Lite.exe를 한 번 실행하세요.' end
function script_load(settings) event_buffer=obs.os_quick_read_utf8_file(base..'events.jsonl')or'';obs.obs_frontend_add_event_callback(event);heartbeat();obs.timer_add(heartbeat,2000) end
function script_unload() obs.timer_remove(heartbeat) end
