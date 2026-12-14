-- Some packs explicitly require these standard modules. Keep require() pointed
-- at the sandboxed host tables instead of exposing Lua's filesystem libraries.
package.preload['io'] = function() return io end
package.preload['os'] = function() return os end
AutoTracker = {
ReadU8 = function(_) return 0 end, ReadU16 = function(_) return 0 end,
ReadU24 = function(_) return 0 end, ReadU32 = function(_) return 0 end,
ReadVariable = function(_) return 0 end,
AddMemoryWatch = function(_, _, _) return false end,
RemoveMemoryWatch = function(_) return false end,
GetConnectionState = function(self_or_backend, backend)
    backend = backend or self_or_backend
    if backend == 'AP' then return Archipelago.__connected and 3 or 0 end
    return 0
end,
}

