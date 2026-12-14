-- The loader resolves override/variant layers and supplies stable model IDs.
-- Parsing, object creation and references belong to PopTracker.
local definitions = {}
local definition_layers, definition_variant
local ascii_case_keys = {}
for byte = 65, 90 do ascii_case_keys[string.char(byte)] = string.char(byte + 32) end
local definition_case_keys = ascii_case_keys
local function definition_key(path)
return (path:gsub(utf8.charpattern, definition_case_keys))
end
function PackSanitySetDefinitionCaseKeys(keys)
definition_case_keys = setmetatable(keys, { __index = ascii_case_keys })
end
function PackSanitySetDefinitionPaths(variant, layers)
definition_variant = variant ~= '' and variant or nil
definition_layers = layers
end
local function definition_path(path)
if type(path) ~= 'string' or path:sub(1, 2) == '//' then return nil end
return path:gsub('^/', ''):gsub('\\', '/'):gsub('/+', '/'):match('^%s*(.-)%s*$')
end
local function archive_definition_path(path)
if not definition_layers then return nil end
local variant_path = definition_variant and definition_variant..'/'..path
for _, layer in ipairs(definition_layers) do
    local exact, folded = layer[1], layer[2]
    if variant_path then
        if exact[variant_path] then return variant_path end
        local variant_match = folded[definition_key(variant_path)]
        if variant_match then return variant_match end
    end
    if exact[path] then return path end
    local match = folded[definition_key(path)]
    if match then return match end
end
end

function PackSanityDefine(path, source, items, sections)
    definitions[path] = {source=source, items=items, sections=sections, registrations=0}
end

activate_staged_objects = function(kind, path)
    path = definition_path(path)
    if not path then return false end
    local resolved = archive_definition_path(path)
    if definition_layers and not resolved then return false end
    local definition = definitions[resolved or path]
    local source = definition and definition.source
    if not definition_layers then
        source = source or pack_files[path] or pack_files[folded_files[path:gsub('[A-Z]', ascii_case_keys)]]
    end
    if not source then return false end
    local objects = core.load(kind, path, source)
    if not objects then return false end
    if definition and kind == 'items' then
        local count = definition.registrations + 1
        definition.registrations = count
        for i, item in ipairs(objects) do
            local ids = definition.items[i]
            if ids then
                local id = count == 1 and ids[1] or ids[2]..count
                item_objects_by_id[id] = item
                initial_items[id] = {item.Active, item.CurrentStage, item.AcquiredCount}
            end
        end
    elseif definition and kind == 'locations' then
        for i, section in ipairs(objects) do
            local id = definition.sections[i]
            if id then sections_by_id[id] = sections_by_id[id] or section end
        end
    end
    return true
end
