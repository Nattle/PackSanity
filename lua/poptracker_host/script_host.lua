ScriptHost = {}
function ScriptHost:CreateLuaItem(properties) return Tracker:CreateLuaItem(properties) end
function ScriptHost:AddWatchForCode(name, code, callback)
    if type(code) ~= 'string' or code == '' or type(callback) ~= 'function' then
        remove_named_handler(code_watchers, name)
        return ''
    end
    return add_named_handler(code_watchers, name, callback, code)
end
function ScriptHost:RemoveWatchForCode(name)
    remove_named_handler(code_watchers, name)
    return true
end
function ScriptHost:AddOnFrameHandler(name, callback) return add_named_handler(frame_handlers, name, callback) end
function ScriptHost:RemoveOnFrameHandler(name) return remove_named_handler(frame_handlers, name) end
function ScriptHost:AddOnLocationSectionChangedHandler(name, callback)
return add_named_handler(location_handlers, name, callback)
end
function ScriptHost:RemoveOnLocationSectionChangedHandler(name)
return remove_named_handler(location_handlers, name)
end
function ScriptHost:RemoveOnLocationSectionHandler(name)
return remove_named_handler(location_handlers, name)
end
function ScriptHost:AddMemoryWatch(_, _, _, _) return false end
function ScriptHost:RemoveMemoryWatch(_) return false end
-- Variable watches require a device/UAT provider. Keep the API callable until that optional
-- integration is installed, rather than failing a pack during initialisation.
function ScriptHost:AddVariableWatch(_, _, _, _) return false end
function ScriptHost:RemoveVariableWatch(_) return false end

local pack_modules, folded_pack_modules = {}, {}
local native_require = require
-- Only the host compiles text chunks. PopTracker runs pack callbacks on
-- the main Lua state, which owns the native tracker and its items.
local load = load
_G.load = nil
package.loaded.coroutine = nil
_G.coroutine = nil
core.bind(pack_modules, folded_pack_modules, notify_item_watchers, notify_section, callback_errors)

local function module_case_key(path)
return (path:gsub('[A-Z]', ascii_case_keys))
end
function PackSanityRegisterModule(path, source)
pack_modules[path] = source:gsub('^\239\187\191', '')
local key = module_case_key(path)
local previous = folded_pack_modules[key]
if previous == nil or path < previous then folded_pack_modules[key] = path end
end
local function pack_module_path(path)
if pack_modules[path] ~= nil then return path end
return folded_pack_modules[module_case_key(path)]
end
local function run_module(path, name)
local chunk, message = load(pack_modules[path], '@'..path, 't')
if chunk == nil then error(message, 0) end
return chunk(name)
end
function require(name)
if type(name) == 'string' then
    local result = core.require(name)
    if result ~= nil then return result end
end
return native_require(name)
end

local function module_name_for_path(path, loaders)
-- PopTracker resolves root-prefixed script names inside the pack, never on the device.
while path:sub(1, 2) == './' do path = path:sub(3) end
local name = path:gsub('^/+', ''):gsub('%.[lL][uU][aA]$', '')
if loaders[name] ~= nil then return name end
-- ZIP lookup in PopTracker is case-insensitive. Prefer exact spelling, then resolve only
-- registered pack modules; never add filesystem searchers or native module loading.
local folded, resolved = name:lower(), nil
for candidate in pairs(loaders) do
    if candidate:lower() == folded and (resolved == nil or candidate < resolved) then
        resolved = candidate
    end
end
return resolved or name
end

local function run_pack_script(path)
while path:sub(1, 2) == './' do path = path:sub(3) end
local relative = path:gsub('^/+', '')
local resolved = pack_module_path(relative) or pack_module_path(relative..'.lua')
if resolved ~= nil then
    local name = resolved:gsub('^scripts/', ''):gsub('%.[lL][uU][aA]$', ''):gsub('/', '.')
    return pcall(run_module, resolved, name)
end
if next(pack_modules) ~= nil then return false, 'No such pack script: '..path end
-- Native callers can register their own Lua modules without the archive loader.
local name = module_name_for_path(path, package.preload)
package.loaded[name] = nil
return pcall(native_require, name)
end

function ScriptHost:LoadScript(path)
local ok, result = run_pack_script(path)
if not ok then _G.__packsanity_last_load_error = tostring(result); return false end
return true
end

function ScriptHost:RunScriptAsync(path, arguments, callback)
local previous_arg = _G.arg
_G.arg = arguments
local ok, result = run_pack_script(path)
_G.arg = previous_arg
if type(callback) == 'function' then
    if ok then callback(result) else callback(nil) end
end
return ok
end
function ScriptHost:RunStringAsync(source, arguments, callback, progress)
local previous_arg = _G.arg
_G.arg = arguments
local chunk, load_error = load(source, '@packsanity/run_string_async.lua', 't')
local ok, result
if chunk ~= nil then ok, result = pcall(chunk) else ok, result = false, load_error end
_G.arg = previous_arg
if type(callback) == 'function' then callback(ok and result or nil) end
return ok
end
function ScriptHost:AsyncProgress(_) return false end

function PackSanityRunFrame(elapsed) run_handlers(frame_handlers, elapsed or 0) end

function PackSanityClearProviderCounts()
    for code in pairs(provider_counts) do received_item_cache[code] = nil end
    provider_counts = {}
    previous_access = nil
    core.providers(nil)
end

function PackSanityProviderCountChanged(code, count)
    remember_access()
    provider_counts[code] = count
    core.providers(provider_counts)
    received_item_cache[code] = count ~= 0
    run_handlers(code_watchers, nil, code)
end

