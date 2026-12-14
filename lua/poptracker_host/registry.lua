PopVersion = '0.36.0'

AccessibilityLevel = {
None = 0, Partial = 1, Inspect = 3, SequenceBreak = 5, Normal = 6, Cleared = 7,
}
Highlight = { Avoid = -1, None = 0, NoPriority = 1, Unspecified = 2, Priority = 3 }
local core = assert(__packsanity_core, 'PopTracker native host required')
__packsanity_core = nil
local pack_files, folded_files = {}, {}
local tracker_methods = {}
PackSanityConfigureTracker = core.configure
received_item_cache = received_item_cache or {}
__packsanity_provider_counts = __packsanity_provider_counts or {}

local registered_paths = {}
local registered_load_events = {}
local sections_by_id = {}
local initial_items = {}
local item_objects_by_id = {}
local code_watchers = {}
local frame_handlers = {}
local location_handlers = {}
local ap_handlers = {
bounced = {}, clear = {}, item = {}, location = {}, retrieved = {}, scout = {}, setreply = {},
}
local ap_commands = {}
local ui_hints = {}
local callback_errors = {}

-- JSON item lookup treats item codes case-insensitively. Released packs may mix casing between
-- declarations and rules (for example, `Shadow_Medallion` vs `shadow_medallion`).
local function item_code_key(code)
if type(code) ~= 'string' then return code end
return string.lower(code)
end

local function list_contains_identity(items, item)
for _, existing in ipairs(items) do
    if existing == item then return true end
end
return false
end

local function remove_named_handler(handlers, name)
    for i, handler in ipairs(handlers) do
        if handler.name == name then table.remove(handlers, i); return true end
    end
    return false
end

local function add_named_handler(handlers, name, callback, code)
    remove_named_handler(handlers, name)
    if type(name) ~= 'string' or type(callback) ~= 'function' then return nil end
    table.insert(handlers, {name=name, callback=callback, code=code})
    return name
end

-- Follow ScriptHost's registration order, including removal by a callback.
local function run_handlers(handlers, ...)
    local i = 1
    while handlers[i] do
        local handler = handlers[i]
        local ok, message = true, nil
        if handler.code then
            local item, changed = ...
            local code
            if item then code = core.watch(item, handler.code)
            elseif handler.code == '*' or handler.code == changed then code = changed end
            if code then ok, message = pcall(handler.callback, code) end
        else
            ok, message = pcall(handler.callback, ...)
        end
        if not ok then
            table.insert(callback_errors, tostring(message))
            if handlers == code_watchers or handlers == location_handlers then return end
        end
        if handlers[i] and handlers[i].name == handler.name then i = i + 1 end
    end
end

local activate_staged_objects
local function load_registered_paths(kind, ...)
local loaded = true
local function activate(value)
    if type(value) == 'string' then
        if activate_staged_objects(kind, value) then
            registered_paths[value] = kind
            table.insert(registered_load_events, kind..'\30'..value)
        else
            loaded = false
        end
    elseif type(value) == 'table' then for _, path in ipairs(value) do activate(path) end end
end
for index = 1, select('#', ...) do
    activate(select(index, ...))
end
return loaded
end
function tracker_methods:AddItems(...) return load_registered_paths('items', ...) end
function tracker_methods:AddMaps(...) return load_registered_paths('maps', ...) end
function tracker_methods:AddLocations(...) return load_registered_paths('locations', ...) end
function tracker_methods:AddLayouts(...) return load_registered_paths('layouts', ...) end
function tracker_methods:AddClasses(...) return load_registered_paths('classes', ...) end
