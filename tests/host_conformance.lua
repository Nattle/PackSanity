-- The contract test stays synthetic so PackSanity never redistributes another author's pack.
assert(dofile == nil and loadfile == nil and load == nil and coroutine == nil)
assert(os.date('!%Y-%m-%d', 0) == '1970-01-01' and os.time() > 0)
assert(require('os') == os and os.execute == nil and os.getenv == nil)
assert(PackSanityIsSandboxed('package.loadlib'))

PackSanityRegisterPackFile('data/value.txt', 'PackSanity\n')
local file = assert(io.open('./data/value.txt', 'r'))
assert(file:read('*line') == 'PackSanity')
assert(io.open('../outside.txt', 'r') == nil)
assert(not pcall(io.open, 'data/value.txt', 'w'))

do
    -- Pseudoregalia uses the upstream long-form PackIO reads for its rule data.
    PackSanityRegisterPackFile('data/readings.txt', 'first\r\n27 tail')
    local readings = assert(io.open('data/readings.txt'))
    assert(readings:read('*line') == 'first')
    assert(readings:read('*number') == 27)
    local position = readings:seek()
    assert(readings:read('*all') == ' tail' and readings:seek() == position)
    assert(not pcall(readings.read, readings, '*a'))
    assert(readings:read(5) == ' tail' and readings:read('*all') == '')
    readings:seek('set')
    io.input(readings)
    local lines = io.lines()
    assert(io.input() == readings and io.input() == nil)
    assert(lines() == 'first' and lines() == '27 tail' and lines() == nil)
end

PackSanityDefine('items/example.json', [[
    [{"type":"toggle","codes":"sword"},{"type":"static","codes":"lower_case"}]
]], {{'sword','sword/'},{'case-sensitive-source','static/'}}, {})
assert(Tracker:AddItems('items/example.json'))
assert(Tracker:FindObjectForCode('sword').Type == 'toggle')
do
    -- The upstream JsonItem setter treats only integer values as signed flags.
    local sword = Tracker:FindObjectForCode('sword')
    for _, sample in ipairs({{0, false}, {-1, false}, {2, true}, {0.0, true}, {'', true}}) do
        sword.Active = sample[1]
        assert(sword.Active == sample[2])
        assert(Tracker:ProviderCountForCode('sword') == (sample[2] and 1 or 0))
    end
    sword.Active = nil
    assert(not sword.Active)
end
assert(Tracker:FindObjectForCode('LOWER_CASE').Type == 'static')
assert(Tracker:ProviderCountForCode('LOWER_CASE') == 1)

local failing_item = Tracker:CreateLuaItem({ Name = 'failing-observer' })
failing_item.PropertyChangedFunc = function() error('conformance observer failure') end
failing_item:Set('value', 1)
assert(PackSanityDrainCallbackErrors():find('conformance observer failure', 1, true))

local custom = Tracker:CreateLuaItem({ PotentialCodes = {'key'} })
local code_changes = 0
ScriptHost:AddWatchForCode('custom-watch', 'key', function() error('replaced watch fired') end)
ScriptHost:AddWatchForCode('custom-watch', 'other', function() error('unrelated watch fired') end)
ScriptHost:AddWatchForCode('active-watch', 'key', function(code)
    assert(code == 'key' and custom:Get('amount') == 1)
    code_changes = code_changes + 1
end)
custom:Set('amount', 1)
custom:Set('amount', 1)
assert(code_changes == 1)
assert(PackSanityDrainCallbackErrors() == '')

do
    local survey = ScriptHost:CreateLuaItem()
    survey:Set('active', false)
    survey.Name = 'Survey\30Receiver'
    survey.Icon = ImageReference:FromPackRelativePath('icons/receiver.png')
    survey.PotentialCodes = {'receiver'}
    survey.ProvidesCodeFunc = function(item) return item:Get('active') and 2 or 0 end
    Archipelago:AddRetrievedHandler('survey', function(_, value) survey:Set('active', value) end)
    Archipelago:AddClearHandler('survey', function() survey:Set('active', false) end)

    assert(Tracker:ProviderCountForCode('receiver') == 0)
    PackSanityDispatchRetrieved('survey', true)
    -- A provider registered after creation must work before an object lookup warms any index.
    assert(Tracker:ProviderCountForCode('receiver') == 2)
    assert(PackSanityHostedItems('receiver') ==
        table.concat({'receiver', 'Survey Receiver', 'icons/receiver.png', '', '', '2'}, '\30'))
    survey.PotentialCodes = {'receiver_online'}
    -- Upstream caches provider counts until the next state change.
    assert(Tracker:ProviderCountForCode('receiver') == 2)
    survey:Set('revision', 1)
    assert(Tracker:ProviderCountForCode('receiver') == 0)
    assert(Tracker:ProviderCountForCode('receiver_online') == 2)
    PackSanityDispatchClear({})
    assert(Tracker:ProviderCountForCode('receiver_online') == 0)
