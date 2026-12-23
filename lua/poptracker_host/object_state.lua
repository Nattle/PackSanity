local function notify_item_watchers(object)
    run_handlers(code_watchers, object)
end

local function notify_section(section)
    run_handlers(location_handlers, section)
end

function PackSanityChangeItemState(item_id, action)
    local item = item_objects_by_id[item_id] or Tracker:FindObjectForCode(item_id)
    return item ~= nil and core.change(item, action)
end

function PackSanityChangeLocationSectionState(section_id, action)
    local section = sections_by_id[section_id]
    if not section then return false end
    core.clear(section, action == 'primary')
    return true
end

-- A provider update immediately invalidates native accessibility. Preserve the
-- pre-update levels for clients that publish a batch of section transitions.
local previous_access
local function remember_access()
    if previous_access or #location_handlers == 0 then return end
    previous_access = {}
    for id, section in pairs(sections_by_id) do
        previous_access[id] = section.AccessibilityLevel
    end
end

function PackSanityResetTrackerObjects()
    previous_access = nil
    for id, item in pairs(item_objects_by_id) do
        local initial = initial_items[id]
        item.Active = initial[1]
        item.CurrentStage = initial[2]
        item.AcquiredCount = initial[3]
    end
    for _, section in pairs(sections_by_id) do
        core.access(section)
        section.AvailableChestCount = section.ChestCount
        section.Highlight = Highlight.None
    end
end

function PackSanityItemStates(ids)
local records = {}
for id in string.gmatch(ids or '', '[^\31]+') do
    local item = item_objects_by_id[id] or Tracker:FindObjectForCode(id)
    if item ~= nil then
        table.insert(records, id..'\30'..(item.Active and '1' or '0')..'\30'..
            tostring(item.CurrentStage or 0)..'\30'..tostring(item.AcquiredCount or 0))
    end
end
return table.concat(records, '\31')
end

-- Snapshot Lua-created items referenced by pack locations. Their names, icons and overlays may
-- change after Archipelago callbacks; JSON item definitions do not contain these objects.
function PackSanityHostedItems(codes)
local records = {}
local function safe_field(value)
    return (tostring(value or ''):gsub('[\30\31]', ' '))
end
for code in string.gmatch(codes or '', '[^\31]+') do
    local item = Tracker:FindObjectForCode(code)
    if item ~= nil and item.Type == 'custom' then
        table.insert(records, table.concat({
            safe_field(code), safe_field(item.Name), safe_field(item.Icon),
            safe_field(item.IconMods), safe_field(item.BadgeText),
            safe_field(Tracker:ProviderCountForCode(code)),
        }, '\30'))
    end
end
return table.concat(records, '\31')
end

function PackSanityLocationStates(ids, levels)
local records = {}
for id in string.gmatch(ids or '', '[^\31]+') do
    local section = sections_by_id[id]
    if section ~= nil then
        table.insert(records, id..'\30'..tostring(section.ChestCount or 0)..'\30'..
            tostring(section.AvailableChestCount or 0)..'\30'..tostring((levels and levels[id]) or section.AccessibilityLevel or 0))
    end
end
return table.concat(records, '\31')
end

function PackSanityPreviousLocationStates(ids)
    local levels = previous_access
    previous_access = nil
    return PackSanityLocationStates(ids, levels)
end

-- Explicit client overrides are staged separately from PopTracker's own
-- access calculation. Publish notifications after the complete batch.
function PackSanitySetLocationAccessibility(encoded)
    local changed = {}
    for record in string.gmatch(encoded or '', '[^\29]+') do
        local id, level = string.match(record, '^([^\30]+)\30(-?%d+)$')
        local section = id and sections_by_id[id]
        if section then
            local previous = section.AccessibilityLevel
            core.access(section, tonumber(level))
            if previous ~= section.AccessibilityLevel then changed[#changed+1] = id end
        end
    end
    return table.concat(changed, '\31')
end

function PackSanityNotifyLocationAccessibility(id)
    if sections_by_id[id] then notify_section(sections_by_id[id]) end
end
