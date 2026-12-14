-- Keep the upstream userdata as Tracker so native sections can evaluate
-- accessibility. Intercept just the archive and downstream client boundaries.
local tracker_meta = getmetatable(Tracker)
local upstream_index = tracker_meta.__index
local upstream_count = Tracker.ProviderCountForCode
tracker_meta.__index = function(self, field)
    return tracker_methods[field] or upstream_index(self, field)
end
tracker_meta.__metatable = false

function tracker_methods:ProviderCountForCode(code)
    local counts = __packsanity_provider_counts
    local count = counts[code] or counts[item_code_key(code)]
    if count ~= nil then return count end
    return upstream_count(self, code)
end

function tracker_methods:CreateLuaItem(properties)
    local item = core.custom()
    for key, value in pairs(properties or {}) do item[key] = value end
    return item
end

function tracker_methods:UiHint(hint, value)
    table.insert(ui_hints, tostring(hint)..'\30'..tostring(value or ''))
end