end

function ConformanceFailingRule() error('conformance rule failure') end
assert(PackSanityEvaluateRule('ConformanceFailingRule') == 0)
local rule_field_separator = string.char(28)
local failed_rule = 'lua' .. rule_field_separator .. 'failed-rule' .. rule_field_separator .. 'ConformanceFailingRule'
assert(PackSanityRuleValues(failed_rule) == 'failed-rule' .. rule_field_separator .. '0')
assert(PackSanityDrainCallbackErrors():find('conformance rule failure', 1, true))
function ConformanceTrueRule() return true end
local true_rule = 'lua' .. rule_field_separator .. 'true-rule' .. rule_field_separator .. 'ConformanceTrueRule'
assert(PackSanityRuleValues(true_rule) == 'true-rule' .. rule_field_separator .. '1')

local watched, elapsed_frames, location_changed = 0, {}, 0
assert(ScriptHost:AddWatchForCode('conformance-watch', 'sword', function() watched = watched + 1 end))
assert(ScriptHost:AddOnFrameHandler('conformance-frame', function(elapsed)
    elapsed_frames[#elapsed_frames + 1] = elapsed
end))
assert(PackSanityChangeItemState('sword', 'primary'))
assert(watched >= 1)
PackSanityRunFrame()
PackSanityRunFrame(1.25)
assert(#elapsed_frames == 2 and elapsed_frames[1] == 0 and elapsed_frames[2] == 1.25)
assert(ScriptHost:RemoveOnFrameHandler('conformance-frame'))

PackSanityDefine('locations/example.json', [[
    [{"name":"test","sections":[{"name":"location"},{"name":"default-accessibility","access_rules":["key"]}]}]
]], {}, {'@test/location','@test/default-accessibility'})
assert(Tracker:AddLocations('locations/example.json'))
do
    PackSanityDefine('extra.json', [[
        [{"name":"test","sections":[{"name":"gate","access_rules":["sword"]}]}]
    ]], {}, {'gate'})
    assert(Tracker:AddLocations('extra.json'))
    local gate = Tracker:FindObjectForCode('@test[1]/gate')
    assert(gate.FullID == 'test[1]/gate')
    local sword = Tracker:FindObjectForCode('sword')
    local calls = {}
    ScriptHost:AddWatchForCode('z', 'sword', function(code)
        table.insert(calls, code)
        ScriptHost:RemoveWatchForCode('z')
    end)
    ScriptHost:AddWatchForCode('a', '*', function() table.insert(calls, '*') end)
    sword.Active = false
    assert(table.concat(calls, ',') == 'sword,*')
    ScriptHost:RemoveWatchForCode('a')
    assert(gate.AccessibilityLevel == AccessibilityLevel.None)
    sword.Active = true
    assert(gate.AccessibilityLevel == AccessibilityLevel.Normal)
    PackSanityDefine('layout.json', '{"root":{"type":"item","item":"sword"}}')
    assert(Tracker:AddLayouts('layout.json') and Tracker:AddLayouts('layout.json'))
end
assert(ScriptHost:AddOnLocationSectionChangedHandler('conformance-location', function() location_changed = location_changed + 1 end))
assert(PackSanityChangeLocationSectionState('@test/location', 'primary'))
assert(location_changed == 1)

local default_accessibility = Tracker:FindObjectForCode('@test/default-accessibility')
assert(default_accessibility.AccessibilityLevel == AccessibilityLevel.None)
local state_field_separator = string.char(30)
PackSanitySetLocationAccessibility('@test/default-accessibility' .. state_field_separator .. AccessibilityLevel.Normal)
assert(default_accessibility.AccessibilityLevel == AccessibilityLevel.Normal)
assert(not pcall(function() default_accessibility.AccessibilityLevel = AccessibilityLevel.Partial end))
PackSanitySetLocationAccessibility('@test/default-accessibility' .. state_field_separator .. AccessibilityLevel.Cleared)
assert(default_accessibility.AccessibilityLevel == AccessibilityLevel.Cleared)
PackSanityResetTrackerObjects()
assert(default_accessibility.AccessibilityLevel == AccessibilityLevel.None)

assert(Tracker:AddItems('items/example.json'))
assert(PackSanityRegisteredPaths('items') == 'items/example.json')
assert(ScriptHost:RunStringAsync('return 42', {}, function(value) assert(value == 42) end))

PackSanitySetArchipelagoFlags({'ap', 'aphintgame'})
assert(not Archipelago:StatusUpdate(Archipelago.ClientStatus.GOAL))
assert(not Archipelago:LocationChecks({1}))
PackSanitySetArchipelagoFlags({'apmanual'})
assert(not Archipelago:LocationChecks({1, '2'}))
assert(Archipelago:LocationChecks({1, 2}))
assert(Archipelago:LocationScouts({3}, true))
assert(Archipelago:StatusUpdate(Archipelago.ClientStatus.READY))
local commands = PackSanityDrainArchipelagoCommands()
assert(commands:find('checks\30' .. '1,2', 1, true))
assert(commands:find('scouts\30' .. '1,3', 1, true))
assert(commands:find('status\30' .. '10', 1, true))

local large_location_id = 9007199254740991
Archipelago.MissingLocations = {large_location_id}
PackSanityDispatchLocation(large_location_id, 'Check')
PackSanityDispatchLocation(large_location_id, 'Check')
assert(#Archipelago.MissingLocations == 0 and #Archipelago.CheckedLocations == 1)
assert(Archipelago.CheckedLocations[1] == large_location_id)

do
    -- Portrait of Ruin checks the AP connection through AutoTracker's method form.
    assert(AutoTracker:GetConnectionState('AP') == 0)
    assert(not Archipelago:HintItem('offline'))
    Archipelago.__connected = true
    assert(AutoTracker:GetConnectionState('AP') == 3)
    assert(AutoTracker.GetConnectionState('AP') == 3)
    assert(AutoTracker:GetConnectionState('SNES') == 0)
    assert(not Archipelago:HintLocation({}))
    assert(Archipelago:HintLocation('Café🚀' .. string.char(30, 31, 0)))
    assert(Archipelago:HintItem(902))
    assert(PackSanityDrainArchipelagoCommands() == table.concat({
        'hint_location\30' .. '436166c3a9f09f9a801e1f00', 'hint_item\30' .. '393032',
    }, '\31'))
    assert(Archipelago:HintItem('discard'))
    Archipelago:Get('keep')
    Archipelago.__connected = false
    PackSanityDiscardHintCommands()
    assert(AutoTracker:GetConnectionState('AP') == 0)
    assert(PackSanityDrainArchipelagoCommands() == 'get\30keep')
end

assert(PackSanityDrainCallbackErrors() == '')

-- A client without AP item callbacks projects counts into the host. Direct queries
-- and upstream region rules must observe the same transitions, including cached misses.
do
    PackSanityDefine('fallback.json', [[
        [{"name":"Fallback Gate","access_rules":["SWORD"],"sections":[{"name":"Door"}]}]
    ]], {}, {'fallback-door'})
    assert(Tracker:AddLocations('fallback.json'))
    ScriptHost:AddOnLocationSectionChangedHandler('fallback', function() end)
    local gate = assert(Tracker:FindObjectForCode('@Fallback Gate'))
    local sword = assert(Tracker:FindObjectForCode('sword'))
    sword.Active = false
    assert(gate.AccessibilityLevel == AccessibilityLevel.None)
    local function project(count)
        PackSanityProviderCountChanged('sword', count)
        assert(Tracker:ProviderCountForCode('SWORD') == count)
    end
    project(1)
    assert(gate.AccessibilityLevel == AccessibilityLevel.Normal, 'fallback region did not open')
    assert(PackSanityLocationStates('fallback-door'):sub(-1) == '6')
    assert(PackSanityPreviousLocationStates('fallback-door'):sub(-1) == '0')
    assert(PackSanityPreviousLocationStates('fallback-door'):sub(-1) == '6')
    sword.Active = true
    project(0)
    assert(gate.AccessibilityLevel == AccessibilityLevel.None, 'fallback zero did not close region')
    -- The sword change invalidated the upstream cache. Capture the old count
    -- before replacing it even when the section needs to be evaluated again.
    assert(PackSanityPreviousLocationStates('fallback-door'):sub(-1) == '6')
    assert(PackSanityLocationStates('fallback-door'):sub(-1) == '0')
    PackSanityClearProviderCounts()
    assert(Tracker:ProviderCountForCode('sword') == 1)
    assert(gate.AccessibilityLevel == AccessibilityLevel.Normal, 'handoff did not restore item state')
end
