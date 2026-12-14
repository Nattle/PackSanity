-- Sandboxed pack I/O. Files are registered from the selected pack/variant and no operation can
-- escape that in-memory table. It provides read-only access needed by pack data and mappings.
local input_file
function PackSanityRegisterPackFile(path, contents)
if type(path) == 'string' and type(contents) == 'string' then
    pack_files[path] = contents
    local key = path:gsub('[A-Z]', ascii_case_keys)
    folded_files[key] = folded_files[key] or path
end
end
function PackSanityRegisterPackModule(path)
PackSanityRegisterModule(path, assert(pack_files[path], 'Missing pack script: '..path))
end
local function pack_relative_path(path)
if type(path) ~= 'string' then return nil end
path = path:gsub('\\', '/'):gsub('^%./', ''):gsub('^/+', '')
if path == '..' or path:find('^%.%./') or path:find('/%.%./') or path:find('/%.%.$') then return nil end
return path
end
io = {}
function io.open(path, mode)
if mode and mode:sub(1, 1) ~= 'r' then error('Only read supported') end
local key = pack_relative_path(path)
local data = key and (pack_files[key] or pack_files[folded_files[key:gsub('[A-Z]', ascii_case_keys)]])
if data == nil then return nil, 'No such file or directory', 2 end
return core.file(data)
end
function io.input(value)
local previous = input_file
input_file = nil
if value == nil then return previous end
input_file = type(value) == 'userdata' and value or assert(io.open(value))
end
function io.read(...) return assert(input_file, 'No input file'):read(...) end
function io.lines() return assert(input_file, 'No input file'):lines() end
function io.seek(...) return assert(input_file, 'No input file'):seek(...) end
function io.write() error('Write not supported') end
